from PyQt6.QtCore import QTimer, Qt, QTime, QObject, pyqtSignal, QThread, QMetaObject
from PyQt6.QtWidgets import QPlainTextEdit

from picocoms.utils.singleton import configSingleton
from picocoms.utils.paths import PARENT_PATH
from picocoms.utils.append import *
import tarp.client
import numpy as np
import logging

# logger = logging.getLogger("picocoms.robot_setup")


class RobotMotion(QObject):
    callFunc = pyqtSignal(str, object)
    funcState = pyqtSignal(str, bool, str)
    currentZ = pyqtSignal(float)
    currentF = pyqtSignal(float)
    shutdown = pyqtSignal()
    home = pyqtSignal()

    toggleMotion = pyqtSignal(bool)
    toggleForce = pyqtSignal(bool)
    sendPoseOn = pyqtSignal()
    sendPoseOff = pyqtSignal()

    shutdownRequest = pyqtSignal()

    textOutput = pyqtSignal(str, str)

    toggle_robot_motion_slot = pyqtSignal(bool)
    toggle_wrench_slot = pyqtSignal(bool)
    toggle_detection_slot = pyqtSignal(bool)
    go_home_slot = pyqtSignal()
    send_pose_slot = pyqtSignal(bool)
    toggle_force_controller_slot = pyqtSignal(bool, object)
    update_force_controller_slot = pyqtSignal(object)

    def __init__(self, logger=None):
        super().__init__()
        print("in robot_setup")
        self._logger = (
            append_child_logger(logger, "robot_motion")
            if logger
            else logging.getLogger("picocoms.robot_motion")
        )
        self.src_path = PARENT_PATH
        self.config = configSingleton.get_instance()
        self.launch_file_dict = self.config.ros.lauch_files_appendage
        self.topics = self.config.ros.topics

        self.dyn_reconf_force = None

        self.shutdownRequest.connect(self.shutdown_server)

        self.toggle_robot_motion_slot.connect(self.toggle_robot_motion)
        self.toggle_wrench_slot.connect(self.toggle_wrench)
        self.toggle_detection_slot.connect(self.toggle_detection)
        self.go_home_slot.connect(self.go_home)
        self.send_pose_slot.connect(self.send_pose)
        self.toggle_force_controller_slot.connect(self.toggle_force_controller)
        self.update_force_controller_slot.connect(self.update_force_controller)

        self.timer = None
        self.robot_poll_timer = None
        self.measurement_running = False
        self.measuremtent_start_time = None
        operations_port = self.config.ros.server.port + 1
        print("connecting to server")
        self.server_url = f"http://{self.config.ros.server.bind}:{operations_port}"

        # May need to add try incase it doesnt connect on startup
        self.client = tarp.client.client(self.server_url)
        print("connected to server")

    ############################### Functions ###############################

    def toggle_robot_motion(self, state: bool) -> None:
        print("motion state received", state)

        self.client._call({"function_name": "toggle_robot_motion", "state": state})
        self._logger.debug(
            f"server request: _call('function_name': 'toggle_robot_motion', 'state': {state})"
        )

        self.toggleMotion.emit(state)

    def toggle_wrench(self, state: bool) -> None:
        print("wrench state received", state)

        self.client._call({"function_name": "toggle_wrench", "state": state})
        self._logger.debug(
            f"server request: _call('function_name': 'toggle_wrench', 'state': {state})"
        )

        self.toggleForce.emit(state)

    def toggle_detection(self, state):
        self.client._call({"function_name": "toggle_detection", "state": state})
        print("detection", state)
        self.funcState.emit("detection_state", state, "setup")

    def bias_force_b(self):
        result = self.client._call({"function_name": "bias_force_b"})
        self._logger.debug("Force bias request returned: %s", result)
        self.textOutput.emit("main_output", "Force bias requested")

    def go_home(self):
        self.client._call({"function_name": "go_home"})
        print("home called")
        self.textOutput.emit("main_output", "Homeing pose...")
        QTimer.singleShot(1000, self.home.emit)

    def send_pose(self, state: bool):
        if state:
            self.send_pose_on()
            return
        self.send_pose_off()

    def send_pose_on(self):
        print("called: send pose on")
        self.client._call({"function_name": "toggle_send_pose", "state": True})
        self._logger.debug(f"called _call: toggle_send_pose(state={True})")
        self.textOutput.emit("main_output", "Sending pose...")
        QTimer.singleShot(1000, self.sendPoseOn.emit)

    def send_pose_off(self):
        print("called: send pose off")
        self.client._call({"function_name": "toggle_send_pose", "state": False})
        self._logger.debug(f"called _call: toggle_send_pose(state={False})")
        self.textOutput.emit("main_output", "Pose toggled off")

    def toggle_force_controller(self, state, settings=None):
        if self.robot_poll_timer is None:
            self.robot_poll_timer = QTimer()
            self.robot_poll_timer.timeout.connect(self.poll_robot_state)
        self._logger.debug(
            "called _call: toggle_force_controller(state=%s, settings=%s)",
            state,
            settings,
        )
        print("toggle_force_controller", state)
        payload = {"function_name": "toggle_force_controller", "state": state}
        if isinstance(settings, dict):
            payload.update(settings)
        elif settings is not None:
            payload["desired_force"] = settings
        self.client._call(payload)
        self.textOutput.emit(
            "main_output", f"Toggled force controller {state}, {settings}"
        )
        if state:
            self.robot_poll_timer.start(200)
        else:
            self.robot_poll_timer.stop()

    def update_force_controller(self, settings):
        if not isinstance(settings, dict):
            raise TypeError("Force controller settings must be a dictionary")
        self._logger.debug("Updating force controller settings: %s", settings)
        self.client._call(
            {
                "function_name": "configure_force_controller",
                **settings,
            }
        )
        self.textOutput.emit(
            "main_output",
            "Updated force controller: "
            f"target={settings.get('desired_force')} N, "
            f"ramp={settings.get('auto_ramp_force')}, "
            f"ramp rate={settings.get('force_ramp_rate')} N/s, "
            f"speed={settings.get('max_speed_mm_s')} mm/s, "
            f"orientation_mode={settings.get('orientation_mode')}",
        )

    def poll_robot_state(self):
        if self.measurement_running:
            current_F_output = self.client.current_F()
    
            self.current_F = current_F_output[1].get("current_F", None)

            current_z_output = self.client.current_z()
            self.current_z = current_z_output[1].get("current_z", None)

            if self.current_F is not None:
                self.currentF.emit(self.current_F)
            if self.current_z is not None:
                self.currentZ.emit(self.current_z)

    def shutdown_server(self):
        self._logger.debug("shutdown_server: called")
        self.client.shutdown()
        self.shutdown.emit()

    def measurement_started(self):
        self.client._call({"function_name": "measurement_started"})
        self.measurement_running = True
        self.textOutput.emit("main_output", "Measurement started")

    def measurement_stopped(self):
        try:
            self.client._call({"function_name": "measurement_stopped"})
        except Exception:
            self._logger.exception("Failed to notify operations server measurement stopped")
        self.measurement_running = False
        self.measuremtent_start_time = None
        self.textOutput.emit("main_output", "Measurement stopped")

    def collect_results(self):
        self.results = self.client.get_vals()
        data = self.results[1]
        self.data = {k: np.asarray(v) for k, v in data.items()}
        return self.data
