from PyQt6.QtCore import QObject, pyqtSignal
from PyQt6.QtWidgets import QPushButton
import logging

logger = logging.getLogger(__name__)


class ModeManager(QObject):
    """
    General controller for selected 'mode'
    Contains the paths through the stacked widget, displaying
    the correct page for the mode
    """

    cache_results_page = pyqtSignal(str)

    def __init__(self, text_output, display, parent=None):
        super().__init__(parent)
        self.text_output = text_output
        self.display = display
        logging.debug("ModeManager initialized")

        self.modes = {
            "point": {
                "input_page": 0,
                "measurement_page": 1,
                "results_page": 3,
                "run": "SOMETHING",
            },
            "image": {
                "input_page": 1,
                "measurement_page": 2,
                "results_page": 4,
                "run": "SOMETHING",
            },
        }

        self.current_mode = None
        self.progres_cache = set()
        self.results_cache: set[str] = set()

    def select_mode(self, mode: str):
        """Sets the selected mode"""
        if mode not in self.modes:  # may need a .keys()
            self.text_output.appendPlainText(f"Unexpected mode {mode}")
        self.current_mode = mode

    def to_measurment_page(self):
        """Goes to the correct measurement page for the mode"""
        if self.current_mode is None:
            self.text_output.appendPlainText(
                f"Please select a mode: {self.current_mode}"
            )
        self.display.setCurrentIndex(self.modes[self.current_mode]["measurement_page"])
        self._on_page_change()

    def to_results_page(self):
        """Goes to the correct results page for the mode"""
        if self.current_mode is None:
            self.text_output.appendPlainText(
                f"Please select a mode: {self.current_mode}"
            )
            return
        if self.current_mode not in self.results_cache:
            self.cache_results_page.emit(self.current_mode)
            self.results_cache.add(self.current_mode)
        self.display.setCurrentIndex(self.modes[self.current_mode]["results_page"])

    def _on_page_change(self):
        current_index = self.display.currentIndex()
        current_page = self.display.widget(current_index)

        for button in current_page.findChildren(QPushButton):
            if any(
                key in button.objectName().lower()
                for key in ("view_results", "new_measurement")
            ):
                button.hide()
            if any(key in button.objectName().lower() for key in ("hover", "abort")):
                button.show()

    def on_measurement_finish(self):
        logging.debug("Measurement finished, changing page buttons")
        current_index = self.display.currentIndex()
        current_page = self.display.widget(current_index)

        for button in current_page.findChildren(QPushButton):
            if any(
                key in button.objectName().lower()
                for key in ("view_results", "new_measurement")
            ):
                button.show()
            if any(key in button.objectName().lower() for key in ("hover", "abort")):
                button.hide()
