from PyQt6.QtCore import QObject, pyqtSignal, QThread, QTimer
from PyQt6.QtWidgets import QPlainTextEdit
from picocoms.utils.paths import PARENT_PATH
from picocoms.utils.singleton import configSingleton
import logging
import tarp.client

logger = logging.getLogger("picocoms.robot_cam_state")


class RobotCamState(QObject):
    """
    Currently, exceptions allow for testing, but need to remove in real thing
    """

    robotConnected = pyqtSignal()
    robotTimeout = pyqtSignal()  # NOT USED YET
    robotDisconnected = pyqtSignal()
    robotDTimeout = pyqtSignal()  # NOT USED YET
    cameraConnected = pyqtSignal()
    cameraTimeout = pyqtSignal()  # NOT USED YET
    cameraDisconnected = pyqtSignal()
    cameraDTimeout = pyqtSignal()  # NOT USED YET
    ros_setup = pyqtSignal()
    shutdownRequest = pyqtSignal()
    textOutput = pyqtSignal(str, str)

    def __init__(
        self,
    ):
        super().__init__()

        self.src_path = PARENT_PATH
        self.config = configSingleton.get_instance()

        self.robot_sim = None
        self.robot_real = None
        self.camera = None
        self.server_connected = False
        self.server_connection_counter = 0
        self.max_attempts = 3

        self.shutdownRequest.connect(self.shutdown)

        self.server_url = (
            f"http://{self.config.ros.server.bind}:{self.config.ros.server.port}"
        )
        print("SETUP ROBOTCAM")

        # May need to add try incase it doesnt connect on startup
        self.client = tarp.client.client(self.server_url)
        print("SETUP ROBOTCAM")

    # ----------------------------------------------------------------------
    # Connect to server
    # ----------------------------------------------------------------------
    def connect_to_server(self) -> None:
        logger.debug(f"connect_to_server: attempt {self.server_connection_counter}")
        self.server_connected = False
        print("SERVER CONNECTING...")
        if self.server_connection_counter == 0:
            self.textOutput.emit("kuka_output", "Connecting to serever...")

        if self.server_connection_counter >= self.max_attempts:
            self.textOutput.emit(
                "kuka_output",
                "Connection timed out. Please try again (Check server is hosting)",
            )
            self.server_connection_counter = 0
            return
        try:
            # ----- Connect to server -----
            self.client = tarp.client.client(self.server_url)
            self.server_connected = True
        except Exception as e:
            logger.exception(f"connect_to_server failed: {e}")
            print("SERVER CONNECTION ERROR")
            # self.goToPage.emit(2)

        self.server_connection_counter += 1

        QTimer.singleShot(
            1000, lambda: self._server_connection_status(self.text_output)
        )

    def _server_connection_status(self, tarp_log) -> None:
        print(f"Server connected: {self.server_connected}")
        if not self.server_connected:
            self.connect_to_server(tarp_log)

    def robot_launch_sim(self):
        print("Launching simulation")
        self.robot_sim = True
        self.robotConnected.emit()

    def launch_robot(self):
        print("Launching robot")
        logger.debug("launch_robot: starting")
        self.textOutput.emit("kuka_output", "Robot Status: Launching robot")
        self.client.launch_robot()
        print("called server")
        QThread.sleep(1)
        logger.debug("launch_robot: complete")
        self.robot_real = True
        self.robotConnected.emit()
        if self.camera == True and self.robot_real == True:
            self.ros_setup.emit()

    def launch_cam(self):
        logger.debug("launch_cam: starting")
        if self.robot_real or self.robot_sim is not None:
            self.textOutput.emit(
                "kuka_output", "Robot Status: Launching camera and Robot"
            )
        else:
            self.textOutput.emit(
                "kuka_output", "Camera launching but robot is not running"
            )
        self.client.launch_cam()
        QThread.sleep(1)
        logger.debug("launch_cam: complete")
        self.camera = True
        self.cameraConnected.emit()
        if self.camera == True and self.robot_real == True:
            self.ros_setup.emit()

    def stop_robot(self):
        logger.debug("stop_robot: stopping")
        if self.robot_real is not None:
            self.textOutput.emit("kuka_output", "Robot Status: Stopping robot")
            self.client.stop_robot()
            self.robot_real = None
        else:
            print("Robot not running")
            logger.warning("stop_robot: robot not running")
        self.robotDisconnected.emit()

    def cam_stop(self):
        logger.debug("cam_stop: stopping camera")
        if self.camera is not None:
            self.textOutput.emit("kuka_output", "Robot Status: Stopping camera")
            self.client.cam_stop()
            self.camera = None
        else:
            print("Camera not running")
            logger.warning("cam_stop: camera not running")
        self.cameraDisconnected.emit()

    def shutdown(self):
        self.client.shutdown()


if __name__ == "__main__":
    RobotCamState()
