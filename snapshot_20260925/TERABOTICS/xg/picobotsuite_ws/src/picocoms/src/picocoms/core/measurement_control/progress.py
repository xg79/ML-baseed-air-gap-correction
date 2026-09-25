from PyQt6.QtCore import QObject, pyqtSignal, QTimer
import time
import numpy as np


class ProgressBar(QObject):
    """
    Dynamically controls the progress bar. If point measurement
    the bar is linear to the end of the measurement. If image
    the bar recieves updates at each node and modifies the expected
    finish time.

    Emits:
        barValue (int): The current progress of the measurement
                        (0 - 10,000 (the max value))
        barFinished : Emits when the bar is at 100, so you see it reach 100 before the page moves on
    """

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

    # Example to stop timer from another thread and logging it
    # def stop_timer(self):
    #     """Stop the timer"""
    #     if not self.timer:
    #         return
    #     try:
    #         current_thread = QThread.currentThread()
    #         timer_thread = self.timer.thread()
    #         # If called from the same thread, stop directly
    #         if current_thread == timer_thread:
    #             if self.timer.isActive():
    #                 self.timer.stop()
    #                 print("pbar timer stopped")
    #         else:
    #             # Queue the stop call to the timer's thread
    #             try:
    #                 import logging, traceback

    #                 logger = logging.getLogger("picocoms.progress")
    #                 logger.warning("stop_timer called from different thread; queuing stop on timer thread")
    #                 stack = "".join(traceback.format_stack())
    #                 logger.debug("stop_timer caller stack:\n%s", stack)
    #             except Exception:
    #                 pass
    #             QMetaObject.invokeMethod(self.timer, "stop", Qt.ConnectionType.QueuedConnection)
    #     except Exception:
    #         # Best-effort stop; don't raise during application exit
    #         try:
    #             if self.timer and self.timer.isActive():
    #                 self.timer.stop()
    #         except Exception:
    #             pass

    def measurement_start(self, start_time=None):
        """Start timing"""
        # print("started in 'progress'")
        if not self.timer:
            self._create_qtimer()
            # print(f"Timer started!\n{self.current_estimation}")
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
        # print("Emitting scaled")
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
        print("getting state in progress")
        self.state = state

    def get_estimation(
        self, est_time: float, total_nodes: int = None, coord_path: np.ndarray = None
    ):
        """
        Gets estimated time and related parameters.
        Called at each node to update at each one
        """
        print("Getting estimation")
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
