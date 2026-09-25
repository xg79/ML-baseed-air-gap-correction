from PyQt6.QtWidgets import (
    QLineEdit,
    QDialog,
    QCheckBox,
    QDoubleSpinBox,
    QSpinBox,
)
from PyQt6.uic import loadUi
from PyQt6.QtCore import pyqtSignal
from picocoms.utils.singleton import configSingleton


class Settings(QDialog):
    configUpdated = pyqtSignal()

    def __init__(self, file, parent=None):
        super(Settings, self).__init__(parent)
        self.setWindowTitle("Settings")
        loadUi(file, self)
        self.setModal(True)
        self.config = configSingleton.get_instance()

        """set default values from config"""

        self.save.clicked.connect(self.save_settings)
        self.cancel.clicked.connect(self.close)
        # self.resize(400, 300)

        self.original_values = {}

        self.mapping = {
            "gui.endo.save_wait_time": self.endo_save_time,
            "gui.menlo.bind": self.menlo_bind,
            "gui.menlo.port": self.menlo_port,
            "gui.paths.logs": self.log_path,
            "gui.paths.results": self.save_path,
            "gui.paths.visual_depth": self.visual_depth,
            "gui.server.secure": self.windows_secure,
            "gui.server.bind": self.windows_bind,
            "gui.server.port": self.windows_port,
            "gui.server.certfile": self.windows_certfile,
            "gui.server.keyfile": self.windows_keyfile,
            "gui.stage.acceleration": self.stage_acceleration,
            "gui.stage.velocity": self.stage_velocity,
            "gui.stage.serial_no": self.stage_serial_no,
            "gui.start_stop.kuka_camera_independant": self.camera_kuka_setup,
            "gui.start_stop.manual_camera_kuka_shutdown": self.camera_kuka_shutdown,
            "gui.start_stop.manual_robot_setup": self.robot_setup,
            "gui.start_stop.manual_robot_shutdown": self.robot_shutdown,
            "gui.thz.point_default.point_time": self.point_time,
            "gui.thz.image_default.point_time": self.image_time,
            "gui.thz.image_default.xmin": self.image_xmin,
            "gui.thz.image_default.xmax": self.image_xmax,
            "gui.thz.image_default.ymin": self.image_ymin,
            "gui.thz.image_default.ymax": self.image_ymax,
            "gui.thz.image_default.dy": self.image_dy,
            "ros.force": self.force,
            "ros.home.orientation.w": self.orientation_w,
            "ros.home.orientation.x": self.orientation_x,
            "ros.home.orientation.y": self.orientation_y,
            "ros.home.orientation.z": self.orientation_z,
            "ros.home.pos.x": self.position_x,
            "ros.home.pos.y": self.position_y,
            "ros.home.pos.z": self.position_z,
            "ros.timeout.default": self.fc_timeout_default,
            "ros.timeout.max": self.fc_timeout_max,
            "ros.server.secure": self.linux_secure,
            "ros.server.bind": self.linux_bind,
            "ros.server.port": self.linux_port,
            "ros.server.certfile": self.linux_certfile,
            "ros.server.keyfile": self.linux_keyfile,
        }

        self.set_values(self.config)

    def set_values(self, config):
        for path, widget in self.mapping.items():
            value = self.get_config_value(config, path)
            if value is not None:
                self._set_values(widget, value)
                self.original_values[path] = value

    def get_config_value(self, config, path: str):
        ref = config
        for attr in path.split("."):
            if not hasattr(ref, attr):
                raise AttributeError(f"Invalid config path: {path}")
            ref = getattr(ref, attr)
        return ref

    def set_config_value(self, config, path: str, value):
        attrs = path.split(".")
        ref = config
        for attr in attrs[:-1]:
            ref = getattr(ref, attr)
        setattr(ref, attrs[-1], value)

    def save_settings(self):
        """Save settings to config"""
        for path, widget in self.mapping.items():
            value = self._get_values(widget)
            if self.original_values.get(path) != value:
                if "stage.serial_no" in path:
                    value = str(int(value))
                self.original_values[path] = value
                self.set_config_value(self.config, path, value)
        changes = self.config.reload()
        print(changes)
        self.configUpdated.emit()
        self.close()

    def _set_values(self, widget, value):
        if isinstance(widget, QCheckBox):
            widget.setChecked(value)
        elif isinstance(widget, QDoubleSpinBox):
            widget.setValue(float(value))
        elif isinstance(widget, QSpinBox):
            widget.setValue(int(value))
        elif isinstance(widget, QLineEdit):
            widget.setText(value)

    def _get_values(self, widget):
        if isinstance(widget, QCheckBox):
            return widget.isChecked()
        elif isinstance(widget, QDoubleSpinBox):
            return widget.value()
        elif isinstance(widget, QSpinBox):
            return int(widget.value())
        elif isinstance(widget, QLineEdit):
            return widget.text()
