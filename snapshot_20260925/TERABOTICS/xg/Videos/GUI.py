#!/usr/bin/env python3
import json
import os
import signal
import shlex
import socket
import subprocess
import sys
import math
import threading
import time
from collections import deque
from urllib.error import HTTPError, URLError
from urllib.request import urlopen

import dynamic_reconfigure.client
import rospy
import rosnode
from geometry_msgs.msg import (
    PointStamped,
    PoseStamped,
    TransformStamped,
    WrenchStamped,
)
from picobot_control.srv import SensorBias, SensorBiasRequest
from std_msgs.msg import Bool, Float64, String
from std_srvs.srv import SetBool
from PyQt5.QtCore import QPointF, Qt, QTimer, pyqtSignal
from PyQt5.QtGui import QColor, QPainter, QPen, QPolygonF
from PyQt5.QtWidgets import (
    QApplication,
    QCheckBox,
    QDoubleSpinBox,
    QGridLayout,
    QGroupBox,
    QLabel,
    QPushButton,
    QSlider,
    QVBoxLayout,
    QWidget,
)


ROS_SETUP_FILE = os.environ.get(
    "AIRGAP_ROS_SETUP_FILE",
    "/opt/ros/noetic/setup.bash",
)
ROBOT_WORKSPACE_SETUP_FILE = os.environ.get(
    "AIRGAP_ROBOT_WS_SETUP_FILE",
    "/home/picobothz/picobotsuite_ws/devel/setup.bash",
)
AIRGAP_VENV_ACTIVATE_FILE = os.environ.get(
    "AIRGAP_VENV_ACTIVATE_FILE",
    "/home/picobothz/Videos/venv/bin/activate",
)
AIRGAP_PYTHON = os.environ.get(
    "AIRGAP_PYTHON",
    "/home/picobothz/Videos/venv/bin/python3",
)


GUI_DIRECTORY = os.path.dirname(os.path.abspath(__file__))
BUNDLED_LIVE_CLIENT_DIRECTORY = os.path.join(
    GUI_DIRECTORY,
    "hospital_airgap_gp",
    "force_prior_replay_table_scan2",
    "live_client",
)


def first_existing_path(*candidates):
    for candidate in candidates:
        if os.path.isfile(candidate):
            return candidate
    return candidates[0]


DEFAULT_AIRGAP_CLIENT_SCRIPT = first_existing_path(
    os.path.join(BUNDLED_LIVE_CLIENT_DIRECTORY, "air_gap_client_force_prior.py"),
    os.path.join(GUI_DIRECTORY, "air_gap_client_force_prior.py"),
    os.path.join(GUI_DIRECTORY, "air_gap_client.py"),
    "/home/picobothz/Videos/air_gap_client.py",
)
AIRGAP_CLIENT_SCRIPT = os.environ.get(
    "AIRGAP_CLIENT_SCRIPT",
    DEFAULT_AIRGAP_CLIENT_SCRIPT,
)
AIRGAP_MODEL_ARTIFACT = os.environ.get(
    "AIRGAP_MODEL_ARTIFACT",
    first_existing_path(
        os.path.join(
            os.path.dirname(AIRGAP_CLIENT_SCRIPT),
            "amplitude_phase_predictive_loss_v3.json",
        ),
        os.path.join(
            BUNDLED_LIVE_CLIENT_DIRECTORY,
            "amplitude_phase_predictive_loss_v3.json",
        ),
        os.path.join(
            GUI_DIRECTORY,
            "amplitude_phase_predictive_loss_v3.json",
        ),
        os.path.join(
            os.path.dirname(AIRGAP_CLIENT_SCRIPT),
            "amplitude_phase_force_prior_v2.json",
        ),
        os.path.join(
            BUNDLED_LIVE_CLIENT_DIRECTORY,
            "amplitude_phase_force_prior_v2.json",
        ),
        os.path.join(
            GUI_DIRECTORY,
            "amplitude_phase_force_prior_v2.json",
        ),
    ),
)
AIRGAP_MODEL_MODULE = os.path.join(
    os.path.dirname(AIRGAP_CLIENT_SCRIPT),
    "amplitude_phase_model.py",
)
AIRGAP_HEALTH_URL = os.environ.get(
    "AIRGAP_HEALTH_URL",
    "http://127.0.0.1:5000/health",
)
AIRGAP_FORCE_CONTROLLER_SERVICE = os.environ.get(
    "AIRGAP_FORCE_CONTROLLER_SERVICE",
    "/picobot_gui/set_force_controller",
)
AIRGAP_LIFT_DISTANCE_M = float(os.environ.get(
    "AIRGAP_LIFT_DISTANCE_M",
    "0.02",
))
AIRGAP_MOTION_FRAME_ID = os.environ.get(
    "AIRGAP_MOTION_FRAME_ID",
    "iiwa_link_0",
)
AIRGAP_LIFT_WAIT_S = float(os.environ.get(
    "AIRGAP_LIFT_WAIT_S",
    "6.0",
))
AIRGAP_CORRECTION_WAIT_S = float(os.environ.get(
    "AIRGAP_CORRECTION_WAIT_S",
    "6.0",
))
AIRGAP_MOTION_TIMEOUT_S = float(os.environ.get(
    "AIRGAP_MOTION_TIMEOUT_S",
    "30.0",
))
AIRGAP_POSITION_TOLERANCE_M = float(os.environ.get(
    "AIRGAP_POSITION_TOLERANCE_M",
    "0.002",
))
AIRGAP_ORIENTATION_TOLERANCE_DEG = float(os.environ.get(
    "AIRGAP_ORIENTATION_TOLERANCE_DEG",
    "1.0",
))
AIRGAP_MOTION_SETTLE_S = float(os.environ.get(
    "AIRGAP_MOTION_SETTLE_S",
    "0.5",
))
AIRGAP_STATIONARY_POSITION_M = float(os.environ.get(
    "AIRGAP_STATIONARY_POSITION_M",
    "0.0005",
))
AIRGAP_STATIONARY_ORIENTATION_DEG = float(os.environ.get(
    "AIRGAP_STATIONARY_ORIENTATION_DEG",
    "0.25",
))


def artifact_name(path):
    try:
        with open(path) as stream:
            return str(json.load(stream).get("artifact_name", "unknown"))
    except (OSError, ValueError, TypeError):
        return "unknown"


EXPECTED_AIRGAP_MODEL_NAME = artifact_name(AIRGAP_MODEL_ARTIFACT)


def configured_value(name, default):
    return os.environ.get(name, str(default))


DEFAULT_THZ_GAIN_RAD_PER_M = float(
    configured_value("AIRGAP_THZ_GAIN_RAD_PER_M", "52.0")
)


FORCE_CONTROLLER_CONFIG_KEYS = (
    "desired_force",
    "auto_ramp_force",
    "ramp_start_force",
    "ramp_max_force",
    "force_ramp_rate",
    "ramp_start_margin",
    "ramp_control_scale",
    "max_dZ",
    "max_travel_m",
    "orientation_mode",
    "enable_thz_orientation",
    "thz_k_ang",
    "thz_ang_max",
    "thz_deadband_m",
    "thz_timeout",
    "thz_contact_enable_N",
    "force_xy_k_ang",
    "force_xy_ang_max",
    "force_xy_deadband_N",
    "force_xy_contact_enable_N",
    "force_xy_filter_alpha",
    "force_xy_total_angle_limit",
    "force_xy_swap_axes",
    "force_xy_reverse_roll",
    "force_xy_reverse_pitch",
)


# These values match the current v3 supervised hardware-test configuration.
# Explicit shell environment variables still take precedence.
AIRGAP_CLIENT_ENV = {
    "AIRGAP_MODEL_ARTIFACT": AIRGAP_MODEL_ARTIFACT,
    "AIRGAP_ENABLE_STAGE": "1",
    "AIRGAP_ENABLE_FORCE_PRIOR": "1",
    "AIRGAP_ENABLE_EARLY_STOP": configured_value(
        "AIRGAP_ENABLE_EARLY_STOP", "1"
    ),
    "AIRGAP_EARLY_STOP_STABLE_UPDATES": configured_value(
        "AIRGAP_EARLY_STOP_STABLE_UPDATES", "3"
    ),
    "AIRGAP_EARLY_STOP_CENTROID_TOLERANCE_MM": configured_value(
        "AIRGAP_EARLY_STOP_CENTROID_TOLERANCE_MM", "1.5"
    ),
    "AIRGAP_EARLY_STOP_DIRECTIONS": configured_value(
        "AIRGAP_EARLY_STOP_DIRECTIONS",
        "good_contact,global,left,right,top,bottom",
    ),
    "AIRGAP_FORCE_PRIOR_STRENGTH": configured_value(
        "AIRGAP_FORCE_PRIOR_STRENGTH", "0.05"
    ),
    "AIRGAP_FORCE_MIN_XY_SNR": configured_value(
        "AIRGAP_FORCE_MIN_XY_SNR", "2.5"
    ),
    "AIRGAP_FORCE_MIN_DIRECTION_CONCENTRATION": configured_value(
        "AIRGAP_FORCE_MIN_DIRECTION_CONCENTRATION", "0.92"
    ),
    "AIRGAP_FORCE_TOPIC": configured_value(
        "AIRGAP_FORCE_TOPIC",
        "/cartesian_wrench_tool_biased/wrench/force",
    ),
    "AIRGAP_SPIRAL_PITCH_MM": configured_value(
        "AIRGAP_SPIRAL_PITCH_MM", "4.0"
    ),
    "AIRGAP_ROUTE_INSET_MM": configured_value(
        "AIRGAP_ROUTE_INSET_MM", "4.0"
    ),
    "AIRGAP_TURN_DWELL_S": configured_value(
        "AIRGAP_TURN_DWELL_S", "0.25"
    ),
    "AIRGAP_POST_CONTACT_SETTLE_S": configured_value(
        "AIRGAP_POST_CONTACT_SETTLE_S", "6.0"
    ),
    "AIRGAP_STAGE_REQUEST_RETRIES": configured_value(
        "AIRGAP_STAGE_REQUEST_RETRIES", "5"
    ),
    "AIRGAP_STAGE_RETRY_DELAY_S": configured_value(
        "AIRGAP_STAGE_RETRY_DELAY_S", "0.5"
    ),
    "AIRGAP_GP_MONITOR_UPDATE_DISTANCE_MM": configured_value(
        "AIRGAP_GP_MONITOR_UPDATE_DISTANCE_MM", "0.5"
    ),
    "AIRGAP_COVERED_UNCERTAINTY_THRESHOLD": configured_value(
        "AIRGAP_COVERED_UNCERTAINTY_THRESHOLD", "0.5"
    ),
    "AIRGAP_QUERY_GRID_SPACING_MM": configured_value(
        "AIRGAP_QUERY_GRID_SPACING_MM", "0.5"
    ),
    "AIRGAP_OUTPUT_COORDINATE_TRANSFORM": configured_value(
        "AIRGAP_OUTPUT_COORDINATE_TRANSFORM", "legacy_x_neg_y"
    ),
    "AIRGAP_ENABLE_PLOTTING": "1",
    "AIRGAP_ENABLE_LIVE_PLOT": "1",
    "AIRGAP_CREATE_MODULE_APP": "0",
    "PYTHONUNBUFFERED": "1",
}


