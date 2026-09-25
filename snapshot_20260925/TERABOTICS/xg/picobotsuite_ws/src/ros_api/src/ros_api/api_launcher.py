import sys
import os
import stat
import roslaunch
import rosgraph
import tarp.server
import subprocess
from pathlib import Path
from typing import Optional
from multiprocessing import Queue
import logging
from logging.handlers import RotatingFileHandler
from PyQt5.QtWidgets import QApplication, QFileDialog
import time
import signal
from picocoms.config.config import Config

"""
LAUNCHER SERVER - Responsible for ROS initialization and launching nodes
Spawns OPERATIONS SERVER after successful robot connection
"""

import traceback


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

    log_file_path = config.gui.paths.logs + "/ros_api_launcher.log"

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
logger.info("Starting PicoComs ROS Launcher Server")
logger.info("=" * 60)


RUNTIME_CARTESIAN_RECONFIGURE_PARAMS = (
    "/iiwa/CartesianImpedance_trajectory_controller/stiffness_reconfigure",
    "/iiwa/CartesianImpedance_trajectory_controller/damping_factors_reconfigure",
    "/iiwa/CartesianImpedance_trajectory_controller/cartesian_wrench_reconfigure",
)


def clear_cartesian_impedance_runtime_params() -> None:
    """Remove stale rqt/dynamic_reconfigure params before the controller starts."""
    master = rosgraph.Master("/ros_api_launcher_startup_reset")
    for param in RUNTIME_CARTESIAN_RECONFIGURE_PARAMS:
        try:
            master.deleteParam(param)
            logger.info("Cleared stale ROS parameter namespace: %s", param)
        except Exception:
            pass


