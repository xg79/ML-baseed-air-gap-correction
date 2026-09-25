from PyQt6.QtWidgets import (
    QWidget,
    QLineEdit,
    QPlainTextEdit,
)
from PyQt6.QtCore import pyqtSignal
from picocoms.gui.eventfilters import filters
from picocoms.utils.singleton import configSingleton


class Inputs(QWidget):
    """
    Widget to read the selected THz measurement mode,
    read in the parameters for the selected mode

    Modes:
        - Image
            - 6 Parameters  time_entryI
                            xmin
                            xmax
                            ymin
                            ymax
                            dy
        - Point
            - 1 Parameter   time_entryP

        - force

    """

    valueChanged = pyqtSignal(str, float)
    invalidEntry = pyqtSignal(str, str)
    confirmValues = pyqtSignal(dict)
    unfocusElement = pyqtSignal(str, float)
    fileName = pyqtSignal(str, str)

    def __init__(
        self,
        folder: QLineEdit,
        file: QLineEdit,
        time_point: QLineEdit,
        time_image: QLineEdit,
        xmin: QLineEdit,
        xmax: QLineEdit,
        ymin: QLineEdit,
        ymax: QLineEdit,
        dy: QLineEdit,
        force: QLineEdit,
        text_output: QPlainTextEdit,
        defaults: dict,
        paths: dict,
        parent: QWidget | None = None,
    ) -> None:
        super().__init__(parent)

        self.config = configSingleton.get_instance()

        self.text_output = text_output
        self.defaults = defaults
        self.path_defaults = paths

        # ----- Define variables -----
        self.folder = folder
        self.file = file
        self.time_point = time_point
        self.time_image = time_image
        self.xmin = xmin
        self.xmax = xmax
        self.ymin = ymin
        self.ymax = ymax
        self.dy = dy
        self.force = force

        self.point_entries: dict[str, QLineEdit] = {
            "time_point": time_point,
            "force": force,
        }
        self.image_entries: dict[str, QLineEdit] = {
            "xmin": xmin,
            "xmax": xmax,
            "ymin": ymin,
            "ymax": ymax,
            "dy": dy,
            "time_image": time_image,
            "force": force,
        }

        self.file_entries: dict[str, QLineEdit] = {
            "folder": folder,
            "file": file,
        }

        self._filters = []
        self._install_filters(self.point_entries, self.defaults)
        self._install_filters(self.image_entries, self.defaults)
        self._install_filters(self.file_entries, self.path_defaults)

        self._setup_fields(self.point_entries, self.defaults)
        self._setup_fields(self.image_entries, self.defaults)
        self._setup_fields(self.file_entries, self.path_defaults)

    # def update_default_dicts(self, point_dict: dict, image_dict: dict, file_dict: dict):
    #     self.point_entries = point_dict
    #     self.image_entries = image_dict
    #     self.file_entries = file_dict

    def _install_filters(self, entry_dict: dict, defaults: dict) -> None:
        filter_tab = filters.FilterTab(entry_dict, defaults)
        filter_highlight = filters.FilterHighlight(entry_dict)

        # Have to store filters so they arent garbage collected
        self._filters.append(filter_tab)
        self._filters.append(filter_highlight)
        for line_edit in entry_dict.values():
            line_edit.installEventFilter(filter_tab)
            line_edit.installEventFilter(filter_highlight)

    def _setup_fields(self, entries: dict, default: dict) -> None:
        for key, widget in entries.items():
            widget.setPlaceholderText(str(default[key]()))
            # Read parameters if text changed
            widget.returnPressed.connect(
                lambda w=widget, e=entries: self._handle_enter(w, e)
            )
            widget.editingFinished.connect(
                lambda k=key, w=widget: self._read_value(k, w, default)
            )

    def _read_value(self, key: str, widget: QLineEdit, default: dict) -> None:
        text = widget.text().strip()
        if not text:
            widget.setText(str(default[key]()))
            return

        if default == self.path_defaults:
            try:
                self._validate_file_name(text)
                self.fileName.emit(key, text)
            except Exception:
                self.invalidEntry.emit(text, "invalid file")
                print("READ VALUE ERROR")
        else:
            try:
                val = float(text)
                self.valueChanged.emit(key, val)
            except ValueError:
                self.invalidEntry.emit(text, "Invalid entry")
                print("READ VALUE ERROR")

    def _validate_file_name(self, name):
        print(name)
        return

    def updated_config(self):
        for key, widget in self.point_entries.items():
            widget.setPlaceholderText(str(self.defaults[key]()))
        for key, widget in self.image_entries.items():
            widget.setPlaceholderText(str(self.defaults[key]()))
        for key, widget in self.file_entries.items():
            widget.setPlaceholderText(str(self.path_defaults[key]()))

    def _handle_enter(self, widget: QLineEdit, group: dict) -> None:
        widgets = list(group.values())
        try:
            idx = widgets.index(widget)
        except ValueError:
            print("VALUE ERROR")
            return

        if idx < len(widgets) - 1:
            widgets[idx + 1].setFocus()
        else:
            widget.clearFocus()