# The client preserves the original air-gap output convention. The swap maps
# the centroid into robot-plane coordinates. Hardware testing showed that the
# downstream orientation controller acts opposite to that point vector, so the
# command sent to it must invert both axes. These values are intentionally fixed.
BRIDGE_SWAP_XY = True
BRIDGE_REVERSE_X = True
BRIDGE_REVERSE_Y = True
BRIDGE_PUBLISH_REPEATS = 1


def sourced_ros_command(executable_args):
    """Build one bash command whose child inherits ROS and venv environments."""

    setup_files = (
        ROS_SETUP_FILE,
        ROBOT_WORKSPACE_SETUP_FILE,
        AIRGAP_VENV_ACTIVATE_FILE,
    )
    source_commands = [
        "source {}".format(shlex.quote(path)) for path in setup_files
    ]
    executable = " ".join(shlex.quote(str(value)) for value in executable_args)
    return " && ".join(source_commands + ["exec " + executable])


class ForcePlotWidget(QWidget):
    def __init__(self, parent=None):
        super().__init__(parent)
        self.window_s = 30.0
        self.min_sample_interval_s = 0.04
        self.samples = deque(maxlen=1200)
        self.colors = {
            "Fx": QColor(210, 65, 75),
            "Fy": QColor(25, 120, 190),
            "Fz": QColor(35, 145, 95),
        }
        self.setMinimumHeight(190)

    def clear(self):
        self.samples.clear()
        self.update()

    def append_sample(self, stamp, fx, fy, fz):
        if stamp is None or stamp <= 0.0:
            return
        if self.samples and stamp - self.samples[-1][0] < self.min_sample_interval_s:
            return
        self.samples.append((stamp, fx, fy, fz))
        cutoff = stamp - self.window_s
        while self.samples and self.samples[0][0] < cutoff:
            self.samples.popleft()
        self.update()

    def paintEvent(self, event):
        del event
        painter = QPainter(self)
        painter.setRenderHint(QPainter.Antialiasing)
        painter.fillRect(self.rect(), QColor(250, 250, 250))

        outer = self.rect().adjusted(8, 8, -8, -8)
        plot = outer.adjusted(46, 22, -10, -28)
        if plot.width() <= 10 or plot.height() <= 10:
            return

        painter.setPen(QPen(QColor(170, 170, 170), 1))
        painter.drawRect(plot)
        painter.setPen(QPen(QColor(225, 225, 225), 1))
        for i in range(1, 4):
            y = plot.top() + plot.height() * i / 4.0
            painter.drawLine(plot.left(), int(y), plot.right(), int(y))
        for i in range(1, 6):
            x = plot.left() + plot.width() * i / 6.0
            painter.drawLine(int(x), plot.top(), int(x), plot.bottom())

        painter.setPen(QPen(QColor(80, 80, 80), 1))
        zero_y = plot.center().y()
        painter.drawLine(plot.left(), zero_y, plot.right(), zero_y)
        painter.drawText(outer.left(), outer.top() + 12, "Force history")
        painter.drawText(plot.left(), outer.bottom() - 4, "-30 s")
        painter.drawText(plot.right() - 24, outer.bottom() - 4, "now")

        if not self.samples:
            painter.drawText(plot.adjusted(8, 8, -8, -8), Qt.AlignCenter,
                             "Waiting for force data")
            return

        latest_t = self.samples[-1][0]
        start_t = latest_t - self.window_s
        values = []
        for _, fx, fy, fz in self.samples:
            values.extend((fx, fy, fz))
        y_limit = max(0.25, max(abs(v) for v in values))
        y_limit = math.ceil(y_limit * 4.0) / 4.0
        if y_limit <= 0.0:
            y_limit = 0.25

        painter.setPen(QPen(QColor(80, 80, 80), 1))
        painter.drawText(4, plot.top() + 6, "+{:.2f} N".format(y_limit))
        painter.drawText(10, zero_y + 4, "0")
        painter.drawText(4, plot.bottom(), "-{:.2f} N".format(y_limit))

        def map_x(t):
            ratio = (t - start_t) / self.window_s
            return plot.left() + max(0.0, min(1.0, ratio)) * plot.width()

        def map_y(value):
            ratio = max(-1.0, min(1.0, value / y_limit))
            return zero_y - ratio * plot.height() * 0.45

        for label_index, (label, value_index) in enumerate(
                (("Fx", 1), ("Fy", 2), ("Fz", 3))):
            pen = QPen(self.colors[label], 2)
            painter.setPen(pen)
            points = QPolygonF()
            for sample in self.samples:
                if sample[0] < start_t:
                    continue
                points.append(QPointF(map_x(sample[0]), map_y(sample[value_index])))
            if points.size() >= 2:
                painter.drawPolyline(points)

            legend_x = plot.left() + label_index * 54
            legend_y = outer.top() + 12
            painter.drawLine(legend_x, legend_y, legend_x + 16, legend_y)
            painter.setPen(QPen(QColor(70, 70, 70), 1))
            painter.drawText(legend_x + 20, legend_y + 4, label)


