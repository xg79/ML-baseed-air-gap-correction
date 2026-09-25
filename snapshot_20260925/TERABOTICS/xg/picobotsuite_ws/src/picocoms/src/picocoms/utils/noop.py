import PyQt6.sip
from PyQt6.QtCore import (
    QObject,
    QThread,
    QAbstractEventDispatcher,
    QEvent,
    QDeadlineTimer,
    QTimer,
    pyqtSignal,
)
from PyQt6.QtWidgets import QPlainTextEdit
from picocoms.utils.append import *
from functools import partial
import logging
import typing
import time
import numpy as np

"""Making a noop for
Hardware controller (robot, camera, stage)
Network service/Server connection
Long-running worker in another thread
"""


class NullSignal:
    def __init__(self, name, logger):
        self._name = name
        self._logger = (
            append_child_logger(logger, "null_signal")
            if logger
            else logging.getLogger("picocoms.null_signal")
        )
        self._logger.info(f"Initialized NullSignal instance for '{self._name}'")

    def emit(self, *args, **kwargs):
        self._logger.debug(
            "Signal '%s' emitted but target is not available",
            self._name,
        )

    def connect(self, *args, **kwargs):
        # allow harmless connects
        self._logger.debug(
            "Signal '%s' connect ignored (null)",
            self._name,
        )


class NullQThread(QObject):
    def __init__(self, logger=None):
        super().__init__()
        self._logger = (
            append_child_logger(logger, "null_qthread")
            if logger
            else logging.getLogger("picocoms.null_qthread")
        )
        self._logger.info("Initialized NullQThread instance")
        self.started = NullSignal("QThread.started", self._logger)
        self.finished = NullSignal("QThread.finished", self._logger)

    def start(self, *args, **kwargs):
        self._logger.debug("NullQThread.start() called")

    def quit(self):
        self._logger.debug("NullQThread.quit() called")

    @staticmethod
    def usleep(a0: int) -> None:
        pass

    @staticmethod
    def msleep(a0: int) -> None:
        pass

    @staticmethod
    def sleep(a0: int) -> None:
        pass

    def run(self) -> None:
        self._logger.debug("NullQThread: run called")

    # @typing.overload
    def wait(self, deadline: QDeadlineTimer) -> bool:
        return False

    # @typing.overload
    def wait(self, time: int) -> bool:
        return False

    def quit(self) -> None:
        self._logger.debug("NullQThread: quit called")

    def terminate(self) -> None:
        self._logger.debug("NullQThread: terminate called")

    def start(self, priority: "QThread.Priority") -> None:
        self._logger.debug("NullQThread: start called")

    def exit(self, returnCode: int = ...) -> None:
        self._logger.debug("NullQThread: exit called")

    def isRunning(self) -> bool:
        self._logger.debug("NullQThread: isRunning called")
        return False

    def isFinished(self) -> bool:
        self._logger.debug("NullQThread: isFinished called")
        return False

    @staticmethod
    def currentThread() -> typing.Optional["QThread"]:
        return None


