from PyQt6.QtWidgets import QWidget, QLabel, QVBoxLayout
from PyQt6.QtCore import Qt, QThread, pyqtSignal
from PyQt6.QtGui import QImage, QPixmap
from pathlib import Path
import cv2
import time
import logging

logger = logging.getLogger("picocoms.camera")


class CameraWorker(QThread):
    """Camera capture worker running in its own thread.

    Emits `frame_ready` with the BGR numpy array for each captured frame.
    """

    camera_connected = pyqtSignal()
    frame_ready = pyqtSignal(object)
    error = pyqtSignal(str)

    def __init__(self, camera_index=0, parent=None):
        super().__init__(parent)
        self.camera_index = camera_index
        self._running = False

    def run(self):
        try:
            cap = cv2.VideoCapture(
                "/dev/v4l/by-id/usb-Generic_USB_Camera_200901010001-video-index0",
                cv2.CAP_V4L2
            )
        except Exception as e:
            logger.error(f"Camera open error: {e}")
            return
        self._running = True
        if not cap.isOpened():
            self.error.emit("camera not opened")
            self._running = False
            return
        else:
            self.camera_connected.emit()
        try:
            while self._running:
                status, frame = cap.read()
                if not status:
                    # emit error and continue to avoid blocking GUI
                    self.error.emit("failed read frame")
                    QThread.msleep(30)
                    continue
                # emit the raw BGR frame
                self.frame_ready.emit(frame.copy())
                # control capture rate
                QThread.msleep(30)
        finally:
            try:
                cap.release()
            except Exception:
                pass

    def stop(self):
        self._running = False
        self.wait()


class CameraWidget(QWidget):
    """Connect endoscope feed to GUI (uses CameraWorker to avoid blocking)."""

    cameraConnected = pyqtSignal()

    def __init__(self, parent=None):
        super().__init__(parent)
        # need to check index of camera to run properly
        self.camera_inex = 6

        self.label = QLabel()
        self.label.setAlignment(Qt.AlignmentFlag.AlignCenter)
        layout = QVBoxLayout()
        layout.addWidget(self.label)
        self.setLayout(layout)

        # last_frame stores most recent BGR frame (numpy array)
        self.last_frame = None

        # worker thread to capture frames
        self._worker = CameraWorker(self.camera_inex, self)
        self._worker.frame_ready.connect(self._on_frame)
        self._worker.error.connect(self._on_error)
        self._worker.start()

        self.waiting_time = None
        self.measurement_start_time = None
        self.frame_captured = False
        self.filepath = None
        self.filename = None

        self._worker.camera_connected.connect(self.cameraConnected.emit)

    def _on_frame(self, frame) -> None:
        """Slot invoked in GUI thread when a new frame is available.

        `frame` is BGR numpy array from OpenCV.
        """
        try:
            self.last_frame = frame
            frame_rgb = cv2.cvtColor(frame, cv2.COLOR_BGR2RGB)
            h, w, ch = frame_rgb.shape
            bytes_per_line = ch * w
            qt_image = QImage(
                frame_rgb.data, w, h, bytes_per_line, QImage.Format.Format_RGB888
            )
            self.label.setPixmap(
                QPixmap.fromImage(qt_image).scaled(
                    self.label.size(), Qt.AspectRatioMode.KeepAspectRatio
                )
            )
            if self.measurement_start_time:
                if not self.frame_captured and self.waiting_time is not None:
                    if time.time() - self.measurement_start_time >= self.waiting_time:
                        self._save_frame()
        except Exception:
            # keep GUI stable if conversion fails
            return

    def _on_error(self, message: str) -> None:
        """Handle errors from the worker thread."""
        logger.error(f"Camera error: {message}")

    def start_time(self):
        self.measurement_start_time = time.time()

    def wait_time(self, wait_time):
        self.waiting_time = wait_time

    def get_file_paths(self, filepath: Path, filename: str):
        self.filepath = filepath
        self.filename = filename

    def _save_frame(self) -> None:
        """Save the current frame"""
        if self.filepath is not None:
            if self.last_frame is None:
                return
            try:
                cv2.imwrite(
                    str(self.filepath / f"{self.filename}.png"), self.last_frame
                )
                self.frame_captured = True
            except Exception:
                return

    def reset_for_next_measurement(self):
        self.waiting_time = None
        self.measurement_start_time = None
        self.frame_captured = False
        self.filepath = None
        self.filename = None

    def stop_worker(self) -> None:
        print("stopping endo worker")
        try:
            if hasattr(self, "_worker") and self._worker is not None:
                self._worker.stop()
        except Exception:
            pass
