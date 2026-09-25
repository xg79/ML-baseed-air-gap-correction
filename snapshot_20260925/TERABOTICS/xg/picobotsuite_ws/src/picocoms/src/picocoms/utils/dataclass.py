from PyQt6.QtWidgets import (
    QWidget,
    QVBoxLayout,
    QPushButton,
)
from picocoms.gui.widgets import figure
from dataclasses import dataclass
from typing import Dict, TypedDict, Callable


@dataclass
class States:
    robot_motion_state: bool = False
    get_force_state: bool = False
    detection_state: bool = False
    force_control_state: bool = False
    send_pose_state: bool = False


@dataclass
class FigureWidgets:
    parent: QWidget
    edit_widget: QWidget
    toggle_button: QPushButton


FigureCreationContents = Dict[str, Dict[str, FigureWidgets]]


@dataclass
class CachedFigure:
    plot: figure.PyQtGraphPlotWidget
    layout: QVBoxLayout
    plot_fn: Callable[[], None]


CachedFigures = Dict[str, Dict[str, CachedFigure]]


class FigureComponents(TypedDict):
    viewport: QWidget
    button: QPushButton


FigureRenderingComponents = Dict[str, FigureComponents]
