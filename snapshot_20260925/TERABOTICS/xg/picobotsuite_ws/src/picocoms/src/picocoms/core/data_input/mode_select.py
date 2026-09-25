from PyQt6.QtWidgets import (
    QWidget,
    QRadioButton,
    QPlainTextEdit,
)
from PyQt6.QtCore import pyqtSignal
from picocoms.utils.append import thread_safe_append_bottom


class ThzModeSelect(QWidget):
    """
    Class to read the selected THz measurement mode

    Modes:
        - Image
        - Point

    Emits:
        - modeCHanged (bool, None | int, str):  - bool: has section expanded
                                                - None | int : previous page number
                                                - str: mode
    """

    modeChanged = pyqtSignal(bool, object, str)

    def __init__(
        self,
        imaging_button: QRadioButton,
        point_button: QRadioButton,
        text_output: QPlainTextEdit,
        parent: QWidget | None = None,
    ) -> None:
        super().__init__(parent)

        self.imaging_button = imaging_button
        self.point_button = point_button
        self.text_output = text_output

        self.imaging_button.clicked.connect(self._on_image_mode)
        self.point_button.clicked.connect(self._on_point_mode)

        self.expaned = False
        self.previous = None

    def _on_image_mode(self) -> None:
        """When selecting 'image'"""
        if self.imaging_button.isChecked():
            self.modeChanged.emit(self.expaned, self.previous, "image")
            if self.previous != 1:
                thread_safe_append_bottom(
                    self.text_output, "Image measurement selected"
                )
                # self.text_output.appendPlainText("Image measurement selected")
            self.expaned = True
            self.previous = 1

    def _on_point_mode(self) -> None:
        """When selecting 'point'"""
        if self.point_button.isChecked():
            self.modeChanged.emit(self.expaned, self.previous, "point")
            self.expaned = True
            if self.previous != 0:
                thread_safe_append_bottom(
                    self.text_output, "Point measurement selected"
                )
                # self.text_output.appendPlainText("Point measurement selected")
            self.previous = 0
