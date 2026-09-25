import sys
import rospy
import tarp.server
from std_msgs.msg import String, Float32
from geometry_msgs.msg import PoseStamped, WrenchStamped, TransformStamped
from dynamic_reconfigure.client import Client

from picocoms.config.config import Config
from pathlib import Path
from typing import Optional
from multiprocessing import Queue
from ros_api.ros_interface import ROSInterface, RosLaunchProcess
from picobot_control.srv import *
import numpy as np
from threading import Thread
from PyQt5.QtCore import QTimer
import traceback
import logging
import time
from logging.handlers import RotatingFileHandler
from PyQt5.QtWidgets import QApplication, QFileDialog

"""
OPERATIONS SERVER - Responsible for ROS function calls after initialization
Started by LAUNCHER SERVER after successful robot connection
Handles all subscriber-based operations and force control
"""


class configSingleton:
    """Creates config singleton"""

    _instance: Optional[Config] = None

    @classmethod
    def get_instance(cls) -> Config:
        if cls._instance is None:
            cls._instance = Config.load()
        return cls._instance


def setup_logging(config: Config):
    """Set up logging based on the provided configuration."""
    path = config.gui.paths.logs

    if not path or str(path).strip() == "":
        app = QApplication(sys.argv)
        selected_path = QFileDialog.getExistingDirectory(
            None, "Select log folder path", "", QFileDialog.Option.ShowDirsOnly
        )
        if not selected_path:
            print("No path selected. Exiting.")
            sys.exit(1)
        config.gui.paths.logs = selected_path
        config.reload()

    log_file_path = config.gui.paths.logs + "/ros_api_operations.log"

    logging.basicConfig(
        level=logging.DEBUG,
        format="%(asctime)s %(levelname)s %(name)s: %(message)s",
        handlers=[
            RotatingFileHandler(
                str(log_file_path),
                maxBytes=1024 * 1024,
                backupCount=5,
                mode="w",
            ),
        ],
    )
    return log_file_path


def log_exceptions(logger, type, value, tb):
    try:
        logger.exception("Uncaught exception", exc_info=(type, value, tb))
    except Exception:
        traceback.print_exception(type, value, tb)
    try:
        sys.__excepthook__(type, value, tb)
    except Exception:
        pass


config = configSingleton.get_instance()
log_file_path = setup_logging(config)
logger = logging.getLogger(__name__)
sys.excepthook = lambda t, v, tb: log_exceptions(logger, t, v, tb)
logger.info("=" * 60)
logger.info("Starting PicoComs Operations Server")
logger.info("=" * 60)