class THzGUI(QWidget):
    bridge_status_received = pyqtSignal(str)
    gap_point_received = pyqtSignal(float, float)
    thz_controller_status_received = pyqtSignal(str)
    force_xyz_received = pyqtSignal(float, float, float)
    force_sample_received = pyqtSignal(float, float, float, float)
    workflow_rpc_finished = pyqtSignal(str, bool, object)
    start_command_received = pyqtSignal()
    fetch_command_received = pyqtSignal()
    publish_command_received = pyqtSignal()
    publish_retract_only_command_received = pyqtSignal()
    thz_gain_request_received = pyqtSignal(float)

    def __init__(self):
        super().__init__()
        self.setWindowTitle("Air Gap Correction Panel")
        self.setMinimumWidth(500)

        self.status = QLabel("Status: IDLE")
        self.status.setWordWrap(True)
        self.client_status = QLabel(
            "Client: {} | pitch {} mm | inset {} mm | force prior {}"
            .format(
                os.path.basename(AIRGAP_MODEL_ARTIFACT),
                AIRGAP_CLIENT_ENV["AIRGAP_SPIRAL_PITCH_MM"],
                AIRGAP_CLIENT_ENV["AIRGAP_ROUTE_INSET_MM"],
                AIRGAP_CLIENT_ENV["AIRGAP_FORCE_PRIOR_STRENGTH"],
            )
        )
        self.client_status.setWordWrap(True)
        self.airgap_status = QLabel("Air-gap result: not scanned")
        self.airgap_status.setWordWrap(True)
        self.force_status = QLabel("Force: waiting for /cartesian_wrench_tool_biased")
        self.force_status.setWordWrap(True)

        self.btn_start = QPushButton("Start THz Node + Client")
        self.btn_fetch = QPushButton("Fetch THz & Air-gap Point Data")
        self.btn_publish = QPushButton("Publish to Robot")
        self.btn_publish.setShortcut("Ctrl+P")
        self.btn_publish.setToolTip(
            "Stop force control, retract {:.0f} mm along -tool-Z, apply the "
            "confidence-gated bounded correction, then restart force control "
            "(Ctrl+P)".format(
                abs(AIRGAP_LIFT_DISTANCE_M) * 1000.0
            )
        )
        self.btn_publish.setFocusPolicy(Qt.StrongFocus)
        self.btn_apply_tuning = QPushButton("Apply THz Tuning")
        self.btn_refresh_tuning = QPushButton("Refresh THz Tuning")
        self.btn_apply_force_xy = QPushButton("Apply Force XY")
        self.btn_refresh_force_xy = QPushButton("Refresh Force XY")
        self.btn_reset_force_xy_limit = QPushButton("Reset XY Limit")
        self.btn_bias_force = QPushButton("Bias Force")
        self.btn_clear_force_plot = QPushButton("Clear Force Plot")
        self.force_plot = ForcePlotWidget(self)
        self.safe_publish_status = QLabel(
            "Safe publish: stop force control -> retract {:.0f} mm -> apply "
            "the rotation -> restart force control for Z contact".format(
                abs(AIRGAP_LIFT_DISTANCE_M) * 1000.0
            )
        )
        self.safe_publish_status.setWordWrap(True)

        self.enable_thz = QCheckBox("Enable THz orientation correction")
        self.swap_xy = QCheckBox("Swap X/Y axes")
        self.reverse_x = QCheckBox("Reverse X direction")
        self.reverse_y = QCheckBox("Reverse Y direction")
        self.coordinate_mapping = QLabel(
            "Fixed after hardware test: Swap X/Y, then invert both controller "
            "command axes. Publish uses smart bounded v1; Gain is retained as "
            "the explicit legacy fallback."
        )
        self.coordinate_mapping.setWordWrap(True)
        self.gain_slider = QSlider(Qt.Horizontal)
        self.gain_slider.setRange(0, 2000)
        self.gain_spin = QDoubleSpinBox()
        self.gain_spin.setRange(0.0, 200.0)
        self.gain_spin.setDecimals(1)
        self.gain_spin.setSingleStep(1.0)
        self.gain_spin.setSuffix(" rad/m")

        self.speed_slider = QSlider(Qt.Horizontal)
        self.speed_slider.setRange(0, 120)
        self.speed_spin = QDoubleSpinBox()
        self.speed_spin.setRange(0.0, 12.0)
        self.speed_spin.setDecimals(1)
        self.speed_spin.setSingleStep(0.1)
        self.speed_spin.setSuffix(" deg/s")

        self.active_slider = QSlider(Qt.Horizontal)
        self.active_slider.setRange(5, 200)
        self.active_spin = QDoubleSpinBox()
        self.active_spin.setRange(0.5, 20.0)
        self.active_spin.setDecimals(1)
        self.active_spin.setSingleStep(0.5)
        self.active_spin.setSuffix(" s")

        self.force_xy_swap_axes = QCheckBox("Swap Fx/Fy")
        self.force_xy_reverse_roll = QCheckBox("Reverse roll")
        self.force_xy_reverse_pitch = QCheckBox("Reverse pitch")
        self.force_xy_gain_spin = QDoubleSpinBox()
        self.force_xy_gain_spin.setRange(0.0, 0.001)
        self.force_xy_gain_spin.setDecimals(6)
        self.force_xy_gain_spin.setSingleStep(0.00005)
        self.force_xy_gain_spin.setSuffix(" rad/N/tick")
        self.force_xy_step_spin = QDoubleSpinBox()
        self.force_xy_step_spin.setRange(0.0, 0.005)
        self.force_xy_step_spin.setDecimals(6)
        self.force_xy_step_spin.setSingleStep(0.00005)
        self.force_xy_step_spin.setSuffix(" rad/tick")
        self.force_xy_deadband_spin = QDoubleSpinBox()
        self.force_xy_deadband_spin.setRange(0.0, 2.0)
        self.force_xy_deadband_spin.setDecimals(3)
        self.force_xy_deadband_spin.setSingleStep(0.01)
        self.force_xy_deadband_spin.setSuffix(" N")
        self.force_xy_limit_spin = QDoubleSpinBox()
        self.force_xy_limit_spin.setRange(0.0, 0.5)
        self.force_xy_limit_spin.setDecimals(3)
        self.force_xy_limit_spin.setSingleStep(0.02)
        self.force_xy_limit_spin.setSuffix(" rad")

        self.gain_slider.valueChanged.connect(self._gain_slider_changed)
        self.gain_spin.valueChanged.connect(self._gain_spin_changed)
        self.speed_slider.valueChanged.connect(self._speed_slider_changed)
        self.speed_spin.valueChanged.connect(self._speed_spin_changed)
        self.active_slider.valueChanged.connect(self._active_slider_changed)
        self.active_spin.valueChanged.connect(self._active_spin_changed)

        self.btn_start.clicked.connect(self.start_system)
        self.btn_fetch.clicked.connect(self.fetch_thz)
        self.btn_publish.clicked.connect(self.publish_thz)
        self.btn_apply_tuning.clicked.connect(self.apply_thz_tuning)
        self.btn_refresh_tuning.clicked.connect(self.refresh_thz_tuning)
        self.btn_apply_force_xy.clicked.connect(self.apply_force_xy_tuning)
        self.btn_refresh_force_xy.clicked.connect(self.refresh_force_xy_tuning)
        self.btn_reset_force_xy_limit.clicked.connect(self.reset_force_xy_limit)
        self.btn_bias_force.clicked.connect(self.bias_force)
        self.btn_clear_force_plot.clicked.connect(self.clear_force_plot)

        layout = QVBoxLayout()
        layout.addWidget(self.btn_start)
        layout.addWidget(self.client_status)
        layout.addWidget(self._build_tuning_box())
        layout.addWidget(self._build_force_xy_box())
        layout.addWidget(self.btn_fetch)
        layout.addWidget(self.btn_publish)
        layout.addWidget(self.safe_publish_status)
        layout.addWidget(self.airgap_status)
        layout.addWidget(self.btn_bias_force)
        layout.addWidget(self.force_status)
        layout.addWidget(self._build_force_plot_box())
        layout.addWidget(self.status)
        self.setLayout(layout)

        self.flask_proc = None
        self.bridge_proc = None
        self.latest_gap_point = None
        self.latest_contact_force = None
        self.latest_wrench_stamp = None
        self.latest_tool_pose = None
        self.latest_tool_pose_received = None
        self.tool_pose_history = deque(maxlen=500)
        self.bridge_data_ready = False
        self.correction_target = None
        self.correction_target_received = None
        self.publish_workflow_state = "IDLE"
        self.publish_workflow_deadline = None
        self.publish_workflow_continue_at = None
        self.publish_workflow_reached_since = None
        self.publish_workflow_target = None
        self.publish_workflow_lift_target = None
        self.publish_workflow_motion_started_at = None
        self.publish_workflow_force_config = None
        self.publish_workflow_controller_stopped = False
        self.publish_workflow_retract_only = False

        rospy.init_node(
            "air_gap_control_panel",
            anonymous=True,
            disable_signals=True,
        )
        self.fetch_pub = rospy.Publisher("/thz_fetch", Bool, queue_size=1)
        self.publish_pub = rospy.Publisher("/thz_publish", Bool, queue_size=1)
        self.direct_apply_pub = rospy.Publisher(
            "/thz_apply_pose",
            Bool,
            queue_size=1,
        )
        self.publish_workflow_status_pub = rospy.Publisher(
            "/air_gap_control_panel/publish_status",
            String,
            queue_size=1,
            latch=True,
        )
        self.thz_gain_status_pub = rospy.Publisher(
            "/air_gap_control_panel/thz_gain_status",
            Float64,
            queue_size=1,
            latch=True,
        )
        self.robot_goal_pub = rospy.Publisher(
            "/cartesian_trajectory_generator/new_goal",
            PoseStamped,
            queue_size=1,
        )
        self.bridge_status_sub = rospy.Subscriber(
            "/thz_bridge/status",
            String,
            self._bridge_status_cb,
        )
        self.thz_status_sub = rospy.Subscriber(
            "/force_controller/thz_status",
            String,
            self._thz_controller_status_cb,
        )
        self.gap_point_sub = rospy.Subscriber(
            "/thz_gap_point",
            PointStamped,
            self._gap_point_cb,
        )
        self.bridge_data_ready_sub = rospy.Subscriber(
            "/thz_bridge/data_ready",
            Bool,
            self._bridge_data_ready_cb,
        )
        self.tool_pose_sub = rospy.Subscriber(
            "/tool_link_ee_pose",
            TransformStamped,
            self._tool_pose_cb,
        )
        self.correction_target_sub = rospy.Subscriber(
            "/thz_bridge/correction_target",
            PoseStamped,
            self._correction_target_cb,
        )
        self.publish_command_sub = rospy.Subscriber(
            "/air_gap_control_panel/publish_request",
            Bool,
            self._publish_command_cb,
        )
        self.publish_retract_only_command_sub = rospy.Subscriber(
            "/air_gap_control_panel/publish_retract_only_request",
            Bool,
            self._publish_retract_only_command_cb,
        )
        self.start_command_sub = rospy.Subscriber(
            "/air_gap_control_panel/start_request",
            Bool,
            self._start_command_cb,
        )
        self.fetch_command_sub = rospy.Subscriber(
            "/air_gap_control_panel/fetch_request",
            Bool,
            self._fetch_command_cb,
        )
        self.thz_gain_request_sub = rospy.Subscriber(
            "/air_gap_control_panel/thz_gain_request",
            Float64,
            self._thz_gain_request_cb,
        )
        self.wrench_sub = rospy.Subscriber(
            "/cartesian_wrench_tool_biased",
            WrenchStamped,
            self._wrench_cb,
        )

        self.bridge_status_received.connect(self._show_bridge_status)
        self.gap_point_received.connect(self._show_gap_point)
        self.thz_controller_status_received.connect(
            self._show_thz_controller_status
        )
        self.force_xyz_received.connect(self._show_force_xyz)
        self.force_sample_received.connect(self.force_plot.append_sample)
        self.workflow_rpc_finished.connect(self._workflow_rpc_finished)
        self.start_command_received.connect(self.start_system)
        self.fetch_command_received.connect(self.fetch_thz)
        self.publish_command_received.connect(self.publish_thz)
        self.publish_retract_only_command_received.connect(
            self.publish_thz_retract_only
        )
        self.thz_gain_request_received.connect(
            self._apply_requested_thz_gain
        )

        self._default_thz_gain_applied = False
        self._sync_tuning_widgets(
            DEFAULT_THZ_GAIN_RAD_PER_M,
            3.0,
            5.0,
            False,
            True,
            False,
            False,
        )

        self.health_timer = QTimer(self)
        self.health_timer.timeout.connect(self._refresh_process_state)
        self.health_timer.start(1000)

        self.publish_workflow_timer = QTimer(self)
        self.publish_workflow_timer.setInterval(100)
        self.publish_workflow_timer.timeout.connect(
            self._advance_publish_workflow
        )

        QTimer.singleShot(1500, self._apply_default_thz_gain)
        QTimer.singleShot(1800, self.refresh_force_xy_tuning)

    def _build_tuning_box(self):
        tuning_box = QGroupBox("THz Orientation Tuning")
        grid = QGridLayout()
        grid.addWidget(self.enable_thz, 0, 0, 1, 3)
        grid.addWidget(self.coordinate_mapping, 1, 0, 1, 3)
        grid.addWidget(QLabel("Gain"), 2, 0)
        grid.addWidget(self.gain_slider, 2, 1)
        grid.addWidget(self.gain_spin, 2, 2)
        grid.addWidget(QLabel("Angular speed"), 3, 0)
        grid.addWidget(self.speed_slider, 3, 1)
        grid.addWidget(self.speed_spin, 3, 2)
        grid.addWidget(QLabel("Active time"), 4, 0)
        grid.addWidget(self.active_slider, 4, 1)
        grid.addWidget(self.active_spin, 4, 2)
        grid.addWidget(self.btn_apply_tuning, 5, 1)
        grid.addWidget(self.btn_refresh_tuning, 5, 2)
        tuning_box.setLayout(grid)
        return tuning_box

    def _build_force_xy_box(self):
        force_xy_box = QGroupBox("Force XY Orientation Tuning")
        grid = QGridLayout()
        grid.addWidget(self.force_xy_swap_axes, 0, 0)
        grid.addWidget(self.force_xy_reverse_roll, 0, 1)
        grid.addWidget(self.force_xy_reverse_pitch, 0, 2)
        grid.addWidget(QLabel("Gain"), 1, 0)
        grid.addWidget(self.force_xy_gain_spin, 1, 1, 1, 2)
        grid.addWidget(QLabel("Step limit"), 2, 0)
        grid.addWidget(self.force_xy_step_spin, 2, 1, 1, 2)
        grid.addWidget(QLabel("Deadband"), 3, 0)
        grid.addWidget(self.force_xy_deadband_spin, 3, 1, 1, 2)
        grid.addWidget(QLabel("Total limit"), 4, 0)
        grid.addWidget(self.force_xy_limit_spin, 4, 1, 1, 2)
        grid.addWidget(self.btn_apply_force_xy, 5, 1)
        grid.addWidget(self.btn_refresh_force_xy, 5, 2)
        grid.addWidget(self.btn_reset_force_xy_limit, 6, 1, 1, 2)
        force_xy_box.setLayout(grid)
        return force_xy_box

    def _build_force_plot_box(self):
        plot_box = QGroupBox("Force Plot")
        layout = QVBoxLayout()
        layout.addWidget(self.force_plot)
        layout.addWidget(self.btn_clear_force_plot)
        plot_box.setLayout(layout)
        return plot_box

    def _sync_tuning_widgets(
            self,
            gain,
            speed_deg_s,
            active_time_s,
            enabled,
            swap_xy,
            reverse_x,
            reverse_y):
        self.gain_spin.blockSignals(True)
        self.gain_slider.blockSignals(True)
        self.speed_spin.blockSignals(True)
        self.speed_slider.blockSignals(True)
        self.active_spin.blockSignals(True)
        self.active_slider.blockSignals(True)
        self.enable_thz.blockSignals(True)
        self.swap_xy.blockSignals(True)
        self.reverse_x.blockSignals(True)
        self.reverse_y.blockSignals(True)

        self.gain_spin.setValue(gain)
        self.gain_slider.setValue(int(round(gain * 10.0)))
        self.speed_spin.setValue(speed_deg_s)
        self.speed_slider.setValue(int(round(speed_deg_s * 10.0)))
        self.active_spin.setValue(active_time_s)
        self.active_slider.setValue(int(round(active_time_s * 10.0)))
        self.enable_thz.setChecked(enabled)
        self.swap_xy.setChecked(BRIDGE_SWAP_XY)
        self.reverse_x.setChecked(BRIDGE_REVERSE_X)
        self.reverse_y.setChecked(BRIDGE_REVERSE_Y)

        self.reverse_y.blockSignals(False)
        self.reverse_x.blockSignals(False)
        self.swap_xy.blockSignals(False)
        self.enable_thz.blockSignals(False)
        self.active_slider.blockSignals(False)
        self.active_spin.blockSignals(False)
        self.speed_slider.blockSignals(False)
        self.speed_spin.blockSignals(False)
        self.gain_slider.blockSignals(False)
        self.gain_spin.blockSignals(False)

    def _sync_force_xy_widgets(
            self,
            gain,
            step_limit,
            deadband,
            total_limit,
            swap_axes,
            reverse_roll,
            reverse_pitch):
        self.force_xy_gain_spin.blockSignals(True)
        self.force_xy_step_spin.blockSignals(True)
        self.force_xy_deadband_spin.blockSignals(True)
        self.force_xy_limit_spin.blockSignals(True)
        self.force_xy_swap_axes.blockSignals(True)
        self.force_xy_reverse_roll.blockSignals(True)
        self.force_xy_reverse_pitch.blockSignals(True)

        self.force_xy_gain_spin.setValue(gain)
        self.force_xy_step_spin.setValue(step_limit)
        self.force_xy_deadband_spin.setValue(deadband)
        self.force_xy_limit_spin.setValue(total_limit)
        self.force_xy_swap_axes.setChecked(swap_axes)
        self.force_xy_reverse_roll.setChecked(reverse_roll)
        self.force_xy_reverse_pitch.setChecked(reverse_pitch)

        self.force_xy_reverse_pitch.blockSignals(False)
        self.force_xy_reverse_roll.blockSignals(False)
        self.force_xy_swap_axes.blockSignals(False)
        self.force_xy_limit_spin.blockSignals(False)
        self.force_xy_deadband_spin.blockSignals(False)
        self.force_xy_step_spin.blockSignals(False)
        self.force_xy_gain_spin.blockSignals(False)

    def _gain_slider_changed(self, value):
        self.gain_spin.blockSignals(True)
        self.gain_spin.setValue(float(value) / 10.0)
        self.gain_spin.blockSignals(False)

    def _gain_spin_changed(self, value):
        self.gain_slider.blockSignals(True)
        self.gain_slider.setValue(int(round(value * 10.0)))
        self.gain_slider.blockSignals(False)

    def _speed_slider_changed(self, value):
        self.speed_spin.blockSignals(True)
        self.speed_spin.setValue(float(value) / 10.0)
        self.speed_spin.blockSignals(False)

    def _speed_spin_changed(self, value):
        self.speed_slider.blockSignals(True)
        self.speed_slider.setValue(int(round(value * 10.0)))
        self.speed_slider.blockSignals(False)

    def _active_slider_changed(self, value):
        self.active_spin.blockSignals(True)
        self.active_spin.setValue(float(value) / 10.0)
        self.active_spin.blockSignals(False)

    def _active_spin_changed(self, value):
        self.active_slider.blockSignals(True)
        self.active_slider.setValue(int(round(value * 10.0)))
        self.active_slider.blockSignals(False)

    def _set_status(self, text):
        self.status.setText("Status: " + text)

    def _bridge_status_cb(self, msg):
        self.bridge_status_received.emit(msg.data)

    def _thz_controller_status_cb(self, msg):
        self.thz_controller_status_received.emit(msg.data)

    def _gap_point_cb(self, msg):
        self.latest_gap_point = (float(msg.point.x), float(msg.point.y))
        self.gap_point_received.emit(msg.point.x, msg.point.y)

    def _bridge_data_ready_cb(self, msg):
        self.bridge_data_ready = bool(msg.data)

    def _publish_command_cb(self, msg):
        if msg.data:
            # rospy callbacks run outside Qt's GUI thread. A Qt signal queues
            # the exact same method used by the visible Publish button.
            self.publish_command_received.emit()

    def _publish_retract_only_command_cb(self, msg):
        if msg.data:
            # Validation uses the exact same safe Publish workflow, but keeps
            # the corrected probe at the already-lifted air-reference pose.
            self.publish_retract_only_command_received.emit()

    def _start_command_cb(self, msg):
        if msg.data:
            # Run exactly the same Qt-thread method as the visible Start button.
            self.start_command_received.emit()

    def _fetch_command_cb(self, msg):
        if msg.data:
            # Run exactly the same Qt-thread method as the visible Fetch button.
            self.fetch_command_received.emit()

    def _thz_gain_request_cb(self, msg):
        # Keep all widget access in Qt's GUI thread, just like the existing
        # automated Start/Fetch/Publish requests.
        self.thz_gain_request_received.emit(float(msg.data))

    def _apply_requested_thz_gain(self, gain):
        gain = max(self.gain_spin.minimum(), min(self.gain_spin.maximum(), gain))
        self.gain_spin.setValue(gain)
        self.thz_gain_status_pub.publish(Float64(data=float(gain)))
        self._set_status(
            "Validation THz correction gain set to {:.1f} rad/m".format(gain)
        )

    def _tool_pose_cb(self, msg):
        translation = msg.transform.translation
        rotation = msg.transform.rotation
        self.latest_tool_pose = (
            (
                float(translation.x),
                float(translation.y),
                float(translation.z),
            ),
            self._normalized_quaternion((
                float(rotation.x),
                float(rotation.y),
                float(rotation.z),
                float(rotation.w),
            )),
            str(msg.header.frame_id or AIRGAP_MOTION_FRAME_ID),
        )
        self.latest_tool_pose_received = time.monotonic()
        self.tool_pose_history.append(
            (self.latest_tool_pose_received, self.latest_tool_pose)
        )

    def _correction_target_cb(self, msg):
        position = msg.pose.position
        orientation = msg.pose.orientation
        self.correction_target = (
            (float(position.x), float(position.y), float(position.z)),
            self._normalized_quaternion((
                float(orientation.x),
                float(orientation.y),
                float(orientation.z),
                float(orientation.w),
            )),
            str(msg.header.frame_id or AIRGAP_MOTION_FRAME_ID),
        )
        self.correction_target_received = time.monotonic()

    def _wrench_cb(self, msg):
        fx = float(msg.wrench.force.x)
        fy = float(msg.wrench.force.y)
        fz = float(msg.wrench.force.z)
        self.latest_contact_force = abs(fz)
        self.latest_wrench_stamp = msg.header.stamp
        if self.latest_wrench_stamp.to_sec() <= 0.0:
            self.latest_wrench_stamp = rospy.Time.now()
        stamp = self.latest_wrench_stamp.to_sec()
        self.force_xyz_received.emit(fx, fy, fz)
        self.force_sample_received.emit(stamp, fx, fy, fz)

    def _show_bridge_status(self, text):
        normalized = text.lower()
        focus_publish = False
        if "good_contact" in normalized or "good contact" in normalized:
            self.latest_gap_point = None
            self.airgap_status.setText(
                "Air-gap result: good_contact; no robot correction point"
            )
        elif "data ready" in normalized:
            self.airgap_status.setText(
                "Air-gap result: bridge has a new result; ready to publish"
            )
            focus_publish = True
        elif "fetch failed" in normalized:
            self.airgap_status.setText("Air-gap result: fetch failed")
        self._set_status(text)
        if focus_publish:
            QTimer.singleShot(0, self._focus_publish_control)

    def _focus_publish_control(self):
        """Return focus to the control panel after the scan finishes."""

        if self.isMinimized():
            self.showNormal()
        self.show()
        self.raise_()
        self.activateWindow()
        self.btn_publish.setFocus(Qt.OtherFocusReason)
        QApplication.alert(self, 0)

    def _show_thz_controller_status(self, text):
        self._set_status("Force controller: " + text)

    def _show_gap_point(self, x, y):
        self.airgap_status.setText(
            "Air-gap result: correction point x={:.6f} m, y={:.6f} m"
            .format(x, y)
        )
        if self.publish_workflow_state != "IDLE":
            return
        controller_nodes = self._topic_subscribers("/thz_gap_point")
        controller_node = self._find_force_controller(controller_nodes)
        if controller_node is None:
            self._set_status(
                "Point was published, but force_controller is not subscribed"
            )
            return

        warnings = []
        if not bool(rospy.get_param(
                controller_node + "/enable_thz_orientation",
                False)):
            warnings.append("THz correction is off")

        point_norm = math.hypot(x, y)
        deadband = float(rospy.get_param(
            controller_node + "/thz_deadband_m",
            0.0002,
        ))
        if point_norm <= deadband:
            warnings.append(
                "point norm {:.4f} m is inside deadband {:.4f} m".format(
                    point_norm,
                    deadband,
                )
            )

        contact_threshold = float(rospy.get_param(
            controller_node + "/thz_contact_enable_N",
            0.3,
        ))
        contact_force = self._fresh_contact_force()
        if contact_force is None:
            warnings.append("no fresh force reading")
        elif contact_force < contact_threshold:
            warnings.append(
                "force {:.2f} N is below contact threshold {:.2f} N".format(
                    contact_force,
                    contact_threshold,
                )
            )

        if warnings:
            self._set_status(
                "Published x={:.6f}, y={:.6f}; controller received it, "
                "but may not move: {}".format(
                    x,
                    y,
                    "; ".join(warnings),
                )
            )
        else:
            self._set_status(
                "Published x={:.6f}, y={:.6f}; waiting for force_controller "
                "execution status".format(
                    x,
                    y,
                )
            )

    def _show_force_xyz(self, fx, fy, fz):
        fxy = math.hypot(fx, fy)
        self.force_status.setText(
            "Force: Fx={:+.3f} N | Fy={:+.3f} N | Fz={:+.3f} N | "
            "|Fxy|={:.3f} N".format(
                fx,
                fy,
                fz,
                fxy,
            )
        )

    def clear_force_plot(self):
        self.force_plot.clear()
        self._set_status("Force plot cleared")

    def _refresh_process_state(self):
        if (
            not self._default_thz_gain_applied
            and self._force_controller_running()
        ):
            self._apply_default_thz_gain()
        if self.bridge_proc is not None and self.bridge_proc.poll() is not None:
            code = self.bridge_proc.returncode
            self.bridge_proc = None
            self._set_status("THz bridge exited (code {})".format(code))

        if self.flask_proc is not None and self.flask_proc.poll() is not None:
            code = self.flask_proc.returncode
            self.flask_proc = None
            self._set_status("Air-gap client exited (code {})".format(code))

    @staticmethod
    def _port_is_open(host, port):
        try:
            with socket.create_connection((host, port), timeout=0.25):
                return True
        except OSError:
            return False

    @staticmethod
    def _read_json(url, timeout=0.75):
        try:
            with urlopen(url, timeout=timeout) as response:
                body = response.read().decode("utf-8")
        except (HTTPError, URLError, OSError) as exc:
            raise RuntimeError(str(exc))
        try:
            return json.loads(body)
        except ValueError as exc:
            raise RuntimeError("invalid JSON from {}: {}".format(url, exc))

    @staticmethod
    def _node_is_running(node_name):
        try:
            return node_name in rosnode.get_node_names()
        except Exception:
            return False

    @staticmethod
    def _topic_subscribers(topic):
        try:
            code, _, state = rospy.get_master().getSystemState()
            if code != 1:
                return []
            for name, nodes in state[1]:
                if name == topic:
                    return nodes
        except Exception:
            pass
        return []

    @staticmethod
    def _find_force_controller(nodes):
        for node in nodes:
            if node == "/force_controller" or node.endswith("/force_controller"):
                return node
        return None

    @staticmethod
    def _force_controller_running():
        try:
            for node in rosnode.get_node_names():
                if node == "/force_controller" or node.endswith("/force_controller"):
                    return True
        except Exception:
            pass
        return False

    @staticmethod
    def _normalized_quaternion(quaternion):
        norm = math.sqrt(sum(value * value for value in quaternion))
        if norm <= 1e-12:
            raise ValueError("zero-length quaternion")
        return tuple(value / norm for value in quaternion)

    @staticmethod
    def _rotate_vector(quaternion, vector):
        """Rotate a vector with a ROS-order (x, y, z, w) quaternion."""

        qx, qy, qz, qw = quaternion
        vx, vy, vz = vector
        tx = 2.0 * (qy * vz - qz * vy)
        ty = 2.0 * (qz * vx - qx * vz)
        tz = 2.0 * (qx * vy - qy * vx)
        return (
            vx + qw * tx + qy * tz - qz * ty,
            vy + qw * ty + qz * tx - qx * tz,
            vz + qw * tz + qx * ty - qy * tx,
        )

    @staticmethod
    def _quaternion_distance(q_left, q_right):
        dot = abs(sum(a * b for a, b in zip(q_left, q_right)))
        dot = max(-1.0, min(1.0, dot))
        return 2.0 * math.acos(dot)

    def _fresh_tool_pose(self, max_age_s=1.0):
        if self.latest_tool_pose is None or self.latest_tool_pose_received is None:
            return None
        if time.monotonic() - self.latest_tool_pose_received > max_age_s:
            return None
        return self.latest_tool_pose

    def _publish_robot_goal(self, target):
        position, orientation, frame_id = target
        msg = PoseStamped()
        msg.header.stamp = rospy.Time.now()
        msg.header.frame_id = frame_id
        msg.pose.position.x = position[0]
        msg.pose.position.y = position[1]
        msg.pose.position.z = position[2]
        msg.pose.orientation.x = orientation[0]
        msg.pose.orientation.y = orientation[1]
        msg.pose.orientation.z = orientation[2]
        msg.pose.orientation.w = orientation[3]
        self.robot_goal_pub.publish(msg)

    def _snapshot_force_controller(self, controller_node):
        client = dynamic_reconfigure.client.Client(
            controller_node,
            timeout=2.0,
        )
        configuration = client.get_configuration(timeout=2.0)
        snapshot = {
            name: configuration[name]
            for name in FORCE_CONTROLLER_CONFIG_KEYS
            if name in configuration
        }
        required = (
            "desired_force",
            "auto_ramp_force",
            "ramp_start_force",
            "ramp_max_force",
            "force_ramp_rate",
            "max_dZ",
            "orientation_mode",
            "enable_thz_orientation",
        )
        missing = [name for name in required if name not in snapshot]
        if missing:
            raise RuntimeError(
                "force controller does not expose: {}".format(
                    ", ".join(missing)
                )
            )

        self.publish_workflow_control_rate_hz = max(
            1.0,
            float(rospy.get_param(
                controller_node + "/control_rate_hz",
                100.0,
            )),
        )
        return snapshot

    def _run_force_controller_request(
            self,
            operation,
            enabled,
            restore_config=None):
        def worker():
            try:
                rospy.wait_for_service(
                    AIRGAP_FORCE_CONTROLLER_SERVICE,
                    timeout=3.0,
                )
                set_force_controller = rospy.ServiceProxy(
                    AIRGAP_FORCE_CONTROLLER_SERVICE,
                    SetBool,
                )
                response = set_force_controller(bool(enabled))
                if not response.success:
                    raise RuntimeError(response.message)
                if operation == "restart":
                    deadline = time.monotonic() + 8.0
                    while time.monotonic() < deadline:
                        if self._force_controller_running():
                            break
                        time.sleep(0.1)
                    else:
                        raise RuntimeError(
                            "force_controller node did not appear after restart"
                        )

                    if restore_config:
                        client = dynamic_reconfigure.client.Client(
                            "/force_controller",
                            timeout=3.0,
                        )
                        client.update_configuration(dict(restore_config))
                self.workflow_rpc_finished.emit(
                    operation,
                    True,
                    response.message,
                )
            except Exception as exc:
                self.workflow_rpc_finished.emit(operation, False, str(exc))

        thread = threading.Thread(target=worker)
        thread.daemon = True
        thread.start()

    def _set_publish_workflow_status(self, text):
        self.safe_publish_status.setText("Safe publish: " + text)
        self._set_status(text)
        if hasattr(self, "publish_workflow_status_pub"):
            self.publish_workflow_status_pub.publish(String(data=json.dumps({
                "state": self.publish_workflow_state,
                "text": text,
                "stamp": rospy.Time.now().to_sec(),
            }, sort_keys=True)))

    def _fail_publish_workflow(self, reason):
        self.publish_workflow_timer.stop()
        controller_text = (
            " Force controller remains OFF; check the robot pose and retry "
            "or restart it from picobot_GUI."
            if self.publish_workflow_controller_stopped
            and not self._force_controller_running()
            else ""
        )
        self.publish_workflow_state = "IDLE"
        self.publish_workflow_continue_at = None
        self.publish_workflow_retract_only = False
        self.btn_publish.setEnabled(True)
        self._set_publish_workflow_status(
            "FAILED: {}{}".format(reason, controller_text)
        )

    def _complete_publish_workflow(self):
        self.publish_workflow_timer.stop()
        self.publish_workflow_state = "IDLE"
        self.publish_workflow_continue_at = None
        self.publish_workflow_controller_stopped = False
        self.publish_workflow_retract_only = False
        self.btn_publish.setEnabled(True)
        self._set_publish_workflow_status(
            "complete; correction-motion wait finished and force control "
            "restarted for tool-Z contact"
        )

    def _complete_retract_only_publish_workflow(self):
        self.publish_workflow_timer.stop()
        self.publish_workflow_state = "IDLE"
        self.publish_workflow_continue_at = None
        self.btn_publish.setEnabled(True)
        self._set_publish_workflow_status(
            "complete; correction applied at the existing 20 mm lifted pose; "
            "force control remains OFF for the validation air reference"
        )
        self.publish_workflow_retract_only = False

    def _workflow_rpc_finished(self, operation, succeeded, result):
        if operation == "stop":
            if self.publish_workflow_state != "STOPPING_FORCE":
                return
            if not succeeded:
                self._fail_publish_workflow(str(result))
                return
            self.publish_workflow_controller_stopped = True
            self.publish_workflow_state = "WAITING_FORCE_STOP"
            self.publish_workflow_deadline = time.monotonic() + 8.0
            self._set_publish_workflow_status(
                "force controller stop requested through picobot_GUI; waiting "
                "for the node to exit"
            )
            self.publish_workflow_timer.start()
            return

        if operation == "restart":
            if self.publish_workflow_state != "RESTARTING_FORCE":
                return
            if not succeeded:
                if self._force_controller_running():
                    self.publish_workflow_controller_stopped = False
                    self._fail_publish_workflow(
                        "force controller is running, but restoring its exact "
                        "settings failed: {}".format(result)
                    )
                else:
                    self._fail_publish_workflow(str(result))
                return
            self._complete_publish_workflow()

    def _motion_target_is_settled(self, target):
        current = self._fresh_tool_pose(max_age_s=1.0)
        if current is None:
            self.publish_workflow_reached_since = None
            return False
        if current[2] != target[2]:
            self.publish_workflow_reached_since = None
            return False
        position_error = math.sqrt(sum(
            (current[0][index] - target[0][index]) ** 2
            for index in range(3)
        ))
        orientation_error = self._quaternion_distance(current[1], target[1])
        reached = (
            position_error <= AIRGAP_POSITION_TOLERANCE_M
            and orientation_error <= math.radians(
                AIRGAP_ORIENTATION_TOLERANCE_DEG
            )
        )
        if not reached:
            self.publish_workflow_reached_since = None
            return False
        if self.publish_workflow_reached_since is None:
            self.publish_workflow_reached_since = time.monotonic()
            return False
        return (
            time.monotonic() - self.publish_workflow_reached_since
            >= AIRGAP_MOTION_SETTLE_S
        )

    def _motion_is_stationary(self, command_started_at):
        """Detect a completed move without requiring exact target tracking.

        The Cartesian trajectory generator may settle a few millimetres away
        from its target on the soft test setup.  What matters before issuing
        the next command is that fresh tool poses have stopped changing.
        """

        current = self._fresh_tool_pose(max_age_s=1.0)
        if current is None or command_started_at is None:
            return False
        now = time.monotonic()
        window_start = now - max(0.1, AIRGAP_MOTION_SETTLE_S)
        history = list(self.tool_pose_history)
        samples = [
            (stamp, pose) for stamp, pose in history
            if stamp >= max(command_started_at, window_start)
        ]
        if len(samples) < 2:
            return False
        first_stamp = samples[0][0]
        if now - first_stamp < max(0.1, AIRGAP_MOTION_SETTLE_S):
            return False
        latest = samples[-1][1]
        poses = [pose for _, pose in samples]
        if any(sample[2] != latest[2] for sample in poses):
            return False
        maximum_position_change = max(
            math.sqrt(sum(
                (sample[0][axis] - latest[0][axis]) ** 2
                for axis in range(3)
            ))
            for sample in poses
        )
        maximum_orientation_change = max(
            self._quaternion_distance(sample[1], latest[1])
            for sample in poses
        )
        return bool(
            maximum_position_change <= AIRGAP_STATIONARY_POSITION_M
            and maximum_orientation_change <= math.radians(
                AIRGAP_STATIONARY_ORIENTATION_DEG
            )
        )

    def _send_lift_goal(self):
        current = self._fresh_tool_pose(max_age_s=1.0)
        if current is None:
            self._fail_publish_workflow(
                "no fresh /tool_link_ee_pose is available for the retract move"
            )
            return
        position, orientation, frame_id = current
        # Force control advances along +tool-Z to make contact. Retract in the
        # opposite direction so this remains correct for a tilted probe.
        offset = self._rotate_vector(
            orientation,
            (0.0, 0.0, -abs(AIRGAP_LIFT_DISTANCE_M)),
        )
        target = (
            tuple(position[index] + offset[index] for index in range(3)),
            orientation,
            frame_id,
        )
        self.publish_workflow_target = target
        self.publish_workflow_lift_target = target
        self.publish_workflow_reached_since = None
        self.publish_workflow_state = "WAITING_LIFT"
        self.publish_workflow_motion_started_at = time.monotonic()
        self.publish_workflow_continue_at = (
            time.monotonic() + max(0.0, AIRGAP_LIFT_WAIT_S)
        )
        self.publish_workflow_deadline = (
            self.publish_workflow_continue_at + AIRGAP_MOTION_TIMEOUT_S
        )
        self._publish_robot_goal(target)
        self._set_publish_workflow_status(
            "force controller OFF; retracting {:.0f} mm along -tool-Z, then "
            "waiting the fixed {:.1f} s before pure-orientation correction"
            .format(
                abs(AIRGAP_LIFT_DISTANCE_M) * 1000.0,
                AIRGAP_LIFT_WAIT_S,
            )
        )

    def _request_direct_correction(self):
        config = self.publish_workflow_force_config or {}
        gain = float(config.get("thz_k_ang", self.gain_spin.value()))
        deadband = float(config.get("thz_deadband_m", 0.0002))
        angular_step = float(config.get("thz_ang_max", 0.0005))
        active_time = float(config.get("thz_timeout", self.active_spin.value()))
        angle_limit = max(
            angular_step,
            angular_step
            * self.publish_workflow_control_rate_hz
            * active_time,
        )
        rospy.set_param("/thz_flask_bridge/direct_pose_gain", gain)
        rospy.set_param(
            "/thz_flask_bridge/direct_pose_deadband_m",
            deadband,
        )
        rospy.set_param(
            "/thz_flask_bridge/direct_pose_angle_limit_rad",
            angle_limit,
        )
        current = self._fresh_tool_pose(max_age_s=1.0)
        pose_frame_id = (
            current[2] if current is not None else AIRGAP_MOTION_FRAME_ID
        )
        rospy.set_param(
            "/thz_flask_bridge/direct_pose_frame_id",
            pose_frame_id,
        )
        if self.publish_workflow_lift_target is not None:
            rospy.set_param(
                "/thz_flask_bridge/direct_pose_base_orientation_xyzw",
                list(self.publish_workflow_lift_target[1]),
            )
            rospy.set_param(
                "/thz_flask_bridge/direct_pose_base_orientation_stamp",
                rospy.Time.now().to_sec(),
            )
        self._apply_bridge_direction_param()
        self.correction_target = None
        self.correction_target_received = None
        self.publish_workflow_state = "WAITING_CORRECTION_TARGET"
        self.publish_workflow_deadline = time.monotonic() + 5.0
        self.direct_apply_pub.publish(Bool(data=True))
        self._set_publish_workflow_status(
            "retract complete; asking the THz bridge for a confidence-gated "
            "bounded rotation"
        )

    def _restart_force_controller(self):
        self.publish_workflow_timer.stop()
        self.publish_workflow_state = "RESTARTING_FORCE"
        restart_config = dict(self.publish_workflow_force_config)
        restart_config["orientation_mode"] = 0
        restart_config["enable_thz_orientation"] = False
        self._set_publish_workflow_status(
            "correction-motion wait finished; asking picobot_GUI to launch "
            "ordinary Z-only force control for tool-Z contact"
        )
        self._run_force_controller_request(
            "restart",
            True,
            restore_config=restart_config,
        )

    def _advance_publish_workflow(self):
        state = self.publish_workflow_state
        if state == "IDLE":
            self.publish_workflow_timer.stop()
            return
        if (
            self.publish_workflow_deadline is not None
            and time.monotonic() > self.publish_workflow_deadline
        ):
            self._fail_publish_workflow(
                "timeout in {}".format(state.lower().replace("_", " "))
            )
            return

        if state == "WAITING_FORCE_STOP":
            if not self._force_controller_running():
                self._send_lift_goal()
            return

        if state == "WAITING_LIFT":
            # The operator explicitly chose a fixed post-command wait.  The
            # trajectory generator can continue publishing small pose changes
            # on compliant contact even after the visible lift is complete;
            # treating that as an unfinished move caused every validation
            # correction to time out before the rotation request.
            if time.monotonic() >= self.publish_workflow_continue_at:
                self._request_direct_correction()
            return

        if state == "WAITING_CORRECTION_TARGET":
            if self.correction_target is not None:
                self.publish_workflow_target = self.correction_target
                self.publish_workflow_reached_since = None
                self.publish_workflow_state = "WAITING_CORRECTION"
                self.publish_workflow_motion_started_at = time.monotonic()
                self.publish_workflow_continue_at = (
                    time.monotonic()
                    + max(0.0, AIRGAP_CORRECTION_WAIT_S)
                )
                self.publish_workflow_deadline = (
                    self.publish_workflow_continue_at + AIRGAP_MOTION_TIMEOUT_S
                )
                self._set_publish_workflow_status(
                    "THz rotation target published; waiting at least {:.1f} s "
                    "at unchanged XYZ while force control remains OFF"
                    .format(AIRGAP_CORRECTION_WAIT_S)
                )
            return

        if state == "WAITING_CORRECTION":
            if time.monotonic() >= self.publish_workflow_continue_at:
                if self.publish_workflow_retract_only:
                    self._complete_retract_only_publish_workflow()
                else:
                    self._restart_force_controller()

    def _force_controller_node(self):
        subscribers = self._topic_subscribers("/thz_gap_point")
        return self._find_force_controller(subscribers)

    def _fresh_contact_force(self):
        if self.latest_contact_force is None or self.latest_wrench_stamp is None:
            return None
        age = (rospy.Time.now() - self.latest_wrench_stamp).to_sec()
        if age > 1.0:
            return None
        return self.latest_contact_force

    def _control_rate_hz(self, controller_node):
        return max(1.0, float(rospy.get_param(
            controller_node + "/control_rate_hz",
            100.0,
        )))

    def _speed_to_ang_max(self, controller_node, speed_deg_s):
        return math.radians(speed_deg_s) / self._control_rate_hz(controller_node)

    def _ang_max_to_speed(self, controller_node, ang_max_rad_tick):
        return math.degrees(ang_max_rad_tick * self._control_rate_hz(controller_node))

    def bias_force(self):
        if self._force_controller_running():
            self._set_status(
                "Cannot bias force while force_controller is running; stop it "
                "and keep the probe unloaded first"
            )
            return

        try:
            rospy.wait_for_service("/set_sensor_bias", timeout=2.0)
            set_bias = rospy.ServiceProxy("/set_sensor_bias", SensorBias)
            response = set_bias(SensorBiasRequest(ft_sensor_bias=True))
        except (rospy.ROSException, rospy.ServiceException) as exc:
            self._set_status("Cannot bias force: {}".format(exc))
            return

        if not response.success:
            self._set_status("Force bias request failed")
            return

        self.force_plot.clear()
        self._set_status(
            "Force bias requested; keep the probe unloaded until Fx/Fy/Fz settle "
            "near zero"
        )

    def _apply_bridge_direction_param(self):
        rospy.set_param(
            "/thz_flask_bridge/swap_xy",
            BRIDGE_SWAP_XY,
        )
        rospy.set_param(
            "/thz_flask_bridge/reverse_x",
            BRIDGE_REVERSE_X,
        )
        rospy.set_param(
            "/thz_flask_bridge/reverse_y",
            BRIDGE_REVERSE_Y,
        )
        rospy.set_param(
            "/thz_flask_bridge/publish_repeats",
            BRIDGE_PUBLISH_REPEATS,
        )

    def start_system(self):
        if not self._port_is_open("127.0.0.1", 5000):
            if self.flask_proc is None:
                self._set_status("Starting air-gap client...")

                required_files = (
                    ROS_SETUP_FILE,
                    ROBOT_WORKSPACE_SETUP_FILE,
                    AIRGAP_VENV_ACTIVATE_FILE,
                    AIRGAP_PYTHON,
                    AIRGAP_CLIENT_SCRIPT,
                    AIRGAP_MODEL_MODULE,
                    AIRGAP_MODEL_ARTIFACT,
                )
                missing = [path for path in required_files if not os.path.isfile(path)]
                if missing:
                    self._set_status(
                        "Cannot start air-gap client; missing: {}".format(
                            ", ".join(missing)
                        )
                    )
                    return

                env = os.environ.copy()
                env.update(AIRGAP_CLIENT_ENV)
                client_directory = os.path.dirname(AIRGAP_CLIENT_SCRIPT)
                preflight_script = "\n".join([
                    "import importlib.util",
                    "import sys",
                    "sys.path.insert(0, {!r})".format(client_directory),
                    "import yaml",
                    "import rospy",
                    "import rostopic",
                    "import numpy",
                    "import requests",
                    "from geometry_msgs.msg import WrenchStamped",
                    (
                        "spec = importlib.util.spec_from_file_location("
                        "'airgap_client_preflight', {!r})"
                    ).format(AIRGAP_CLIENT_SCRIPT),
                    "client = importlib.util.module_from_spec(spec)",
                    "sys.modules[spec.name] = client",
                    "spec.loader.exec_module(client)",
                    "client.load_configs()",
                ])
                preflight_command = sourced_ros_command(
                    [
                        AIRGAP_PYTHON,
                        "-c",
                        preflight_script,
                    ]
                )
                try:
                    preflight = subprocess.run(
                        ["bash", "-lc", preflight_command],
                        env=env,
                        stdout=subprocess.PIPE,
                        stderr=subprocess.PIPE,
                        universal_newlines=True,
                        timeout=10.0,
                    )
                except (OSError, subprocess.SubprocessError) as exc:
                    self._set_status(
                        "Cannot check air-gap ROS environment: {}".format(exc)
                    )
                    return
                if preflight.returncode != 0:
                    details = preflight.stderr.strip() or preflight.stdout.strip()
                    if details:
                        details = details.splitlines()[-1]
                    else:
                        details = "preflight exited with code {}".format(
                            preflight.returncode
                        )
                    self._set_status(
                        "Air-gap ROS/venv environment is incomplete: {}".format(
                            details
                        )
                    )
                    return

                command = sourced_ros_command(
                    [
                        AIRGAP_PYTHON,
                        AIRGAP_CLIENT_SCRIPT,
                        "--enable-stage",
                    ]
                )
                self.flask_proc = subprocess.Popen(
                    ["bash", "-lc", command],
                    env=env,
                    start_new_session=True,
                )
                self.client_status.setText(
                    "Client starting: {} | model={}"
                    .format(
                        os.path.basename(AIRGAP_CLIENT_SCRIPT),
                        os.path.basename(AIRGAP_MODEL_ARTIFACT),
                    )
                )

        if not self._node_is_running("/thz_flask_bridge"):
            if self.bridge_proc is None:
                self._set_status("Starting THz bridge...")
                bridge_command = " && ".join([
                    "source {}".format(shlex.quote(ROS_SETUP_FILE)),
                    "source {}".format(
                        shlex.quote(ROBOT_WORKSPACE_SETUP_FILE)
                    ),
                    "exec rosrun thz_bridge thz_flask_bridge.py",
                ])
                self.bridge_proc = subprocess.Popen(
                    ["bash", "-lc", bridge_command],
                    start_new_session=True,
                )

        QTimer.singleShot(1200, self._report_start_result)

    def _report_start_result(self):
        bridge_running = self._node_is_running("/thz_flask_bridge")
        flask_running = self._port_is_open("127.0.0.1", 5000)
        if bridge_running and flask_running:
            if not self._default_thz_gain_applied:
                QTimer.singleShot(0, self._apply_default_thz_gain)
            try:
                health = self._read_json(AIRGAP_HEALTH_URL)
            except RuntimeError as exc:
                self.client_status.setText(
                    "Client port is open, but /health failed: {}".format(exc)
                )
                self._set_status("THz system running; fetch data next")
                return

            pitch = float(health.get("spiral_pitch_mm", float("nan")))
            inset = float(health.get("route_inset_mm", float("nan")))
            turn_dwell = float(health.get("turn_dwell_s", float("nan")))
            strength = float(health.get("force_prior_strength", float("nan")))
            early_stop = bool(health.get("early_stop_enabled", False))
            force = health.get("force", {})
            force_enabled = bool(force.get("enabled", False))
            force_snr = float(force.get("minimum_xy_snr", float("nan")))
            force_concentration = float(
                force.get("minimum_direction_concentration", float("nan"))
            )
            model_name = health.get("model", "unknown")
            plot_mode = health.get("plot_process_mode", "unknown")
            plot_persistence = health.get("final_plot_persistence", "unknown")
            self.client_status.setText(
                "Client ready: {} | pitch={:.1f} mm | inset={:.1f} mm | "
                "turn={:.2f}s | force={} (strength={:.2f}, SNR>={:.2f}, "
                "concentration>={:.2f}) | plot={} | early stop={}"
                .format(
                    model_name,
                    pitch,
                    inset,
                    turn_dwell,
                    "on" if force_enabled else "off",
                    strength,
                    force_snr,
                    force_concentration,
                    plot_mode,
                    "on" if early_stop else "off",
                )
            )

            mismatches = []
            expected_pitch = float(
                AIRGAP_CLIENT_ENV["AIRGAP_SPIRAL_PITCH_MM"]
            )
            expected_inset = float(
                AIRGAP_CLIENT_ENV["AIRGAP_ROUTE_INSET_MM"]
            )
            expected_strength = float(
                AIRGAP_CLIENT_ENV["AIRGAP_FORCE_PRIOR_STRENGTH"]
            )
            expected_force_snr = float(
                AIRGAP_CLIENT_ENV["AIRGAP_FORCE_MIN_XY_SNR"]
            )
            expected_force_concentration = float(
                AIRGAP_CLIENT_ENV["AIRGAP_FORCE_MIN_DIRECTION_CONCENTRATION"]
            )
            expected_turn_dwell = float(
                AIRGAP_CLIENT_ENV["AIRGAP_TURN_DWELL_S"]
            )
            if abs(pitch - expected_pitch) > 1e-6:
                mismatches.append("pitch")
            if abs(inset - expected_inset) > 1e-6:
                mismatches.append("inset")
            if abs(strength - expected_strength) > 1e-6:
                mismatches.append("force strength")
            if (
                    not math.isfinite(force_snr)
                    or abs(force_snr - expected_force_snr) > 1e-6):
                mismatches.append("force SNR gate")
            if (
                    not math.isfinite(force_concentration)
                    or abs(
                        force_concentration - expected_force_concentration
                    ) > 1e-6):
                mismatches.append("force concentration gate")
            if abs(turn_dwell - expected_turn_dwell) > 1e-6:
                mismatches.append("turn dwell")
            if (
                EXPECTED_AIRGAP_MODEL_NAME != "unknown"
                and model_name != EXPECTED_AIRGAP_MODEL_NAME
            ):
                mismatches.append("model")
            if not force_enabled:
                mismatches.append("force prior disabled")
            expected_early_stop = (
                AIRGAP_CLIENT_ENV["AIRGAP_ENABLE_EARLY_STOP"]
                .strip().lower() in {"1", "true", "yes", "on"}
            )
            if early_stop != expected_early_stop:
                mismatches.append("early stop mode")
            if plot_mode != "spawn_isolated":
                mismatches.append("plot process is not isolated")
            if plot_persistence != "until_next_scan_or_window_close":
                mismatches.append("final plot does not persist")
            if mismatches:
                self._set_status(
                    "Client started, but defaults do not match: {}"
                    .format(", ".join(mismatches))
                )
            else:
                self._set_status(
                    "THz system ready; air reference -> contact -> safe "
                    "early stop/full scan"
                )
        elif not bridge_running:
            self._set_status("THz bridge did not start; check ROS logs")
        else:
            self._set_status("Air-gap client did not start; check its terminal/log")

    def fetch_thz(self):
        if self.fetch_pub.get_num_connections() == 0:
            self._set_status("THz bridge is not connected; start the system first")
            return

        self.latest_gap_point = None
        self.airgap_status.setText(
            "Air-gap result: scanning; no correction point available yet"
        )
        self.fetch_pub.publish(Bool(data=True))
        self._set_status(
            "Fetch requested; capturing air reference, then waiting for contact"
        )

    def publish_thz_retract_only(self):
        self.publish_thz(retract_only=True)

    def publish_thz(self, retract_only=False):
        if self.publish_workflow_state != "IDLE":
            self._set_publish_workflow_status(
                "already running ({})".format(
                    self.publish_workflow_state.lower().replace("_", " ")
                )
            )
            return

        if self.direct_apply_pub.get_num_connections() == 0:
            self._set_publish_workflow_status(
                "cannot start: the THz bridge direct-pose input is not "
                "connected; restart Start THz Node + Client"
            )
            return
        if not self.bridge_data_ready:
            self._set_publish_workflow_status(
                "cannot start: no completed THz scan is cached; Fetch THz data "
                "first"
            )
            return
        if self.robot_goal_pub.get_num_connections() == 0:
            self._set_publish_workflow_status(
                "cannot start: robot-motion trajectory input is not connected"
            )
            return
        if self._fresh_tool_pose(max_age_s=1.0) is None:
            self._set_publish_workflow_status(
                "cannot start: no fresh /tool_link_ee_pose is available"
            )
            return
        try:
            rospy.wait_for_service(
                AIRGAP_FORCE_CONTROLLER_SERVICE,
                timeout=1.0,
            )
        except rospy.ROSException:
            self._set_publish_workflow_status(
                "cannot start: picobot_GUI force-controller service is not "
                "available; restart picobot_GUI with the updated code"
            )
            return

        controller_node = None
        try:
            for node in rosnode.get_node_names():
                if node == "/force_controller" or node.endswith(
                        "/force_controller"):
                    controller_node = node
                    break
        except Exception as exc:
            self._set_publish_workflow_status(
                "cannot inspect force_controller: {}".format(exc)
            )
            return
        if controller_node is None:
            self._set_publish_workflow_status(
                "cannot start: force_controller must be running before Publish"
            )
            return

        try:
            force_config = self._snapshot_force_controller(controller_node)
        except Exception as exc:
            self._set_publish_workflow_status(
                "cannot save the current force-controller settings: {}"
                .format(exc)
            )
            return

        # Publish uses the coefficient currently shown in this panel. This
        # keeps the visible/default or validation-requested value authoritative
        # even if the running controller was launched with an older value.
        force_config["thz_k_ang"] = float(self.gain_spin.value())

        self.publish_workflow_force_config = force_config
        self.publish_workflow_controller_stopped = False
        self.publish_workflow_retract_only = bool(retract_only)
        self.publish_workflow_continue_at = None
        self.publish_workflow_state = "STOPPING_FORCE"
        self.btn_publish.setEnabled(False)
        self._set_publish_workflow_status(
            "asking picobot_GUI to run its normal force-controller OFF method "
            "(terminate + join)"
        )
        self._run_force_controller_request(
            "stop",
            False,
        )

    def refresh_thz_tuning(self):
        controller_node = self._force_controller_node()
        if controller_node is None:
            self._set_status(
                "THz tuning not loaded: force_controller is not connected"
            )
            return

        gain_param = controller_node + "/thz_k_ang"
        speed_param = controller_node + "/thz_ang_max"
        active_param = controller_node + "/thz_timeout"
        enabled_param = controller_node + "/enable_thz_orientation"
        if not (
            rospy.has_param(gain_param)
            and rospy.has_param(speed_param)
            and rospy.has_param(active_param)
            and rospy.has_param(enabled_param)
        ):
            self._set_status(
                "THz tuning not available: force_controller is an old build"
            )
            return

        gain = float(rospy.get_param(gain_param))
        speed = self._ang_max_to_speed(
            controller_node,
            float(rospy.get_param(speed_param)),
        )
        active_time = float(rospy.get_param(active_param))
        enabled = bool(rospy.get_param(enabled_param))
        legacy_reverse = bool(rospy.get_param(
            "/thz_flask_bridge/reverse_direction",
            False,
        ))
        reverse_x = bool(rospy.get_param(
            "/thz_flask_bridge/reverse_x",
            legacy_reverse,
        ))
        reverse_y = bool(rospy.get_param(
            "/thz_flask_bridge/reverse_y",
            legacy_reverse,
        ))
        swap_xy = bool(rospy.get_param(
            "/thz_flask_bridge/swap_xy",
            True,
        ))
        self._sync_tuning_widgets(
            gain,
            speed,
            active_time,
            enabled,
            swap_xy,
            reverse_x,
            reverse_y,
        )
        self._set_status(
            "THz tuning loaded: gain={:.1f} rad/m, speed={:.1f} deg/s, "
            "active={:.1f}s".format(
                gain,
                speed,
                active_time,
            )
        )

    def _apply_default_thz_gain(self):
        """Apply the configured startup gain without enabling correction."""

        if self._default_thz_gain_applied:
            self.refresh_thz_tuning()
            return
        controller_node = self._force_controller_node()
        if controller_node is None:
            return
        gain_param = controller_node + "/thz_k_ang"
        if not rospy.has_param(gain_param):
            return
        try:
            client = dynamic_reconfigure.client.Client(
                controller_node,
                timeout=1.5,
            )
            client.update_configuration({
                "thz_k_ang": DEFAULT_THZ_GAIN_RAD_PER_M,
            })
        except Exception as exc:
            self._set_status(
                "Cannot apply default THz gain: {}".format(exc)
            )
            self.refresh_thz_tuning()
            return
        self._default_thz_gain_applied = True
        self.refresh_thz_tuning()

    def refresh_force_xy_tuning(self):
        controller_node = self._force_controller_node()
        if controller_node is None:
            self._set_status(
                "Force XY tuning not loaded: force_controller is not connected"
            )
            return

        params = [
            controller_node + "/force_xy_k_ang",
            controller_node + "/force_xy_ang_max",
            controller_node + "/force_xy_deadband_N",
            controller_node + "/force_xy_total_angle_limit",
            controller_node + "/force_xy_swap_axes",
            controller_node + "/force_xy_reverse_roll",
            controller_node + "/force_xy_reverse_pitch",
        ]
        if not all(rospy.has_param(param) for param in params):
            self._set_status(
                "Force XY tuning not available: force_controller is an old build"
            )
            return

        gain = float(rospy.get_param(controller_node + "/force_xy_k_ang"))
        step_limit = float(rospy.get_param(controller_node + "/force_xy_ang_max"))
        deadband = float(rospy.get_param(
            controller_node + "/force_xy_deadband_N"
        ))
        total_limit = float(rospy.get_param(
            controller_node + "/force_xy_total_angle_limit"
        ))
        swap_axes = bool(rospy.get_param(
            controller_node + "/force_xy_swap_axes"
        ))
        reverse_roll = bool(rospy.get_param(
            controller_node + "/force_xy_reverse_roll"
        ))
        reverse_pitch = bool(rospy.get_param(
            controller_node + "/force_xy_reverse_pitch"
        ))
        self._sync_force_xy_widgets(
            gain,
            step_limit,
            deadband,
            total_limit,
            swap_axes,
            reverse_roll,
            reverse_pitch,
        )
        self._set_status(
            "Force XY tuning loaded: gain={:.6f}, step={:.6f}, "
            "deadband={:.3f}, limit={:.3f}, swap={}, rev_roll={}, "
            "rev_pitch={}".format(
                gain,
                step_limit,
                deadband,
                total_limit,
                "on" if swap_axes else "off",
                "on" if reverse_roll else "off",
                "on" if reverse_pitch else "off",
            )
        )

    def apply_thz_tuning(self):
        controller_node = self._force_controller_node()
        if controller_node is None:
            self._set_status(
                "Cannot apply tuning: force_controller is not subscribed"
            )
            return

        enabled_param = controller_node + "/enable_thz_orientation"
        if not rospy.has_param(enabled_param):
            self._set_status(
                "Cannot apply tuning: running force_controller is an old build"
            )
            return

        gain = float(self.gain_spin.value())
        speed = float(self.speed_spin.value())
        active_time = float(self.active_spin.value())
        ang_max = self._speed_to_ang_max(controller_node, speed)

        try:
            client = dynamic_reconfigure.client.Client(
                controller_node,
                timeout=1.5,
            )
            client.update_configuration({
                "enable_thz_orientation": self.enable_thz.isChecked(),
                "thz_k_ang": gain,
                "thz_ang_max": ang_max,
                "thz_timeout": active_time,
            })
            self._apply_bridge_direction_param()
        except Exception as exc:
            self._set_status("Cannot apply tuning: {}".format(exc))
            return

        self._set_status(
            "THz tuning applied: gain={:.1f} rad/m, speed={:.1f} deg/s, "
            "active={:.1f}s, swap_xy={}, reverse_x={}, reverse_y={}".format(
                gain,
                speed,
                active_time,
                "on" if BRIDGE_SWAP_XY else "off",
                "on" if BRIDGE_REVERSE_X else "off",
                "on" if BRIDGE_REVERSE_Y else "off",
            )
        )

    def apply_force_xy_tuning(self):
        controller_node = self._force_controller_node()
        if controller_node is None:
            self._set_status(
                "Cannot apply Force XY tuning: force_controller is not connected"
            )
            return

        params = [
            controller_node + "/force_xy_k_ang",
            controller_node + "/force_xy_ang_max",
            controller_node + "/force_xy_deadband_N",
            controller_node + "/force_xy_total_angle_limit",
        ]
        if not all(rospy.has_param(param) for param in params):
            self._set_status(
                "Cannot apply Force XY tuning: running force_controller is old"
            )
            return

        gain = float(self.force_xy_gain_spin.value())
        step_limit = float(self.force_xy_step_spin.value())
        deadband = float(self.force_xy_deadband_spin.value())
        total_limit = float(self.force_xy_limit_spin.value())
        swap_axes = bool(self.force_xy_swap_axes.isChecked())
        reverse_roll = bool(self.force_xy_reverse_roll.isChecked())
        reverse_pitch = bool(self.force_xy_reverse_pitch.isChecked())

        try:
            client = dynamic_reconfigure.client.Client(
                controller_node,
                timeout=1.5,
            )
            client.update_configuration({
                "force_xy_k_ang": gain,
                "force_xy_ang_max": step_limit,
                "force_xy_deadband_N": deadband,
                "force_xy_total_angle_limit": total_limit,
                "force_xy_swap_axes": swap_axes,
                "force_xy_reverse_roll": reverse_roll,
                "force_xy_reverse_pitch": reverse_pitch,
            })
        except Exception as exc:
            self._set_status("Cannot apply Force XY tuning: {}".format(exc))
            return

        self._set_status(
            "Force XY tuning applied live: gain={:.6f}, step={:.6f}, "
            "deadband={:.3f}, limit={:.3f}, swap={}, rev_roll={}, "
            "rev_pitch={}".format(
                gain,
                step_limit,
                deadband,
                total_limit,
                "on" if swap_axes else "off",
                "on" if reverse_roll else "off",
                "on" if reverse_pitch else "off",
            )
        )

    def reset_force_xy_limit(self):
        controller_node = self._force_controller_node()
        if controller_node is None:
            self._set_status(
                "Cannot reset Force XY limit: force_controller is not connected"
            )
            return

        reset_param = controller_node + "/force_xy_reset_limit"
        if not rospy.has_param(reset_param):
            self._set_status(
                "Cannot reset Force XY limit: running force_controller is old"
            )
            return

        try:
            client = dynamic_reconfigure.client.Client(
                controller_node,
                timeout=1.5,
            )
            client.update_configuration({
                "force_xy_reset_limit": True,
            })
        except Exception as exc:
            self._set_status("Cannot reset Force XY limit: {}".format(exc))
            return

        self._set_status(
            "Force XY limit baseline reset requested; total limit now starts "
            "from the current target orientation"
        )

    @staticmethod
    def _stop_process(proc):
        if proc is None or proc.poll() is not None:
            return
        try:
            os.killpg(proc.pid, signal.SIGTERM)
        except ProcessLookupError:
            pass

    def closeEvent(self, event):
        self.health_timer.stop()
        self.publish_workflow_timer.stop()
        self._stop_process(self.bridge_proc)
        self._stop_process(self.flask_proc)
        rospy.signal_shutdown("Air-gap panel closed")
        event.accept()


if __name__ == "__main__":
    app = QApplication(sys.argv)
    gui = THzGUI()
    gui.show()
    sys.exit(app.exec_())
