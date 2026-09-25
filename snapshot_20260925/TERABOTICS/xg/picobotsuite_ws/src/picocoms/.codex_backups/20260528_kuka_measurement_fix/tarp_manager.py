from PyQt6.QtCore import QObject, pyqtSignal, QTimer
from typing import Dict
from functools import partial
import tarp.client
from picocoms.core.measurement_control import tarp_helpers
from picocoms.config.config import Config
import time
import logging

logger = logging.getLogger("picocoms.tarp_manager")


class tarpManager(QObject):
    """
    Control all interactions via TARP (with the server).
    These include:  - Controlling the stage
                    - Sending data from the stage and THz
                    - Communication with the Menlo system

    Emits:
            - abort                                     :   A signal when pressing the "abort" button.
                                                            This will stop the measurement, movement of
                                                            the stage, move the arm to the home position
                                                            and svae the recorded data with a flag

            - coordGrid (np.ndarray)                    :   The coordinate grid path using the input values.
                                                            This is for the updating plot

            - estimatedTime (float, int, np.ndarray)    :   Initial data for the movement. This is the
                                                            initial estimated time, the total number of nodes
                                                            and the coordinate grid path. These are for
                                                            the progress bar

            - imageFinished                             :   A signal when the "image" measurement has finished

            - measurementFinished (bool)                :   General signal for "point" and "image" measurements.
                                                            Emits "True" when they whole process has finished

            - measurementStartTime (flaot)              :   Time when measurement starts

            - measuremeentState (str)                   :   The current state of an "image" measurement.
                                                            Can either be "point" or "image"

            - nodeNumber (int)                          :   Recieves the current node number from tarp_helper
                                                            and emits the same value

            - pointFinished (np.ndarray)                :   The wf array from a point measurement of X seconds

            - refFinished (np.nparray)                  :   The wf array from a reference pulse

            - thzConnection (np.ndarray)                      ;   The time axis of the Menlo system
    """

    abort = pyqtSignal()
    coordGrid = pyqtSignal(object)
    estimatedTime = pyqtSignal(float, int, object)
    imageFinished = pyqtSignal()
    measurementFinished = pyqtSignal(bool)
    measurementStartTime = pyqtSignal(float)
    measurementState = pyqtSignal(str)
    nodeNumber = pyqtSignal(int)
    pointFinished = pyqtSignal(object)
    refFinished = pyqtSignal(object)
    thzConnection = pyqtSignal(object)
    serverConnected = pyqtSignal()
    serverConnectionFailed = pyqtSignal()
    goToPage = pyqtSignal(int)
    stageConnection = pyqtSignal()
    stageConnectionFailed = pyqtSignal()
    textOutput = pyqtSignal(str, str)
    HOMEStage = pyqtSignal()
    homeStage = pyqtSignal()
    stageConnected = pyqtSignal()
    stageDisconnected = pyqtSignal()

    def __init__(self, config: Config, parent: QObject | None = None):
        super().__init__(parent)
        """
        Add some settings to config file
        """

        # ----- Read from config -----
        self.config = config
        self.server_url = (
            f"http://{self.config.gui.server.bind}:{self.config.gui.server.port}"
        )
        self.serial_number = self.config.gui.stage.serial_no
        self.picobot_freq = 11

        self.client = None

        # ----- Initialise variables -----
        self.est_time = None
        self.coord_path = None

        self.device_connected = False
        self.server_connected = False
        self.thz_connection = False
        self.device_connection_counter = 0
        self.server_connection_counter = 0
        self.max_attempts = 3

    # ----------------------------------------------------------------------
    # Connect to server
    # ----------------------------------------------------------------------
    def connect_to_server(self) -> None:
        logger.debug(f"connect_to_server: attempt {self.server_connection_counter}")
        self.server_connected = False
        print("SERVER CONNECTING...")
        if self.server_connection_counter == 0:
            self.textOutput.emit("tarp_output", "Connecting to serever...")

        if self.server_connection_counter >= self.max_attempts:
            self.textOutput.emit(
                "tarp_output",
                "Connection timed out. Please try again (Check server is hosting)",
            )

            self.server_connection_counter = 0
            self.serverConnectionFailed.emit()

            return
        try:
            # ----- Connect to server -----
            self.client = tarp.client.client(self.server_url)
            self.server_connected = True

            print("SERVER CONNECTED")
            # ----- Helper class -----
            self.tarpAsync = tarp_helpers.runAsyncFunction(self.client)

            # ----- Connect pyatSignals -----
            self.tarpAsync.nodeReached.connect(self.nodeNumber.emit)
            self.tarpAsync.measurementFinished.connect(self.imageFinished.emit)
            self.homeStage.connect(self.home_device)
            self.HOMEStage.connect(self.HOME_device)
            self.stageConnected.connect(self.HOME_device)

            # ----- Emit pyqtsignals -----
            self.serverConnected.emit()

            # ----- Init THz -----
            self.init_thz()

        except Exception as e:
            logger.exception(f"connect_to_server failed: {e}")
            print("SERVER CONNECTION ERROR")
            # self.goToPage.emit(2)

        self.server_connection_counter += 1

        QTimer.singleShot(1000, self._server_connection_status)

    def _server_connection_status(self) -> None:
        print(f"Server connected: {self.server_connected}")
        if not self.server_connected:
            self.connect_to_server()

    # ----------------------------------------------------------------------
    # Connect to stage
    # ----------------------------------------------------------------------
    def get_settings(self) -> None:
        logger.debug(f"get_settings: attempt {self.device_connection_counter}")
        """
        Attempt to connect to the stage
        If attempt takes over 5s, automatically retry
        """
        if self.server_connected:
            self.device_connected = False
            if self.device_connection_counter == 0:
                self.textOutput.emit("kuka_output", "Connecting to M30XY...")

            if self.device_connection_counter >= self.max_attempts:
                self.textOutput.emit(
                    "kuka_output", "Cannot find M30XY. Please try again"
                )
                self.device_connection_counter = 0
                self.stageConnectionFailed.emit()

                return
            try:
                # self.start_sim()
                self.connect_stage()
                self.start_polling()
                self._settings()
                self._home_parameters()
                self._set_velocity()
                self.device_connected = True
                self.stageConnected.emit()
                self.textOutput.emit("kuka_output", "M30XY stage connected")

            except Exception as e:
                self.device_connected = False
                logger.exception(f"get_settings failed: {e}")
                print("DEVICE CONNECTION ERROR")
            self.device_connection_counter += 1
            QTimer.singleShot(100, self._device_connection_status)

    def _device_connection_status(self) -> None:
        if not self.device_connected:
            self.get_settings()

    # ----------------------------------------------------------------------
    # Individual settings initialisations/terminations
    # ----------------------------------------------------------------------
    def start_sim(self) -> None:
        """Starts the Kinesis simulation"""
        self.client.start_sim()

    def connect_stage(self) -> None:
        """Connects M30XY and TeraSmart"""
        connect_stage = self.tarpAsync.run("build_device", self.serial_number)
        if connect_stage is not None:
            self.stageConnection.emit()

    def reconnect_stage(self) -> None:
        self.end_polling()
        self.connect_stage()

    def init_thz(self) -> None:
        connected_thz = self.client.init_THz(
            self.config.gui.menlo.bind, self.config.gui.menlo.port
        )
        if connected_thz is not None:
            self.thzConnection.emit(connected_thz)
            self.thz_connection = True


    def connect_thz(self) -> None:
        connected_thz = self.client.connect_thz()
        if connected_thz is not None:
            print("THz time axis length:", len(connected_thz))
            self.thzConnection.emit(connected_thz)
            self.thz_connection = True
            return
        self.thzConnection.emit(False)

    def start_polling(self) -> None:
        """Begin M30XY channel polling"""
        polling = self.tarpAsync.run("start_poll", self.serial_number)

    def _settings(self) -> None:
        """Retrieve M30XY settings"""
        setting_result = self.tarpAsync.run("get_settings", self.serial_number)

    def _set_velocity(self) -> None:
        """Set M30XY velocity parameters"""
        set_vel = self.client.set_vel_params(
            self.serial_number,
            self.config.gui.stage.velocity,
            self.config.gui.stage.acceleration,
        )
        print(set_vel)

    def _home_parameters(self) -> None:
        """Define home parameters (0,0)"""
        home_params = self.client.get_home_params(self.serial_number)

    def end_polling(self) -> None:
        """End M30XY channel polling"""
        end_poll = self.client.end_poll(self.serial_number)

    def end_sim(self) -> None:
        """Ends the Kinesis simulation"""
        self.client.end_sim()

    def abort_measurement(self) -> None:
        self.tarpAsync._stop_flag = True
        self.textOutput.emit("main_output", "Measurement Aborted")
        print("abort pressed")

    def remove_stop_flag(self) -> None:
        self.tarpAsync._stop_flag = False
        self.client.remove_stop_flag()

    def ensure_device_enabled(self) -> bool:
        if not self.client.is_device_enabled(self.serial_number):
            self.textOutput.emit(
                "main_output", "Stage is not enabled. Please reconnect"
            )
            self.stageDisconnected.emit()
            return False
        return True
    # ----------------------------------------------------------------------
    # Home the stage
    # ----------------------------------------------------------------------
    def home_device(self) -> None:
        """Homes M30XY, currently breaks if moving"""
        try:
            print("Trying to home device...")
            if not self.ensure_device_enabled():
                print("Device not enabled, cannot home")
                return
            homing = self.tarpAsync.run("home", self.serial_number)
            self.textOutput.emit("main_output", "Homing M30XY...")
            self.textOutput.emit("main_output", homing)
        except Exception as e:
            print("Error occurred while homing device:", e)

    def HOME_device(self) -> None:
        try:
            if not self.ensure_device_enabled():
                return
            HOME = self.tarpAsync.run("HOME", self.serial_number)
        except Exception as e:
            print("Error occurred while calling HOME:", e)

    # ----------------------------------------------------------------------
    # Get the coordinates for the measurement
    # ----------------------------------------------------------------------
    def generate_coords(self, param_vals: Dict) -> None:
        """Calculate the path node coordinates"""
        helper = tarp_helpers.pathFunctions(
            param_vals,
            self.config.gui.stage.velocity,
            self.config.gui.stage.acceleration,  # may need a .keys()
            self.picobot_freq,
        )
        self.coord_path = helper.generate_grid()
        self.est_time = helper.travel_time()
        self.number_of_nodes = helper.no_path_nodes()
        self.estimatedTime.emit(self.est_time, self.number_of_nodes, self.coord_path)

    # ----------------------------------------------------------------------
    # Run the THz measurement
    # ----------------------------------------------------------------------
    def run_measurement(self, mode: str, inputs: dict) -> None:
        """Run measurement for both "point" and "image" measurements"""
        logger.debug(f"run_measurement: mode={mode}")
        
        if not self.ensure_device_enabled():
            return

        if mode == "image":
            self.generate_coords(inputs)
            self.coordGrid.emit(self.coord_path)
        self.measurementState.emit("Homing")

        self.measurementStartTime.emit(time.time())

        self.textOutput.emit("main_output", "Beginning measurement ...")

        ref_pulse = self.tarpAsync.run("ref_pulse")
        self.refFinished.emit(ref_pulse)
        self.measurementState.emit("point")

        point = self.tarpAsync.run("point_measure", inputs["time_" + mode])
        #self.pointFinished.emit(point)

        # Save endoscope image around here

        if mode == "image":
            if not self.tarpAsync._stop_flag:
                self.measurementState.emit("Moving to start position...")
                try:
                    move_to_start = self.tarpAsync.run(
                        "image_init_pos", self.serial_number, self.coord_path
                    )
                    # print(move_to_start)
                    self.nodeNumber.emit(0)
                except Exception as e:
                    print(e)
                self.measurementState.emit("image")
                # print(self.coords)
                try:
                    image_seconds = self.tarpAsync.run(
                        "image_movement",
                        self.serial_number,
                        self.coord_path,
                        callback=partial(
                            self.client.check_result_len,
                            serial_no=self.serial_number,
                        ),
                    )
                except Exception as e:
                    print(e)
        logger.debug("run_measurement: complete")
        print("Emitting measurement finished signal")
        self.measurementFinished.emit(True)
        print("Calling home_device")
        #self.home_device()

    def stop_thz(self):
        self.client.stop_thz()