class NullTarp(QObject):
    serverConnected = pyqtSignal()
    stageConnected = pyqtSignal()
    measurementFinished = pyqtSignal(bool)

    estimatedTime = pyqtSignal(float, int, object)
    measurementStartTime = pyqtSignal(float)
    measurementState = pyqtSignal(str)
    textOutput = pyqtSignal(str, str)

    """Working on signals for testing environment
    Once testing is all good, then work through the ROS stuff and figure out what is going wrong
    """

    def __init__(self, logger=None):
        super().__init__()
        self._logger = (
            append_child_logger(logger, "null_tarp_manager")
            if logger
            else logging.getLogger("picocoms.null_tarp_manager")
        )
        self._logger.info("Initialized NullTarp instance")
        self.coordGrid = NullSignal("coordGrid", self._logger)
        self.imageFinished = NullSignal("imageFinished", self._logger)
        self.nodeNumber = NullSignal("nodeNumber", self._logger)
        self.pointFinished = NullSignal("pointFinished", self._logger)
        self.refFinished = NullSignal("refFinished", self._logger)
        self.thzTime = NullSignal("thzTime", self._logger)
        self.serverConnectionFailed = NullSignal("serverConnectionFailed", self._logger)
        self.stageConnectionFailed = NullSignal("stageConnectionFailed", self._logger)

        self.est_time = None
        self.coord_path = None
        self.device_connected = False
        self.server_connected = False

    def connect_to_server(self, tarp_log: QPlainTextEdit) -> None:
        self._logger.debug(
            f"TARP unavailable: connect_to_server(tarp_log={tarp_log}) called"
        )
        append_bottom(
            tarp_log,
            "TARP unavailable: connect_to_server called (May have opened in dev mode)\nGoing to next page...",
        )
        QTimer.singleShot(1000, self.serverConnected.emit)

    def get_settings(self, launch_log: QPlainTextEdit) -> None:
        self._logger.debug(
            f"TARP unavailable: get_settings(launch_log={launch_log}) called"
        )
        append_bottom(
            launch_log,
            "TARP unavailable: connect_to_server called (May have opened in dev mode)\nAccepting stage connection...",
        )
        QTimer.singleShot(100, self.stageConnected.emit)

    def start_sim(self) -> None:
        self._logger.debug("TARP unavailable: start_sim called")

    def start_polling(self) -> None:
        self._logger.debug("TARP unavailable: start_polling called")

    def end_polling(self) -> None:
        self._logger.debug("TARP unavailable: end_polling called")

    def end_sim(self) -> None:
        self._logger.debug("TARP unavailable: end_sim called")

    def abort_measurement(self) -> None:
        self._logger.debug("TARP unavailable: abort_measurement called")

    def remove_stop_flag(self) -> None:
        self._logger.debug("TARP unavailable: remove_stop_flag called")

    def home_device(self) -> None:
        self._logger.debug("TARP unavailable: home_device called")

    def generate_coords(self, param_vals: typing.Dict) -> None:
        self._logger.debug(
            f"TARP unavailable: generate_coords(param_vals={param_vals}) called"
        )
        self.estimatedTime.emit(10, 0, [])

    def run_measurement(self, mode: str, inputs: typing.Dict) -> None:
        self._logger.debug(
            f"TARP unavailable: run_measurement(mode={mode}, inputs={inputs}) called"
        )
        QTimer.singleShot(0, partial(self.measurementStartTime.emit, time.time()))
        QTimer.singleShot(500, partial(self.measurementState.emit, "Homing"))
        QTimer.singleShot(1000, partial(self.measurementState.emit, "point"))
        if mode == "image":
            QTimer.singleShot(
                2000, partial(self.measurementState.emit, "Moving to start position...")
            )
            QTimer.singleShot(2500, partial(self.measurementState.emit, "image"))

        QTimer.singleShot(3000, partial(self.measurementFinished.emit, True))


class NullRobotCamState(QObject):
    robotConnected = pyqtSignal()
    robotDisconnected = pyqtSignal()
    cameraConnected = pyqtSignal()
    cameraDisconnected = pyqtSignal()
    ros_setup = pyqtSignal()
    textOutput = pyqtSignal(str, str)

    def __init__(self, logger=None):
        super().__init__()
        self._logger = (
            append_child_logger(logger, "null_robot_cam_state")
            if logger
            else logging.getLogger("picocoms.null_robot_cam_state")
        )
        self._logger.info("Initialized NullRobotCamState instance")
        self.robotTimeout = NullSignal("robotTimeout", self._logger)  # NOT USED YET
        self.robotDTimeout = NullSignal("robotDTimeout", self._logger)  # NOT USED YET
        self.cameraTimeout = NullSignal("cameraTimeout", self._logger)  # NOT USED YET
        self.cameraDTimeout = NullSignal("cameraDTimeout", self._logger)  # NOT USED YET

    def connect_to_server(self) -> None:
        self._logger.debug("RobotCamState unavailable: connect_to_server called")

    def robot_launch_sim(self):
        self._logger.debug("RobotCamState unavailable: robot_launch_sim called")

    def launch_robot(self):
        self._logger.debug("RobotCamState unavailable: launch_robot() called")
        QTimer.singleShot(1000, self.robotConnected.emit)

    def launch_cam(self):
        self._logger.debug(f"RobotCamState unavailable: launch_cam() called")
        QTimer.singleShot(1000, self.cameraConnected.emit)

    def stop_robot(self):
        self._logger.debug("RobotCamState unavailable: stop_robot called")
        QTimer.singleShot(1000, self.robotDisconnected.emit)

    def cam_stop(self):
        self._logger.debug("RobotCamState unavailable: cam_stop called")
        QTimer.singleShot(1000, self.cameraDisconnected.emit)


