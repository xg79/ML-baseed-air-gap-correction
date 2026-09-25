import numpy as np
from typing import Mapping
from picocoms.utils.paths import BASE
from PyQt6.QtWidgets import QApplication, QWidget, QVBoxLayout, QSizePolicy
from PyQt6.QtCore import Qt, QCoreApplication
import pyqtgraph as pg
from scipy.interpolate import griddata

# pg.setConfigOptions(background = pg.mkColor(27, 36, 47), foreground = pg.mkColor(200, 200, 200))


# help(pg.setConfigOptions)
class PyQtGraphPlotWidget(QWidget):
    """
    Custom widget for handling pyqtgraph plots
    """

    mode = None
    inputs = None
    results = None

    """
    Here, have decided to use self.class_variable
    Instead of PyQtGraphPlotWidget.class_variable or type(self).class_variable
    """

    def __init__(self, fig_size: tuple[float, float] | None = None, parent=None):
        super().__init__(parent)
        # print("in plotting", QThread.currentThread())
        # Create layout
        self.layout = QVBoxLayout(self)
        self.layout.setContentsMargins(5, 5, 5, 5)
        # self.layout.setSpacing(0)
        self.plot_widget = pg.PlotWidget()
        # Set size policy based on fig_size parameter
        if fig_size:
            # If fig_size is specified, use Fixed size policy
            self.plot_widget.setSizePolicy(
                QSizePolicy.Policy.Fixed, QSizePolicy.Policy.Fixed
            )
            self.plot_widget.setFixedSize(int(fig_size[0]), int(fig_size[1]))
        elif parent:
            # Otherwise inherit from parent
            self.plot_widget.setSizePolicy(parent.sizePolicy())
        else:
            # Default to Expanding
            self.plot_widget.setSizePolicy(
                QSizePolicy.Policy.Expanding, QSizePolicy.Policy.Expanding
            )
        # self.plot_widget.setMouseEnabled(x=False, y=False)
        self.plot_widget.setBackground((27, 36, 47))
        self.plot_widget.setInteractive(False)
        self.plot_widget.showGrid(x=True, y=True, alpha=0.3)
        vb = self.plot_widget.getViewBox()
        vb.setDefaultPadding(0.5)
        # pg.GraphicsScene.wheelEvent()
        self.layout.addWidget(self.plot_widget)

        # Store references for plots
        self.coords = None
        self.circle_item = None
        self.scatter_center = None
        self.interaction_toggle = False

    def toggle_interaction(self) -> None:
        """Enable or disable plot interaction"""
        print(self.interaction_toggle)
        self.interaction_toggle = not self.interaction_toggle
        self.plot_widget.setInteractive(self.interaction_toggle)

    def plot_path(self, coords: np.ndarray) -> None:
        """Creates the progress plot"""
        self.coords = coords
        self.plot_widget.clear()

        # Draw circle
        circle_pen = pg.mkPen(color="b", width=2)
        circle = pg.CircleROI(
            (0 - 25 / 2, 0 - 25 / 2), (25, 25), pen=circle_pen, movable=False
        )
        self.plot_widget.addItem(circle)
        self.circle_item = circle

        # Plot center point
        self.scatter_center = pg.ScatterPlotItem(
            x=[0], y=[0], pen=None, brush=pg.mkBrush("r"), size=8
        )
        self.plot_widget.addItem(self.scatter_center)

        # Plot grid points
        if len(self.coords) > 0:
            scatter_grid = pg.ScatterPlotItem(
                x=self.coords[:, 0],
                y=self.coords[:, 1],
                pen=None,
                brush=pg.mkBrush("b"),
                size=6,
            )
            self.plot_widget.addItem(scatter_grid)

        self.plot_widget.setLabel("bottom", "X", units="mm")
        self.plot_widget.setLabel("left", "Y", units="mm")
        self.plot_widget.enableAutoRange()

    def update_plot(self, i: int) -> None:
        """Updates the progress plot"""
        if self.coords is None:
            return
        if i < 0 or i >= len(self.coords):
            return

        if self.scatter_center is not None:
            self.plot_widget.removeItem(self.scatter_center)
            self.scatter_center = None
        # Plot current point
        scatter_current = pg.ScatterPlotItem(
            x=[self.coords[i, 0]],
            y=[self.coords[i, 1]],
            pen=None,
            brush=pg.mkBrush("r"),
            size=8,
        )
        self.plot_widget.addItem(scatter_current)

        # Plot line to previous point
        if i > 0:
            line = pg.PlotCurveItem(
                x=[self.coords[i - 1, 0], self.coords[i, 0]],
                y=[self.coords[i - 1, 1], self.coords[i, 1]],
                pen=pg.mkPen(color="r", width=0.5, style=Qt.PenStyle.DashLine),
            )
            self.plot_widget.addItem(line)

    @classmethod
    def connect_results(cls, results: dict, mode: str, inputs: dict) -> None:
        cls.results = results
        cls.mode = mode
        cls.inputs = inputs

    @classmethod
    def reset_results(cls):
        cls.mode = None
        cls.results = None
        cls.inputs = None

    def peak2peak(self, data, slice_fraction=0.5):
        if data is None:
            return None
        N_time = data.shape[1]
        wf_cut = data[:, int(N_time * slice_fraction) :].T
        return np.ptp(wf_cut, axis=0)

    def plot_contour(self):
        self.plot_widget.clear()

        self.plot_widget.setLabel("bottom", "X", units="mm")
        self.plot_widget.setLabel("left", "Y", units="mm")

        if self.results["wfs"] is not None and self.results["coords"] is not None:
            wf_p2p = self.peak2peak(self.results["wfs"])
            x = self.results["coords"][:, 0]
            y = self.results["coords"][:, 1]
            wf_min, wf_max = wf_p2p.min(), wf_p2p.max()
            normalized = (
                (wf_p2p - wf_min) / (wf_max - wf_min)
                if wf_max > wf_min
                else np.ones_like(wf_p2p) * 0.5
            )

            # Convert colormap floats to 0-255 integers
            colors = [
                tuple(
                    int(c * 255)
                    for c in pg.colormap.get("viridis").map(val, mode="float")
                )
                for val in normalized
            ]

            scatter = pg.ScatterPlotItem(
                x=x,
                y=y,
                pen=None,
                brush=[pg.mkBrush(color) for color in colors],
                size=8,
            )
            self.plot_widget.addItem(scatter)
        self.plot_widget.enableAutoRange()

    def plot_coord_path(self):
        """Plot coordinate path"""
        self.plot_widget.clear()

        self.plot_widget.setLabel("bottom", "X", units="mm")
        self.plot_widget.setLabel("left", "Y", units="mm")

        if self.results["coords"] is not None:
            coords = self.results["coords"]
            x_data = coords[:, 0]
            y_data = coords[:, 1]
            scatter = pg.ScatterPlotItem(
                x=x_data, y=y_data, pen=None, brush=pg.mkBrush("b"), size=6
            )
            self.plot_widget.addItem(scatter)

        self.plot_widget.enableAutoRange()

    def plot_point_occlusion(self):
        """Plot point occlusion measurements"""
        self.plot_widget.clear()

        self.plot_widget.setLabel("bottom", "Time", units="s")
        self.plot_widget.setLabel("left", "Signal Peak to Peak")

        if self.results["point_wfs"] is not None:
            wf_p2p = self.peak2peak(self.results["point_wfs"])
            num_points = self.results["point_wfs"].shape[0]
            time_axis = np.linspace(0, self.inputs[f"time_{self.mode}"], num_points)

            scatter = pg.ScatterPlotItem(
                x=time_axis, y=wf_p2p, pen=None, brush=pg.mkBrush("b"), size=6
            )
            self.plot_widget.addItem(scatter)

        self.plot_widget.enableAutoRange()

    def plot_force(self):
        """Plot force measurements"""
        self.plot_widget.clear()

        self.plot_widget.setLabel("bottom", "Time", units="s")
        self.plot_widget.setLabel("left", "Force", units="N")

        if self.results["F"] is not None:
            force_data = self.results["F"]
            time_data = self.results["robot_time"]

            scatter = pg.ScatterPlotItem(
                x=time_data, y=force_data, pen=None, brush=pg.mkBrush("b"), size=6
            )
            self.plot_widget.addItem(scatter)

        self.plot_widget.enableAutoRange()

    def plot_z(self):
        """Plot Z axis measurements"""
        self.plot_widget.clear()

        self.plot_widget.setLabel("bottom", "Time", units="s")
        self.plot_widget.setLabel("left", "Z", units="m")

        if self.results["z"] is not None:
            z_data = self.results["z"]
            num_points = self.results["z"].shape[0]
            time_axis = np.linspace(0, self.results["robot_time"][-1], num_points)

            scatter = pg.ScatterPlotItem(
                x=time_axis, y=z_data, pen=None, brush=pg.mkBrush("b"), size=6
            )
            self.plot_widget.addItem(scatter)

        self.plot_widget.enableAutoRange()

    def wheelEvent(self, event):
        if QApplication.keyboardModifiers() == Qt.KeyboardModifier.ControlModifier:
            return super().wheelEvent(event)
        else:
            event.ignore()

    def plot_from_file(file: Mapping[str, np.ndarray | None]) -> None:
        print(1)

    def clear(self):
        self.plot_widget.getPlotItem().clear()