class LauncherServer:
    """
    Handles ROS node launching and initialization
    Spawns operations server after successful robot connection
    """

    def __init__(self):

        self.logger = logger

        self.src_path = self._get_parent_path()

        self.robot_sim = None
        self.robot_real = None
        self.camera = None
        self.operations_process = None

        self.config = configSingleton.get_instance()
        self.launch_file_dict = self.config.ros.lauch_files_appendage
        self.processes = {}
        self.status_queue = Queue()

        self.operations_process = None

        self._register_kill_signal_handlers()
        # Create TARP server
        self.server = tarp.server.makeServer()

        # Register RPC endpoints for launching
        self.server.addPostEndpoint("robot_launch_sim", self.robot_launch_sim)
        self.server.addPostEndpoint("launch_robot", self.launch_robot)
        self.server.addPostEndpoint("launch_cam", self.launch_cam)
        self.server.addPostEndpoint("stop_robot", self.stop_robot)
        self.server.addPostEndpoint("cam_stop", self.cam_stop)
        self.server.addPostEndpoint("shutdown", self.shutdown_server)

        # Start the server
        self.server_instance = tarp.server.runServer(
            self.server,
            secure=self.config.ros.server.secure,
            certfile=self.config.ros.server.certfile,
            keyfile=self.config.ros.server.keyfile,
            port=self.config.ros.server.port,
            bindTo=self.config.ros.server.bind,
            single_thread=True,
        )

        self.server_instance.serve_forever()

    # ------------------- Launch Functions -------------------

    def robot_launch_sim(self, params, body):
        print("Launching simulation")
        clear_cartesian_impedance_runtime_params()
        uuid = roslaunch.rlutil.get_or_generate_uuid(None, False)
        roslaunch.configure_logging(uuid)
        cli_args = [
            str(self.src_path) + "/iiwa_ros/iiwa_gazebo/launch/iiwa_gazebo.launch",
            "model:=iiwa14",
            "controller:=CartesianImpedance_trajectory_controller",
        ]
        roslaunch_args = cli_args[1:]
        roslaunch_file = [
            (roslaunch.rlutil.resolve_launch_arguments(cli_args)[0], roslaunch_args)
        ]
        self.robot_sim = roslaunch.parent.ROSLaunchParent(uuid, roslaunch_file)
        self.robot_sim.start()
        self._spawn_operations_server()
        return {"status": "simulation launching"}

    def launch_robot(self, params, body):
        print("Robot Status: Launching robot")
        clear_cartesian_impedance_runtime_params()
        uuid = roslaunch.rlutil.get_or_generate_uuid(None, False)
        roslaunch.configure_logging(uuid)
        cli_args = [
            str(
                self.src_path
                / "iiwa_ros"
                / "iiwa_driver"
                / "launch"
                / "iiwa_bringup.launch"
            ),
            "model:=iiwa14",
            "controller:=CartesianImpedance_trajectory_controller",
        ]
        roslaunch_args = cli_args[1:]
        roslaunch_file = [
            (roslaunch.rlutil.resolve_launch_arguments(cli_args)[0], roslaunch_args)
        ]
        self.robot_real = roslaunch.parent.ROSLaunchParent(uuid, roslaunch_file)
        self.robot_real.start()
        self._spawn_operations_server()
        return {"status": "robot launching"}

    def launch_cam(self, params, body):
        if self.robot_real or self.robot_sim is not None:
            print("Robot Status: Launching camera")
        else:
            print("Camera launching but robot is not running")
        uuid = roslaunch.rlutil.get_or_generate_uuid(None, False)
        roslaunch.configure_logging(uuid)
        cli_args = [
            str(self.src_path / "picobot_control" / "launch" / "cam_viz.launch")
        ]
        roslaunch_args = cli_args[1:]
        roslaunch_file = [
            (roslaunch.rlutil.resolve_launch_arguments(cli_args)[0], roslaunch_args)
        ]
        self.camera = roslaunch.parent.ROSLaunchParent(uuid, roslaunch_file)
        self.camera.start()
        return {"status": "camera launching"}

    def stop_robot(self, params, body):
        if self.robot_real is not None:
            self.robot_real.shutdown()
            print("Robot Status: Stopping robot")
        else:
            print("Robot not running")
        return {"status": "robot stopped"}

    def cam_stop(self, params, body):
        if self.camera is not None:
            self.camera.shutdown()
            print("Robot Status: Stopping camera")
        else:
            print("Camera not running")
        return {"status": "camera stopped"}

    # ------------------- Server Management -------------------

    def _spawn_operations_server(self):
        """Spawn operations server after successful robot launch"""
        if self.operations_process is not None:
            print("Operations server already running")
            return

        operations_python = self.src_path / "ros_api" / ".venv" / "bin" / "python3"
        operations_script = (
            self.src_path / "ros_api" / "src" / "ros_api" / "api_operations.py"
        )

        try:
            self.operations_process = subprocess.Popen(
                [
                    "gnome-terminal",
                    "--",
                    str(operations_python),
                    str(operations_script),
                    # "read",
                ],
                start_new_session=True,
            )
            time.sleep(1)

            if self.operations_process.poll() is not None:
                out, err = self.operations_process.communicate()
                print("STDOUT:", out)
                print("STDERR:", err)
            print(f"Operations server spawned (PID: {self.operations_process.pid})")
            if hasattr(self, 'logger'):
                self.logger.info(f"Operations server spawned (PID: {self.operations_process.pid})")
        except Exception as e:
            print(f"Failed to spawn operations server: {e}")
            if hasattr(self, 'logger'):
                self.logger.error(f"Failed to spawn operations server: {e}")

    def _shutdown_operations_server(self):
        """Gracefully shutdown operations server"""
        print("in _shutdown_opetartions_server")
        if self.operations_process is not None:
            try:
                os.killpg(self.operations_process.pid, signal.SIGTERM)
                self.operations_process.wait(timeout=5)

            except subprocess.TimeoutExpired:
                print("Process did not terminate, killing...")
                os.killpg(self.operations_process.pid, signal.SIGKILL)
                self.operations_process.wait()

            except ProcessLookupError:
                pass

            finally:
                self.operations_process = None


    def shutdown_server(self, params, body):
        """Shutdown both launcher and operations servers"""
        print("Shutting down launcher and operations servers...")
        
        if self.robot_real:
            self.robot_real.shutdown()
        if self.robot_sim:
            self.robot_sim.shutdown()
        if self.camera:
            self.camera.shutdown()
        
        import threading
        threading.Thread(target=self._shutdown_signal, daemon=True).start()
        self._shutdown_operations_server()
        return {"status": "shutting down"}

    def _shutdown_signal(self):
        print("in shutdown_signal")
        tarp.server.shutdownServer(self.server_instance)
        self.server_instance.server_close()

    def _get_parent_path(self) -> Path:
        """Returns base path as package root for generalised file paths"""
        if getattr(sys, "_MEIPASS", False):
            return Path(sys._MEIPASS)
        else:
            return Path(__file__).parent.parent.parent.parent.resolve()

    def _register_kill_signal_handlers(self):
        def handler(signum, frame):
            print(f"Caught signal {signum}, cleaning up...")
            self._shutdown_operations_server()
            self.shutdown_server("params", "body")

        signal.signal(signal.SIGINT, handler)
        signal.signal(signal.SIGTERM, handler)  

if __name__ == "__main__":
    LauncherServer()