class NullRobotMotion(QObject):
    callFunc = pyqtSignal(str, object)
    funcState = pyqtSignal(str, bool, str)
    toggleMotion = pyqtSignal(bool)
    toggleForce = pyqtSignal(bool)
    toggleDetection = pyqtSignal(bool)
    home = pyqtSignal()
    forceController = pyqtSignal()
    sendPoseOn = pyqtSignal()
    sendPoseOff = pyqtSignal()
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
        self._logger = (
            append_child_logger(logger, "null_robot_motion")
            if logger
            else logging.getLogger("picocoms.null_robot_motion")
        )
        self._logger.info("Initialized NullRobotMotion instance")
        self.currentZ = NullSignal("currentZ", self._logger)
        self.currentF = NullSignal("currentF", self._logger)
        self.shutdown = NullSignal("shutdown", self._logger)
        self.toggle_robot_motion_slot.connect(self.toggle_robot_motion)
        self.toggle_wrench_slot.connect(self.toggle_wrench)
        self.toggle_detection_slot.connect(self.toggle_detection)
        self.go_home_slot.connect(self.go_home)
        self.toggle_force_controller_slot.connect(self.toggle_force_controller)
        self.update_force_controller_slot.connect(self.update_force_controller)

    def shutdown_server(self) -> None:
        self._logger.info("RobotMotion unavailable: shutdown_server called")

    def toggle_robot_motion(self, state: bool) -> None:
        self._logger.info(f"Function called: toggle_robot_motion(state={state})")
        print("NOOP")
        self.toggleMotion.emit(state)

    def toggle_wrench(self, state: bool) -> None:
        print("FORCE")
        print("NOOP")
        self._logger.info(f"Function called: toggle_wrench(state={state})")
        self.toggleForce.emit(state)

    def toggle_detection(self, state):
        self._logger.info(f"Function called: toggle_detection(state={state})")
        self.toggleDetection.emit(state)

    def bias_force_b(self):
        """Test with outputs of POST"""
        self._logger.info("Function called: bias_force_b()")

    def go_home(self):
        self._logger.info("Function called: go_home()")
        QTimer.singleShot(1000, self.home.emit)
        print("go_home called")

    def send_pose_on(self):
        self._logger.debug(f"called _call: toggle_send_pose(state={True})")
        QTimer.singleShot(1000, self.sendPoseOn.emit)
        print("Emitting sendPoseOn")

    def send_pose_off(self):
        self._logger.debug(f"called _call: toggle_send_pose(state={False})")
        QTimer.singleShot(1000, self.sendPoseOff.emit)
        print("Emitting sendPoseOff")

    def toggle_force_controller(self, state, desired_force=None):
        self._logger.debug(
            f"called _call: toggle_force_controller(state={state}, desired_force={desired_force})"
        )

    def update_force_controller(self, settings):
        self._logger.debug(
            "called configure_force_controller(settings=%s)", settings
        )

    # def stop_timer(self) -> None:
    #     self._logger.debug("called stop_timer: Timer stopped in", QThread.currentThread())
    #     if self.timer and self.timer.isActive():

    def shutdown_server(self):
        self._logger.debug("called shutdown_server()")

    def move_after_measurement(self):
        self._logger.debug("called _call: move_after_measurement()")