class OperationsServer:
    """
    Handles all robot operations and function calls
    Requires successful robot initialization from LauncherServer
    """

    def __init__(self):
        """Initialize operations server after robot is launched"""
        self.src_path = self._get_parent_path()
        logger.info("\n\n\n\n\nIN OP SERVER\n\n\n\n\n")
        print("\n\n\n\n\nIN OP SERVER\n\n\n\n\n")
        self.result_dict = {}
        self.last_append = {}

        self._stop_flag = False

        self.config = configSingleton.get_instance()
        self.topics = self.config.ros.topics
        self.launch_file_dict = self.config.ros.lauch_files_appendage

        self.processes = {}
        self.status_queue = Queue()
        self.force_data = []
        self.time_data = []
        self.z_data = []
        self.latest_force_z = None
        self.latest_force_xyz = None
        self.latest_force_stamp = None
        self.force_bias_initialized = False
        self.vals = {}
        self.timeout_duration = self.config.ros.timeout.default
        self.dyn_reconf_force = None

        self.ALLOWED_CALLS = {
            "go_home": self.go_home,
            "toggle_robot_motion": self.toggle_robot_motion,
            "toggle_wrench": self.toggle_wrench,
            "toggle_detection": self.toggle_detection,
            "toggle_send_pose": self.toggle_send_pose,
            "bias_force_b": self.bias_force_b,
            "measurement_started": self.measurement_started,
            "measurement_stopped": self.measurement_stopped,
            "toggle_force_controller": self.toggle_force_controller,
            "configure_force_controller": self.configure_force_controller,
        }

        self.timer = None
        self.timer_on = False
        self.force_controller_timer = None
        self.force_controller_timer_on = False
        self.measurement_running = False
        self.measuremtent_start_time = None

        # Initialize ROS node
        if not rospy.core.is_initialized():
            rospy.init_node("picobot_operations", anonymous=True)
        
        self.uuid = rospy.get_param("/run_id")
        
        # Create publishers
        self.pub_home_pose = rospy.Publisher(
            self.topics.robot_run, PoseStamped, queue_size=1
        )

        # Create TARP server (on different port than launcher)
        self.server = tarp.server.makeServer()

        # Register RPC endpoints for operations
        self.server.addPostEndpoint("_call", self._call)
        self.server.addPostEndpoint("shutdown", self.shutdown_server)
        self.server.addGetEndpoint("get_vals", self.get_vals)
        self.server.addGetEndpoint("current_F", self.get_current_F)
        self.server.addGetEndpoint("current_z", self.get_current_z)


        # Start the server on a different port
        operations_port = self.config.ros.server.port + 1  # Launcher on 8282, Operations on 8283
        
        logger.info(f"Operations server creating on port {operations_port}")

        self.server_instance = tarp.server.runServer(
            self.server,
            secure=self.config.ros.server.secure,
            certfile=self.config.ros.server.certfile,
            keyfile=self.config.ros.server.keyfile,
            port=operations_port,
            bindTo=self.config.ros.server.bind,
            single_thread=False,
        )
        logger.info(f"Operations server created on port {operations_port}")

        self.server_instance.serve_forever()
        logger.info(f"Operations server running on port {operations_port}")

    # ------------------- RPC Endpoints -------------------

    def _call(self, params, body):
        if not self.timer:
            self._create_timer()
        logger.info(f"robot_run connections: {self.pub_home_pose.get_num_connections()}")
        
        call_args = {k: v for k, v in body.items() if k != "function_name"}

        name = body.get("function_name", None)
        if name not in self.ALLOWED_CALLS:
            return {"error": "Invalid function"}

        func = self.ALLOWED_CALLS[name]
        logger.info(f"_call invoked: function_name= {name}, args=, {call_args}")

        if call_args:
            logger.info(f"Calling function {name} with arguments: {call_args}")
            result = func(**call_args)
        else:
            logger.info(f"Calling function {name} with no arguments")
            result = func()
        return {"result": result}

    def get_vals(self, params, body):
        self.vals = {
            "robot_time": self.time_data,
            "F":self.force_data,
            "z": self.z_data,
        }
        # logger.info(f"results send:\n{self.vals}")
        self.measuremtent_start_time = None
        print("Got vals")
        print([len(vals) for vals in self.vals.values()])
        return self.vals
    
    def get_current_F(self, params, body):
        current_F = self.force_data[-1] if self.force_data else None
        return {"current_F": current_F}
        
        
    def get_current_z(self, params, body):
        current_z = self.z_data[-1] if self.z_data else None
        return {"current_z": current_z}

    # ------------------- Robot Operations -------------------

    def toggle_robot_motion(self, state: bool) -> None:
        logger.info(f"toggle_robot_motion: state received: {state}")
        self.toggle_process(
            state,
            "robot_motion",
            [str(self.src_path) + self.launch_file_dict.robot_motion],
        )

    def toggle_wrench(self, state: bool) -> None:
        logger.info(f"toggle_wrench: state received: {state}")
        self.toggle_process(
            state, "wrench", [str(self.src_path) + self.launch_file_dict.wrench]
        )
        if state:
            self.force_subscriber = rospy.Subscriber(
                self.topics.force_topic, WrenchStamped, self.update_force_value
            )
            self.current_pose_subscriber = rospy.Subscriber(
                self.topics.current_pose,
                TransformStamped,
                self.update_current_pose_value,
            )
        else:
            self.latest_force_z = None
            self.latest_force_xyz = None
            self.latest_force_stamp = None
            self.force_bias_initialized = False
            if hasattr(self, "force_subscriber"):
                self.force_subscriber.unregister()
                self.current_pose_subscriber.unregister()

    def toggle_detection(self, state):
        self.toggle_process(
            state, "detection", [str(self.src_path) + self.launch_file_dict.detection]
        )
        logger.info(f"toggle_detection: state recieved: {state}")

    def toggle_send_pose(self, state: bool):
        logger.info(f"toggle_send_pose: state received: {state}")
        if (
            "robot_motion" not in self.processes
            or not self.processes["robot_motion"].is_alive()
        ):
            logger.info("Cannot move: Robot Motion is OFF")
            return
        if (
            "detection" not in self.processes
            or not self.processes["detection"].is_alive()
        ):
            logger.info("Cannot move: Detection is OFF")
            return
        self.toggle_process(
            state, "send_pose", [str(self.src_path) + self.launch_file_dict.send_pose]
        )
        print("Pose: Sending...")
        print("Pose: Reached")

    def bias_force_b(self):
        if (
            "force_controller" in self.processes
            and self.processes["force_controller"].is_alive()
        ):
            logger.info("Cannot bias: Force controller is ON")
            return {"bias": False}
        residual_force = self._bias_force_and_measure_residual()
        if residual_force is not None:
            self.force_bias_initialized = True
            print("Force Biased")
        return {
            "bias": residual_force is not None,
            "residual_force": residual_force,
        }

    def go_home(self):
        if (
            "force_controller" in self.processes
            and self.processes["force_controller"].is_alive()
        ):
            print("Cannot move: Force controller is ON")
            return
        if (
            "robot_motion" not in self.processes
            or not self.processes["robot_motion"].is_alive()
        ):
            print("Cannot move: Robot Motion is OFF")
            return
        if self.measurement_running:
            self.measurement_stopped()
        home_pose = self._get_home_pose()
        self.pub_home_pose.publish(home_pose)

    def toggle_force_controller(
        self,
        state,
        desired_force=None,
        auto_ramp_force=False,
        ramp_start_force=0.0,
        ramp_max_force=None,
        force_ramp_rate=0.2,
        max_speed_mm_s=20.0,
        orientation_mode=None,
        enable_thz_orientation=False,
    ):
        logger.info(
            "Called toggle_force_controller(state=%s, force=%s, ramp=%s, "
            "ramp_rate=%s, speed=%s, orientation_mode=%s, thz_orientation=%s)",
            state,
            desired_force,
            auto_ramp_force,
            force_ramp_rate,
            max_speed_mm_s,
            orientation_mode,
            enable_thz_orientation,
        )
        print("toggle_force_controller: state received", state)
        if "wrench" not in self.processes or not self.processes["wrench"].is_alive():
            print("Cannot move: Get Force is OFF")
            return

        if state:
            if not self.force_bias_initialized:
                starting_force = self._bias_force_and_measure_residual()
                if starting_force is None:
                    logger.error(
                        "Cannot start Force Control: no fresh force samples "
                        "arrived after bias"
                    )
                    return {
                        "started": False,
                        "reason": "force bias did not produce fresh samples",
                    }
                self.force_bias_initialized = True
                logger.info(
                    "Initial automatic force bias completed"
                )
            else:
                prestart_force = self._measure_current_force()
                if prestart_force is None:
                    logger.error(
                        "Cannot start Force Control: no fresh force samples arrived"
                    )
                    return {
                        "started": False,
                        "reason": "force sensor did not produce fresh samples",
                    }

                if prestart_force < 0.5:
                    starting_force = self._bias_force_and_measure_residual()
                    if starting_force is None:
                        logger.error(
                            "Cannot start Force Control: no fresh force samples "
                            "arrived after bias"
                        )
                        return {
                            "started": False,
                            "reason": "force bias did not produce fresh samples",
                        }
                    logger.info(
                        "Automatic bias refreshed at low load %.3f N",
                        prestart_force,
                    )
                else:
                    starting_force = prestart_force
                    logger.warning(
                        "Skipping automatic bias because the probe is still loaded "
                        "(%.3f N); reusing the existing bias reference",
                        prestart_force,
                    )

            ramp_rate = max(0.01, min(2.0, float(force_ramp_rate)))
            target_force = (
                float(desired_force)
                if desired_force is not None
                else float(self.config.ros.force)
            )
            ramp_max = (
                target_force if ramp_max_force is None else float(ramp_max_force)
            )
            requested_ramp_start = max(0.0, float(ramp_start_force))
            effective_ramp_start = requested_ramp_start
            if auto_ramp_force:
                # The controller uses target - abs(measured). Starting a ramp at
                # exactly zero makes any positive post-bias noise command motion
                # in the opposite direction. Start just above the measured
                # residual so the first command has the normal force direction.
                effective_ramp_start = min(
                    ramp_max,
                    max(requested_ramp_start, starting_force + 0.05),
                )
                logger.info(
                    "Ramp start adjusted from %.3f N to %.3f N using "
                    "current force %.3f N",
                    requested_ramp_start,
                    effective_ramp_start,
                    starting_force,
                )
            max_dz = max(
                0.000001,
                min(0.00025, float(max_speed_mm_s) / 100000.0),
            )
            if orientation_mode is None:
                orientation_mode_value = 1 if enable_thz_orientation else 0
            else:
                orientation_mode_value = max(0, min(2, int(orientation_mode)))
            launch_file = [
                str(self.src_path) + self.launch_file_dict.force_controller,
                f"desired_force:={target_force}",
                f"auto_ramp_force:={'true' if auto_ramp_force else 'false'}",
                f"ramp_start_force:={effective_ramp_start}",
                f"ramp_max_force:={ramp_max}",
                f"force_ramp_rate:={ramp_rate}",
                f"max_dZ:={max_dz}",
                f"orientation_mode:={orientation_mode_value}",
                "enable_thz_orientation:="
                f"{'true' if enable_thz_orientation else 'false'}",
            ]
            self.toggle_process(
                state,
                "force_controller",
                launch_file,
            )
            self.dyn_reconf_force_client = Client(
                "force_controller", timeout=5
            )
            self.dyn_reconf_force = target_force
            self.configure_force_controller(
                desired_force=self.dyn_reconf_force,
                auto_ramp_force=auto_ramp_force,
                ramp_start_force=effective_ramp_start,
                ramp_max_force=ramp_max,
                force_ramp_rate=ramp_rate,
                max_speed_mm_s=max_speed_mm_s,
                orientation_mode=orientation_mode_value,
                enable_thz_orientation=enable_thz_orientation,
            )
            # self.force_controller_timer.start()
            print("Force Controller running")
            return {"started": True}
        else:
            if self.force_controller_timer_on:
                self.force_controller_timer.shutdown()
                self.force_controller_timer_on = False
            if "force_controller" in self.processes:
                self.processes["force_controller"].terminate()
                self.processes["force_controller"].join()
                del self.processes["force_controller"]
        print("force controller state received", state)
        return {"started": False}

    def configure_force_controller(
        self,
        desired_force=None,
        auto_ramp_force=None,
        ramp_start_force=None,
        ramp_max_force=None,
        force_ramp_rate=None,
        max_speed_mm_s=None,
        orientation_mode=None,
        enable_thz_orientation=None,
    ):
        process = self.processes.get("force_controller")
        client = getattr(self, "dyn_reconf_force_client", None)
        if process is None or not process.is_alive() or client is None:
            logger.warning("Ignoring force update: force controller is not running")
            return {"updated": False, "reason": "force controller is not running"}

        config = {}
        if desired_force is not None:
            config["desired_force"] = max(0.0, min(5.0, float(desired_force)))
        if auto_ramp_force is not None:
            config["auto_ramp_force"] = bool(auto_ramp_force)
        if ramp_start_force is not None:
            config["ramp_start_force"] = max(
                0.0, min(5.0, float(ramp_start_force))
            )
        if ramp_max_force is not None:
            config["ramp_max_force"] = max(
                0.0, min(5.0, float(ramp_max_force))
            )
        elif desired_force is not None:
            config["ramp_max_force"] = config["desired_force"]
        if force_ramp_rate is not None:
            config["force_ramp_rate"] = max(
                0.01, min(2.0, float(force_ramp_rate))
            )
        if max_speed_mm_s is not None:
            speed_mm_s = max(0.1, min(25.0, float(max_speed_mm_s)))
            config["max_dZ"] = speed_mm_s / 100000.0
        if orientation_mode is not None:
            orientation_mode_value = max(0, min(2, int(orientation_mode)))
            config["orientation_mode"] = orientation_mode_value
            if enable_thz_orientation is None:
                config["enable_thz_orientation"] = orientation_mode_value == 1
        if enable_thz_orientation is not None:
            config["enable_thz_orientation"] = bool(enable_thz_orientation)

        if not config:
            return {"updated": False, "reason": "no settings supplied"}

        descriptions = client.get_parameter_descriptions(timeout=2)
        supported_names = {item["name"] for item in (descriptions or [])}
        unsupported = set(config) - supported_names if supported_names else set()
        if supported_names:
            config = {
                name: value
                for name, value in config.items()
                if name in supported_names
            }
        if unsupported:
            logger.warning(
                "Force controller build does not expose %s; rebuild "
                "picobot_control to enable these settings",
                sorted(unsupported),
            )
        logger.info("Updating force controller configuration: %s", config)
        if not config:
            return {
                "updated": False,
                "reason": "controller exposes none of the requested settings",
            }
        result = client.update_configuration(config)
        return {
            "updated": True,
            "configuration": result,
            "unsupported": sorted(unsupported),
        }

    # ------------------- Measurements -------------------

    def measurement_started(self):
        self.measurement_running = True
        self.measuremtent_start_time = rospy.get_time()
        self.force_data = []
        self.time_data = []
        self.z_data = []
        print("Measurement started")

    def measurement_stopped(self):
        self.measurement_running = False
        print("Measurement stopped")

    # ------------------- Helper Methods -------------------

    def toggle_process(self, state, name, launch_file):
        logger.info(f"process toggled: {state}, {name}")
        if state:
            process = RosLaunchProcess(
                self.uuid, self.config.ros.package_name, launch_file, self.status_queue
            )
            process.start()
            self.processes[name] = process
        else:
            if name in self.processes:
                self.processes[name].terminate()
                self.processes[name].join()
                del self.processes[name]

    def _create_timer(self) -> None:
        self.timer = rospy.Timer(
                        rospy.Duration(1),
                        self.update_status
                    )
        self.timer_on = True

    def update_status(self, event):
        """Periodically check queue for launch file status updates."""
        try:
            while not self.status_queue.empty():
                try:
                    launch_file, status = self.status_queue.get_nowait()
                    print(f"Launch file {launch_file} has {status}")
                except Exception as e:
                    print(f"update_status: error retrieving queue item {e}")
                    break
        except Exception as e:
            print(f"update_status: unexpected error: {e}")

    def update_force_value(self, msg):
        if msg is None:
            print("Check Robot Status")
            return
        self.latest_force_xyz = (
            float(msg.wrench.force.x),
            float(msg.wrench.force.y),
            float(msg.wrench.force.z),
        )
        self.latest_force_z = self.latest_force_xyz[2]
        self.latest_force_stamp = msg.header.stamp.to_sec()
        if self.config.gui.start_stop.get_force:
            if self.measurement_running and self.measuremtent_start_time is not None:
                self.force_data.append(msg.wrench.force.z)
                self.time_data.append(rospy.get_time() - self.measuremtent_start_time)
        else:
            self.force_data = []
            self.time_data = []

    def update_current_pose_value(self, msg):
        if self.config.gui.start_stop.get_z:
            if self.measurement_running and self.measuremtent_start_time is not None:
                self.z_data.append(np.round(msg.transform.translation.z, 3))
        else:
            self.z_data = []

    def on_force_controller_timeout(self):
        current_value = rospy.get_time() - self.measuremtent_start_time
        if current_value >= self.timeout_duration:
            self.force_controller_timer.stop()
            self.toggle_force_controller(False)
            self.measurement_stopped()
            self.go_home()

    def stop_timer(self) -> None:
        if self.timer_on:
            self.timer.shutdown()
            self.timer_on = False
            print("stop_timer: timer stopped")

        if self.force_controller_timer_on:
            self.force_controller_timer.shutdown()
            self.force_controller_timer_on = False
            print("stop_timer: force_controller_timer stopped")

    def _get_home_pose(self):
        home_pose = PoseStamped()
        home_pose.header.frame_id = "world"
        home_pose.header.stamp = rospy.Time.now()
        home_pose.pose.position.x = self.config.ros.home.pos.x
        home_pose.pose.position.y = self.config.ros.home.pos.y
        home_pose.pose.position.z = self.config.ros.home.pos.z
        home_pose.pose.orientation.x = self.config.ros.home.orientation.x
        home_pose.pose.orientation.y = self.config.ros.home.orientation.y
        home_pose.pose.orientation.z = self.config.ros.home.orientation.z
        home_pose.pose.orientation.w = self.config.ros.home.orientation.w
        return home_pose

    def _call_bias_wrench_service(self, bias: bool):
        try:
            service_name = self.config.ros.service.set_sensor_bias
            rospy.wait_for_service(service_name, timeout=3)
            set_bias = rospy.ServiceProxy(service_name, SensorBias)
            req = SensorBiasRequest(ft_sensor_bias=bias)
            response = set_bias(req)
            if response.success:
                rospy.loginfo("Bias set successfully")
                return True
            else:
                rospy.logerr("Failed to set bias")
        except (rospy.ROSException, rospy.ServiceException) as e:
            logger.error("Force bias service call failed: %s", e)
        return False

    def _bias_force_and_measure_residual(
        self,
        timeout: float = 3.0,
        sample_count: int = 5,
    ):
        baseline_stamp = self.latest_force_stamp
        if not self._call_bias_wrench_service(True):
            return None

        deadline = time.monotonic() + timeout
        samples = []
        last_stamp = baseline_stamp
        while time.monotonic() < deadline and not rospy.is_shutdown():
            stamp = self.latest_force_stamp
            if (
                self.latest_force_z is not None
                and self.latest_force_xyz is not None
                and stamp is not None
                and stamp != last_stamp
                and (baseline_stamp is None or stamp > baseline_stamp)
            ):
                samples.append(self.latest_force_xyz)
                last_stamp = stamp
                if len(samples) >= sample_count:
                    sample_array = np.array(samples, dtype=float)
                    residual_force = float(np.max(np.abs(sample_array[:, 2])))
                    residual_fxy = float(np.max(np.hypot(
                        sample_array[:, 0],
                        sample_array[:, 1],
                    )))
                    residual_norm = float(np.max(np.linalg.norm(
                        sample_array,
                        axis=1,
                    )))
                    logger.info(
                        "Bias settled with %d fresh samples; residual force "
                        "Fz max=%.3f N, Fxy max=%.3f N, |F| max=%.3f N",
                        len(samples),
                        residual_force,
                        residual_fxy,
                        residual_norm,
                    )
                    return residual_force
            rospy.sleep(0.01)

        logger.error(
            "Timed out waiting for %d fresh force samples after bias; received %d",
            sample_count,
            len(samples),
        )
        return None

    def _measure_current_force(
        self,
        timeout: float = 1.0,
        sample_count: int = 5,
    ):
        baseline_stamp = self.latest_force_stamp
        deadline = time.monotonic() + timeout
        samples = []
        last_stamp = baseline_stamp
        while time.monotonic() < deadline and not rospy.is_shutdown():
            stamp = self.latest_force_stamp
            if (
                self.latest_force_z is not None
                and self.latest_force_xyz is not None
                and stamp is not None
                and stamp != last_stamp
                and (baseline_stamp is None or stamp > baseline_stamp)
            ):
                samples.append(self.latest_force_xyz)
                last_stamp = stamp
                if len(samples) >= sample_count:
                    sample_array = np.array(samples, dtype=float)
                    current_force = float(np.median(np.abs(sample_array[:, 2])))
                    current_fxy = float(np.median(np.hypot(
                        sample_array[:, 0],
                        sample_array[:, 1],
                    )))
                    logger.info(
                        "Pre-start force from %d fresh samples: Fz=%.3f N, "
                        "Fxy=%.3f N",
                        len(samples),
                        current_force,
                        current_fxy,
                    )
                    return current_force
            rospy.sleep(0.01)

        logger.error(
            "Timed out waiting for %d pre-start force samples; received %d",
            sample_count,
            len(samples),
        )
        return None

    def _get_parent_path(self) -> Path:
        """Returns base path as package root for generalised file paths"""
        if getattr(sys, "_MEIPASS", False):
            return Path(sys._MEIPASS)
        else:
            return Path(__file__).parent.parent.parent.parent.resolve()

    # ------------------- Shutdown -------------------

    def shutdown_server(self, params, body):
        response = {"status": "shutting down"}
        Thread(target=self._delayed_shutdown, daemon=False).start()
        return response

    def _delayed_shutdown(self):
        import time
        time.sleep(0.5)

        self._shutdown_signal()

    def _shutdown_signal(self):
        for name in list(self.processes.keys()):
            try:
                self.processes[name].terminate()
                self.processes[name].join(timeout=2)
            except Exception as e:
                print(f"Error stopping process {name}: {e}")

        self.stop_timer()

        self.server_instance.shutdown()
        self.server_instance.server_close()

    # def _shutdown_signal(self):
    #     # Clean up all processes
    #     for name in list(self.processes.keys()):
    #         try:
    #             self.processes[name].terminate()
    #             self.processes[name].join(timeout=2)
    #         except Exception as e:
    #             print(f"Error stopping process {name}: {e}")
        
    #     self.stop_timer()
    #     tarp.server.shutdownServer(self.server_instance)
    #     self.server_instance.server_close()


if __name__ == "__main__":
    OperationsServer()