class NullProgressBar(QObject):
    barValue = pyqtSignal(int)
    barFinished = pyqtSignal()

    def __init__(self, mode: str, inputs: dict, parent=None):
        super().__init__(parent)

        # self.config = configSingleton.get_instance()
        # ----- Bar configuration -----
        self.mode = mode
        self.inputs = inputs
        self.timer_interval_ms = 25  # Put these in config
        self.max_bar_value = 10000  # Put these in config

        # ----- Time/Progress -----
        self.measurement_start_time = None
        self.measurement_complete_check = False
        self.timer = None
        self.current_progress = 0
        self.progress_remaining = 1.0

        # ----- Last measurement -----
        self.last_update_time = None
        self.last_progress = 0.0
        self.target_end_time = None
        self.initial_remaining_time = None

        # ----- Estimation -----
        self.current_estimation = None
        self.total_nodes = None
        self.current_node = None
        self.coord_path = None
        self.time_to_node = {}
        self.image_time_start = None
        self.state = None

    # ----------------------------------------------------------------------
    # Timer Start/Stop
    # ----------------------------------------------------------------------
    def _create_qtimer(self) -> None:
        """Create and connect QTimer"""
        self.timer = QTimer()
        self.timer.timeout.connect(self._on_timer_timeout)

    def stop_timer(self):
        """Stop the timer"""
        if self.timer and self.timer.isActive():
            self.timer.stop()
            print("pbar timer stopped")

    def measurement_start(self, start_time=None):
        """Start timing"""
        if not self.timer:
            self._create_qtimer()
        now = self._now()
        self.measurement_start_time = start_time if start_time is not None else now

        self.current_progress = 0.0
        self.last_update_time = now
        self.last_progress = 0.0

        if self.mode == "point":
            total = float(self.inputs.get("time_point", 1.0))
            self.target_end_time = self.measurement_start_time + total
            self.initial_remaining_time = total
        else:
            self.target_end_time = None
            self.initial_remaining_time = None

        self.timer.start(self.timer_interval_ms)

        if hasattr(self, "_pending_estimation"):
            args = self._pending_estimation
            self.get_estimation(*args)

    # ----------------------------------------------------------------------
    # Internal helpers
    # ----------------------------------------------------------------------
    def _emit_scaled(self) -> None:
        """Scales the progress value for the progress bar"""
        scaled_value = int(
            np.clip(self.current_progress * self.max_bar_value, 0, self.max_bar_value)
        )
        self.barValue.emit(scaled_value)

    def _now(self) -> float:
        return time.time()

    # ----------------------------------------------------------------------
    # External calls
    # ----------------------------------------------------------------------
    def get_measurement_complete(self, completed: bool):
        """Calls when measurement is completed"""
        self.measurement_complete_check = completed

    def get_state(self, state: str):
        """
        Get current state of image measurement
        'image' or 'point'
        """
        self.state = state

    def get_estimation(
        self, est_time: float, total_nodes: int = None, coord_path: np.ndarray = None
    ):
        """
        Gets estimated time and related parameters.
        Called at each node to update at each one
        """
        if self.measurement_start_time is None:
            self._pending_estimation = (est_time, total_nodes, coord_path)
            return

        now = self._now()

        self.current_estimation = est_time + self.inputs.get(f"time_{self.mode}", 0.0)

        if total_nodes is not None:
            self.total_nodes = total_nodes
        if coord_path is not None:
            self.coord_path = coord_path

        new_target = self.measurement_start_time + self.current_estimation

        self._update_progress(now)

        self.last_update_time = now
        self.last_progress = self.current_progress
        self.target_end_time = new_target
        self.initial_remaining_time = max(self.target_end_time - now, 1e-6)

        # print(
        #     f"some estimations, current_est = {self.current_estimation}, time_left = {self.initial_remaining_time}"
        # )

    def abort(self):
        self.stop_timer()

    # ----------------------------------------------------------------------
    # Timer logic
    # ----------------------------------------------------------------------
    def _on_timer_timeout(self):
        """Logic for each timer tick"""
        now = self._now()

        if self.measurement_complete_check:
            if not self.target_end_time:
                self.target_end_time = now + 1.0
                self.last_update_time = now
                self.last_progress = self.current_progress
                self.initial_remaining_time = 1.0
            self._update_progress(now)

            if self.current_progress >= 1.0:
                self._emit_scaled()
                self.stop_timer()
                # print(self.time_to_node)
                return
            self._emit_scaled()
            return

        self._update_progress(now)
        self._emit_scaled()

    # ----------------------------------------------------------------------
    # Progress updates
    # ----------------------------------------------------------------------
    def _update_progress(self, current_time):
        """Each timer tick updates the progress"""
        if self.target_end_time and self.last_update_time:
            if current_time >= self.target_end_time:
                self.current_progress = 1.0
                return

            elapsed = current_time - self.last_update_time
            remaining = self.initial_remaining_time
            # print(f"estimated time remaining at node {self.current_node}: {remaining}")
            fraction = elapsed / remaining if remaining > 0 else 1.0
            self.current_progress = self.last_progress + fraction * (
                1 - self.last_progress
            )
            self.current_progress = float(np.clip(self.current_progress, 0.0, 1.0))
            return

        if self.measurement_start_time:
            default_total = float(self.inputs.get("time_image", 1.0))
            elapsed = current_time - self.measurement_start_time
            self.current_progress = float(np.clip(elapsed / default_total, 0.0, 1.0))

    def _complete_bar(self):
        """This is currently obsolete"""
        if self.progress_remaining > 0:
            increment = self.progress_remaining / (1000 / self.timer_interval_ms)
            self.current_progress = min(self.current_progress + increment, 1)
            self.progress_remaining = max(1 - self.current_progress, 0)

    # ----------------------------------------------------------------------
    # Update estimations on node arrivals
    # ----------------------------------------------------------------------
    def on_node_reached(self, node_index: int):
        """
        Called on reaching each node
        Updates estimation time
        """
        if node_index == 0:
            self.image_time_start = self._now()
            self.current_node = 0
            return
        if self.image_time_start is None:
            self.image_time_start = self._now()
            return

        node_duration = self._now() - self.image_time_start
        self.time_to_node[node_index] = node_duration
        self.current_node = node_index
        # print(f"time start: {self.image_time_start},\n time now: {self._now()}")
        # print(f"node duration: {node_duration}")

        if len(self.time_to_node) > 0:
            av_node_time = float(
                list(self.time_to_node.values())[-1] / self.current_node
            )
        else:
            av_node_time = node_duration

        if self.total_nodes:
            remaining_nodes = max(0, self.total_nodes - node_index)

            new_total_estimate = self.measurement_start_time and (
                self._now() - self.measurement_start_time
            ) + remaining_nodes * av_node_time - self.inputs.get(f"time_{self.mode}", 0)
            if new_total_estimate:
                self.get_estimation(new_total_estimate, self.total_nodes)
            # print(f"new estimate: {new_total_estimate}")
            # print(f"node times: {list(self.time_to_node.values())}")
            # print(f"nodes left: {remaining_nodes}")
