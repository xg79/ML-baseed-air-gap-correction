from PyQt5.QtWidgets import *
from PyQt5.QtCore import QTimer, Qt, QTime, pyqtSignal
from PyQt5.QtGui import QPalette, QColor
from ros_interface import RosLaunchProcess, ROSInterface
from styles import *
import rospy
from geometry_msgs.msg import PoseStamped, WrenchStamped, TransformStamped
from std_msgs.msg import Float32
from std_srvs.srv import SetBool, SetBoolResponse
from multiprocessing import Queue
from config import *
import numpy as np
import pyqtgraph as pg
from dynamic_reconfigure.client import Client
from dynamic_reconfigure import DynamicReconfigureParameterException
import datetime

import re
from std_msgs.msg import Time as RosTimeMsg
import subprocess
import os
import time
import ast
import threading



class PicobotGui(QMainWindow):
    force_controller_service_request = pyqtSignal(object)

    def __init__(self):
        super().__init__()
        self.setWindowTitle('PicoBot GUI')
        self.setGeometry(100, 100, 760, 800)
        self.setMinimumWidth(720)

        rospy.init_node('picobot_gui', anonymous=True)
        self.uuid = rospy.get_param("/run_id")
        self.pub_home_pose = rospy.Publisher(TOPICS['robot_run'], PoseStamped, queue_size=1)

        self.processes = {}
        self.status_queue = Queue()
        self.force_data = []
        self.plot_run = False
        self.timeout_duration = TIMEOUT['default']
        self.elapsed_time = QTime(0, 0, 0)  # Start at 00:00:00
        self.gui_elapsed_time = QTime(0, 0, 0)  # Start at 00:00:00
        self.dyn_reconf_force = None
        self.dyn_reconf_force_client = None
        self.force_controller_parameter_names = set()
        self.force_plot_buffer_duration = 70  # Buffer duration in seconds
        self.max_points = self.force_plot_buffer_duration * 10 # i think it depends on frequency of force topic

        self.init_ui()

        # The air-gap panel must ask this GUI to stop/start force control,
        # because this process owns the RosLaunchProcess stored in
        # self.processes.  The service callback runs in a ROS thread and hands
        # the request to Qt so the normal checkbox method remains the single
        # implementation of the controller lifecycle.
        self.force_controller_service_request.connect(
            self._handle_force_controller_service_request,
            Qt.QueuedConnection,
        )
        self.force_controller_service = rospy.Service(
            "/picobot_gui/set_force_controller",
            SetBool,
            self._force_controller_service_cb,
        )

        self.timer = QTimer(self)
        self.timer.setInterval(1000) # this is actually update interval in milliseconds
        self.timer.timeout.connect(self.update_status)
        self.timer.start()

        self.force_controller_timer = QTimer(self)
        self.force_controller_timer.timeout.connect(self.on_force_controller_timeout)

        self.time_now = ""
        self.pub_recording_start = rospy.Publisher("/recording_start", RosTimeMsg, queue_size=1, latch=True)

        self.record_base_name = None
        self.file_name = ""      # 防止 attribute error
        self.time_now = ""


    def init_ui(self):
        # Main Layout
        self.main_layout = QVBoxLayout()

        # PICOBOT STATUS PANEL
        self.status_panel = QWidget(self)
        self.status_panel.setStyleSheet("background-color: white;")

        # self.main_layout.addSpacerItem(QSpacerItem(20, 40, QSizePolicy.Minimum, QSizePolicy.Expanding))
        
        self.label_layout = QHBoxLayout()

        self.fixed_status_label = QLabel("PicoBot Status:  ", self)
        self.fixed_status_label.setStyleSheet("font-size: 30px;")
        # self.fixed_status_label.setAlignment(Qt.AlignCenter)
        self.label_layout.addWidget(self.fixed_status_label)

        self.status_label = QLabel("GUI Running", self)
        self.status_label.setStyleSheet("font-size: 30px;")
        # self.status_label.setAlignment(Qt.AlignCenter)
        self.label_layout.addWidget(self.status_label)

        self.status_panel.setLayout(self.label_layout)
        self.main_layout.addWidget(self.status_panel)

        self.main_layout.addSpacerItem(QSpacerItem(20, 40, QSizePolicy.Minimum, QSizePolicy.Expanding))

        # HOME POSITION BUTTON
        self.home_panel = QWidget(self)
        self.home_layout = QHBoxLayout()

        self.main_clock_label_layout = QVBoxLayout()

        self.main_clock_label_name = QLabel("GUI Elapsed Time", self)
        self.main_clock_label_name.setStyleSheet("font-size: 30px;")
        set_label_color(self.main_clock_label_name, 'green')
        self.main_clock_label_layout.addWidget(self.main_clock_label_name)

        self.main_clock_label = QLabel("00:00:00", self)
        self.main_clock_label.setStyleSheet("font-size: 30px;")
        self.main_clock_label_layout.addWidget(self.main_clock_label)

        self.home_layout.addLayout(self.main_clock_label_layout)

        self.button_go_home = QPushButton('Home Position', self)
        self.button_go_home.setFixedSize(200, 100)
        self.button_go_home.setStyleSheet("font-size: 25px;")
        self.button_go_home.clicked.connect(self.go_home)
        self.home_layout.addWidget(self.button_go_home)

        self.home_panel.setLayout(self.home_layout)
        self.main_layout.addWidget(self.home_panel)

        # Spacer
        self.main_layout.addSpacerItem(QSpacerItem(20, 40, QSizePolicy.Minimum, QSizePolicy.Expanding))

        # CONTROL PANEL: ALL CHECKBOXEs 
        self.control_panel = QWidget(self)
        self.control_panel.setStyleSheet("background-color: white;")

        self.chekbox_layout = QGridLayout()

        self.switch_robot_motion = self.create_checkbox("Robot Motion", self.toggle_robot_motion)
        self.chekbox_layout.addWidget(self.switch_robot_motion, 0, 0)

        self.detection_pose_switch = self.create_checkbox("Detection", self.toggle_detection)
        self.chekbox_layout.addWidget(self.detection_pose_switch, 0, 1)

        self.switch_send_pose = self.create_checkbox("Send Pose", self.toggle_send_pose)
        self.chekbox_layout.addWidget(self.switch_send_pose, 0, 2)

        self.switch_compute_wrench = self.create_checkbox("Get Force", self.toggle_wrench)
        self.chekbox_layout.addWidget(self.switch_compute_wrench, 1, 0)

        self.switch_force_controller = self.create_checkbox("Force Controller", self.toggle_force_controller)
        # self.switch_force_controller = self.create_checkbox("Force Controller", self.auto_reccord_results)
        # self.switch_force_controller.stateChanged.connect(self.toggle_record_THz)
        self.chekbox_layout.addWidget(self.switch_force_controller, 1, 1)

        # self.switch_force_ortn_controller = self.create_checkbox("Orient/Force Cont.", self.toggle_force_oreint_controller)
        # self.chekbox_layout.addWidget(self.switch_force_ortn_controller, 2, 1)

        self.switch_plot_force = self.create_checkbox("Plot Force", self.toggle_plot_force)
        self.chekbox_layout.addWidget(self.switch_plot_force, 1, 2)

        self.bias_force_button = QPushButton('Bias Force', self)
        self.bias_force_button.setFixedSize(150, 50)
        self.bias_force_button.setStyleSheet("font-size: 25px;")
        self.bias_force_button.clicked.connect(self.bias_force_b)
        self.chekbox_layout.addWidget(self.bias_force_button,2,0)

        self.switch_record_THz = self.create_checkbox("THz Record On", self.toggle_record_THz)
        self.chekbox_layout.addWidget(self.switch_record_THz, 2, 2)

        self.orientation_mode_combo = QComboBox(self)
        self.orientation_mode_combo.addItem("Off", 0)
        self.orientation_mode_combo.addItem("THz", 1)
        self.orientation_mode_combo.addItem("Force XY", 2)
        self.orientation_mode_combo.setToolTip(
            "Select one roll/pitch correction source. Force XY uses live Fx/Fy."
        )
        self.orientation_mode_combo.setFixedSize(120, 50)
        self.orientation_mode_combo.setStyleSheet("font-size: 16px;")
        self.chekbox_layout.addWidget(self.orientation_mode_combo, 2, 1)

        self.control_panel.setLayout(self.chekbox_layout)
        self.main_layout.addWidget(self.control_panel)

        self.main_layout.addSpacerItem(QSpacerItem(20, 40, QSizePolicy.Minimum, QSizePolicy.Expanding))

        # MESSAGE Lable panel
        self.current_pose_label = QLabel("Current Pose: N/A", self)
        self.current_pose_label.setStyleSheet("font-size: 25px;")
        self.current_pose_label.setAlignment(Qt.AlignCenter)
        # self.main_layout.addWidget(self.current_pose_label)

        self.force_value_label = QLabel("Current Force: N/A", self)
        self.force_value_label.setStyleSheet("font-size: 25px;")
        self.force_value_label.setAlignment(Qt.AlignCenter)
        self.main_layout.addWidget(self.force_value_label)

        # BAG PANEL
        self.bag_panel = QWidget(self)
        self.bag_layout = QGridLayout()

        self.record_bag_button = self.create_checkbox('Record Force/Pose', self.record_bag_b)
        self.bag_layout.addWidget(self.record_bag_button, 0,1)

        self.read_bag_button = QPushButton('Read Bag', self)
        self.read_bag_button.setFixedSize(150, 50)
        self.read_bag_button.setStyleSheet("font-size: 25px;")
        self.read_bag_button.clicked.connect(self.read_bag_b)
        self.bag_layout.addWidget(self.read_bag_button,0,2)

        # self.main_layout.addSpacerItem(QSpacerItem(20, 40, QSizePolicy.Minimum, QSizePolicy.Expanding))

        self.bag_panel.setLayout(self.bag_layout)
        self.main_layout.addWidget(self.bag_panel)

        # FILE NAME PANEL
        self.file_name_panel = QWidget(self)
        self.file_name_layout = QHBoxLayout()
        self.file_name_panel.setStyleSheet("background-color: white;")

        self.file_name_label = QLabel("Files Name:", self)
        self.file_name_label.setStyleSheet("font-size: 20px;")
        self.file_name_layout.addWidget(self.file_name_label)

        self.file_name_input = QLineEdit(self)
        self.file_name_input.setStyleSheet("font-size: 20px;")
        self.file_name_input.setPlaceholderText("Enter_File_Name_with (no_spaces)")
        # self.file_name_input.setFixedWidth(400)
        self.file_name_layout.addWidget(self.file_name_input)

        self.file_name_panel.setLayout(self.file_name_layout)
        self.main_layout.addWidget(self.file_name_panel)

        #FORCE CONTROLLER/TIMER PANEL
        self.force_info_panel = QWidget(self)
        self.force_info_layout = QGridLayout()
        self.force_info_layout.setColumnStretch(3, 1)

        self.force_timeout_label = QLabel("Force Controller Timeout:", self)
        self.force_timeout_label.setStyleSheet("font-size: 20px;")
        self.force_info_layout.addWidget(self.force_timeout_label, 0, 0)

        self.force_timeout_spinbox = QSpinBox(self)
        self.force_timeout_spinbox.setStyleSheet("font-size: 20px;")
        self.force_timeout_spinbox.setRange(1, TIMEOUT['max'])  # Set range for timeout in seconds
        self.force_timeout_spinbox.setValue(TIMEOUT['default'])  # Default value
        self.force_timeout_spinbox.setSuffix(' s')
        self.force_info_layout.addWidget(self.force_timeout_spinbox, 0, 1)

        self.dyn_reconf_force_spinbox_label = QLabel("Desired Force:", self)
        self.dyn_reconf_force_spinbox_label.setStyleSheet("font-size: 20px;")
        self.force_info_layout.addWidget(
            self.dyn_reconf_force_spinbox_label, 0, 2
        )

        self.dyn_reconf_force_spinbox = QDoubleSpinBox(self)
        self.dyn_reconf_force_spinbox.setStyleSheet("font-size: 20px;")
        self.dyn_reconf_force_spinbox.setRange(0.0, 5.0)
        self.dyn_reconf_force_spinbox.setSingleStep(0.1)
        self.dyn_reconf_force_spinbox.setDecimals(1)
        self.dyn_reconf_force_spinbox.setValue(3.0)
        self.dyn_reconf_force_spinbox.setSuffix(' N')
        self.force_info_layout.addWidget(self.dyn_reconf_force_spinbox, 0, 3)

        self.force_ramp_checkbox = QCheckBox("Ramp force", self)
        self.force_ramp_checkbox.setToolTip(
            "After bias, ramp from 0 N to the target force."
        )
        self.force_info_layout.addWidget(self.force_ramp_checkbox, 1, 0)

        self.ramp_rate_label = QLabel(self)
        self.force_info_layout.addWidget(self.ramp_rate_label, 1, 1)
        self.ramp_rate_slider = QSlider(Qt.Horizontal, self)
        self.ramp_rate_slider.setRange(1, 200)
        self.ramp_rate_slider.setValue(20)
        self.force_info_layout.addWidget(self.ramp_rate_slider, 1, 2, 1, 2)

        self.probe_speed_label = QLabel(self)
        self.force_info_layout.addWidget(self.probe_speed_label, 2, 0, 1, 2)
        self.probe_speed_slider = QSlider(Qt.Horizontal, self)
        self.probe_speed_slider.setRange(1, 250)
        self.probe_speed_slider.setValue(200)
        self.probe_speed_slider.setPageStep(10)
        self.probe_speed_slider.setToolTip(
            "Maximum probe speed, from 0.1 to 25.0 mm/s."
        )
        self.force_info_layout.addWidget(self.probe_speed_slider, 2, 2, 1, 2)

        self.force_info_panel.setLayout(self.force_info_layout)
        self.main_layout.addWidget(self.force_info_panel)

        self.force_control_help = QLabel(
            "1. Enable Get Force and Bias Force while stationary. "
            "2. Set target force, ramp and speed. 3. Enable Force Controller. "
            "Choose orientation mode before or during control.",
            self,
        )
        self.force_control_help.setWordWrap(True)
        self.force_control_help.setStyleSheet("font-size: 18px;")
        self.main_layout.addWidget(self.force_control_help)

        self.dyn_reconf_force_spinbox.valueChanged.connect(
            self.update_force_controller_config
        )
        self.force_ramp_checkbox.toggled.connect(
            self.update_force_controller_config
        )
        self.orientation_mode_combo.currentIndexChanged.connect(
            self.update_force_controller_config
        )
        self.ramp_rate_slider.valueChanged.connect(
            self._refresh_force_control_labels
        )
        self.probe_speed_slider.valueChanged.connect(
            self._refresh_force_control_labels
        )
        self.ramp_rate_slider.sliderReleased.connect(
            self.update_force_controller_config
        )
        self.probe_speed_slider.sliderReleased.connect(
            self.update_force_controller_config
        )
        self._refresh_force_control_labels()

         # TIMER PANEL
        self.timer_panel = QWidget(self)
        self.timer_layout = QHBoxLayout()
        self.timer_panel.setStyleSheet("background-color: white;")

        self.progress_bar = QProgressBar(self)
        self.progress_bar.setStyleSheet("font-size: 20px;")
        self.progress_bar.setRange(0, TIMEOUT['default'])  # 60 seconds
        self.progress_bar.setValue(0)
        self.progress_bar.setTextVisible(True)
        self.progress_bar.setFixedWidth(400)
        self.timer_layout.addWidget(self.progress_bar)

        self.clock_label = QLabel("00:00:00", self)
        self.clock_label.setStyleSheet("font-size: 40px;")
        set_label_color(self.clock_label, 'red')
        self.timer_layout.addWidget(self.clock_label)

        self.timer_panel.setLayout(self.timer_layout)
        self.main_layout.addWidget(self.timer_panel)

        # PLOT PANEL
        self.force_plot = pg.PlotWidget(self)
        self.force_plot.setBackground('w')  # Set background to white
        self.force_plot.setMinimumSize(400, 200)  # Set minimum size
        self.force_plot.setMaximumSize(800, 800)  # Set maximum size
        self.force_plot.setTitle("Force Value Over Time")
        self.force_plot.setLabel('left', 'Force', 'N')
        self.force_plot.setLabel('bottom', 'Time', 's')
        self.force_plot_curve = self.force_plot.plot(pen=pg.mkPen(color='r', width=2))
        self.main_layout.addWidget(self.force_plot)

        # SET MAIN LAYOUT
        container = QWidget()
        container.setLayout(self.main_layout)
        self.setCentralWidget(container)

############################### Functions ###############################
    def create_checkbox(self, text, method):
        checkbox = QCheckBox(text, self)
        checkbox.stateChanged.connect(method)
        set_checkbox_style(checkbox, 'black')
        return checkbox
    

    def _thz_txt_paths(self, base):
        home = os.path.expanduser("~")
        return {
            "force": os.path.join(home, "Recordings", "Force", f"Force_{base}.txt"),
            "pos":   os.path.join(home, "Recordings", "Position", f"Position_{base}.txt"),
            "pulse": os.path.join(home, "Recordings", "Pulse", f"Pulse_{base}.txt"),
            "time":  os.path.join(home, "Recordings", "Time", f"Time_{base}.txt"),
        }

    def _wait_for_files_ready(self, base, timeout_sec=8.0):
        paths = self._thz_txt_paths(base)
        t0 = time.time()
        while time.time() - t0 < timeout_sec:
            if all(os.path.exists(p) for p in paths.values()):
                try:
                    # 至少 pulse/time 必须非空，否则就是“只创建了文件但没录到数据”
                    if os.path.getsize(paths["pulse"]) > 0 and os.path.getsize(paths["time"]) > 0:
                        return True
                except Exception:
                    pass
            time.sleep(0.2)
        return False



    def _finalize_recording(self, base):
        paths = self._thz_txt_paths(base)
        missing = [k for k,p in paths.items() if (not os.path.exists(p)) or os.path.getsize(p) == 0]
        if missing:
            self.status_label.setText(f"NPZ failed: missing/empty {missing}")
            set_label_color(self.status_label, 'red')
            return

        try:
            self.save_to_npz(base)
            self.status_label.setText("THz npz saved")
            set_label_color(self.status_label, 'green')
        except Exception as e:
            self.status_label.setText(f"THz npz failed: {e}")
            set_label_color(self.status_label, 'red')

        try:
            self.merge_bag_thz_npz(base)
        except Exception as e:
            print("Merged npz failed:", e)





    def go_home(self):
        if 'force_controller' in self.processes and self.processes['force_controller'].is_alive():
            self.status_label.setText("Cannot move: Force controller is ON")
            set_label_color(self.status_label, 'red')
            return
        if 'robot_motion' not in self.processes or not self.processes['robot_motion'].is_alive():
            self.status_label.setText("Cannot move: Robot Motion is OFF")
            set_label_color(self.status_label, 'red')
            return

        self.status_label.setText("Home Pose: Sending.../Reached")
        self.reset_main_label()
        home_pose = get_home_pose()
        self.pub_home_pose.publish(home_pose)

    def toggle_robot_motion(self, state):
        self.toggle_process(state, 'robot_motion', LAUNCH_FILES['robot_motion'])

    def toggle_detection(self, state):
        self.toggle_process(state, 'detection', LAUNCH_FILES['detection'])

    def toggle_wrench(self, state):
        self.toggle_process(state, 'wrench', LAUNCH_FILES['wrench'])
        if state == 2:
            self.force_subscriber = rospy.Subscriber(TOPICS['force_topic'], WrenchStamped, self.update_force_value)
            self.current_pose_subscriber = rospy.Subscriber(TOPICS['current_pose'], TransformStamped, self.update_current_pose_value)
        else:
            if hasattr(self, 'force_subscriber'):
                self.force_subscriber.unregister()
                self.current_pose_subscriber.unregister()
                self.force_value_label.setText("Force in Z:   N/A")
                self.current_pose_label.setText("Current Pose: N/A")

    def auto_reccord_results(self, state):
        self.toggle_record_THz(state)
        self.temp_toggle_force_controller(state)

    def temp_toggle_force_controller(self, state):
        if (
            state == 2
            and (
                'wrench' not in self.processes
                or not self.processes['wrench'].is_alive()
            )
        ):
            self.status_label.setText("Cannot move: Get Force is OFF")
            set_label_color(self.status_label, 'red')
            return
        # if 'contact_force_controller' in self.processes and self.processes['contact_force_controller'].is_alive():
        #     self.status_label.setText("Cannot apply: Oreint/Force controller is ON")
        #     set_label_color(self.status_label, 'red')
        #     return

        if state == 2:
            self.bias_force_b()
            rospy.sleep(0.1)
            self.toggle_process(
                state,
                'force_controller',
                self._force_controller_launch_file(),
            )
            self._connect_force_controller_client()
            self.update_force_controller_config()

            self.timeout_duration = self.force_timeout_spinbox.value()
            self.progress_bar.setRange(0, self.timeout_duration)
            # self.force_controller_timer.start(self.timeout_duration*1000)
            self.force_controller_timer.start(1000)  # Start a timer to update progress bar
            if 'record_thz' not in self.processes:
                self.status_label.setText("Force Controller running")
                set_label_color(self.status_label, 'green')
            else:
                self.status_label.setText("Force Cont. ON + THz recording")
                set_label_color(self.status_label, 'green')
            self.force_control_help.setText(
                "Force Controller active. Target force, ramp rate and speed are live. "
                "With Ramp on, Desired Force is the final ramp target. "
                "Orientation mode is live; stop before changing Ramp mode."
            )
            self.force_ramp_checkbox.setEnabled(False)

        else:
            self.force_controller_timer.stop()
            self.elapsed_time = QTime(0, 0, 0)
            self.progress_bar.setValue(0)
            self.reset_main_label()
            if 'force_controller' in self.processes:
                self.processes['force_controller'].terminate()
                self.processes['force_controller'].join()
                del self.processes['force_controller']
            self.dyn_reconf_force_client = None
            self.force_controller_parameter_names = set()
            self.force_ramp_checkbox.setEnabled(True)
            self._set_force_control_instructions()


    def toggle_force_controller(self, state):
        if (
            state == 2
            and (
                'wrench' not in self.processes
                or not self.processes['wrench'].is_alive()
            )
        ):
            self.status_label.setText("Cannot move: Get Force is OFF")
            set_label_color(self.status_label, 'red')
            return
        # if 'contact_force_controller' in self.processes and self.processes['contact_force_controller'].is_alive():
        #     self.status_label.setText("Cannot apply: Oreint/Force controller is ON")
        #     set_label_color(self.status_label, 'red')
        #     return
            
        if state == 2:
            self.toggle_process(
                state,
                'force_controller',
                self._force_controller_launch_file(),
            )
            self._connect_force_controller_client()
            self.update_force_controller_config()

            self.timeout_duration = self.force_timeout_spinbox.value()
            self.progress_bar.setRange(0, self.timeout_duration)
            # self.force_controller_timer.start(self.timeout_duration*1000)
            self.force_controller_timer.start(1000)  # Start a timer to update progress bar
            if 'record_thz' not in self.processes:
                self.status_label.setText("Force Controller running")
                set_label_color(self.status_label, 'green')
            else:
                self.status_label.setText("Force Cont. ON + THz recording")
                set_label_color(self.status_label, 'green')
            self.force_control_help.setText(
                "Force Controller active. Target force, ramp rate and speed are live. "
                "With Ramp on, Desired Force is the final ramp target. "
                "Orientation mode is live; stop before changing Ramp mode."
            )
            self.force_ramp_checkbox.setEnabled(False)
                
        else:
            self.force_controller_timer.stop()
            self.elapsed_time = QTime(0, 0, 0)
            self.progress_bar.setValue(0)
            self.reset_main_label()
            if 'force_controller' in self.processes:
                self.processes['force_controller'].terminate()
                self.processes['force_controller'].join()
                del self.processes['force_controller']
            self.dyn_reconf_force_client = None
            self.force_controller_parameter_names = set()
            self.force_ramp_checkbox.setEnabled(True)
            self._set_force_control_instructions()

    def _force_controller_service_cb(self, request):
        command = {
            'enabled': bool(request.data),
            'done': threading.Event(),
            'success': False,
            'message': '',
        }
        self.force_controller_service_request.emit(command)
        if not command['done'].wait(30.0):
            return SetBoolResponse(
                success=False,
                message=(
                    "picobot_GUI did not finish the force-controller request "
                    "within 30 seconds"
                ),
            )
        return SetBoolResponse(
            success=bool(command['success']),
            message=str(command['message']),
        )

    def _handle_force_controller_service_request(self, command):
        enabled = bool(command['enabled'])
        try:
            process = self.processes.get('force_controller')
            running = process is not None and process.is_alive()
            if enabled != running:
                if enabled:
                    # Air-gap correction has already been applied as a
                    # PoseStamped goal.  Restart the ordinary Z-only force
                    # controller so the same THz angle is not applied again.
                    off_index = self.orientation_mode_combo.findData(0)
                    if off_index >= 0:
                        self.orientation_mode_combo.blockSignals(True)
                        self.orientation_mode_combo.setCurrentIndex(off_index)
                        self.orientation_mode_combo.blockSignals(False)
                # This is the exact method used by the Force Controller
                # checkbox.  Its OFF branch executes terminate(), join(), del;
                # its ON branch launches the ordinary force controller.
                self.toggle_force_controller(2 if enabled else 0)

            process = self.processes.get('force_controller')
            running = process is not None and process.is_alive()
            command['success'] = running == enabled
            command['message'] = (
                "ordinary Z-only force controller started by picobot_GUI"
                if enabled and running
                else "force controller stopped by picobot_GUI"
                if not enabled and not running
                else "picobot_GUI could not change force-controller state"
            )

            # Keep the visible checkbox synchronized without invoking the
            # lifecycle method a second time.
            self.switch_force_controller.blockSignals(True)
            self.switch_force_controller.setChecked(running)
            self.switch_force_controller.blockSignals(False)
        except Exception as exc:
            command['success'] = False
            command['message'] = "picobot_GUI force-controller error: {}".format(
                exc
            )
            rospy.logerr(command['message'])
        finally:
            command['done'].set()

    def _refresh_force_control_labels(self):
        ramp_rate = self.ramp_rate_slider.value() / 100.0
        speed = self.probe_speed_slider.value() / 10.0
        self.ramp_rate_label.setText(f"Ramp: {ramp_rate:.2f} N/s")
        self.probe_speed_label.setText(
            f"Speed: {speed:.1f} mm/s (max 25.0)"
        )

    def _force_controller_configuration(self):
        target_force = float(self.dyn_reconf_force_spinbox.value())
        orientation_mode = int(self.orientation_mode_combo.currentData() or 0)
        return {
            'desired_force': target_force,
            'auto_ramp_force': self.force_ramp_checkbox.isChecked(),
            'ramp_start_force': 0.0,
            'ramp_max_force': target_force,
            'force_ramp_rate': self.ramp_rate_slider.value() / 100.0,
            'max_dZ': self.probe_speed_slider.value() / 1000000.0,
            'orientation_mode': orientation_mode,
            'enable_thz_orientation': orientation_mode == 1,
        }

    def _force_controller_launch_file(self):
        config = self._force_controller_configuration()
        launch_file = list(LAUNCH_FILES['force_controller'])
        launch_file.extend([
            f"desired_force:={config['desired_force']}",
            "auto_ramp_force:="
            f"{'true' if config['auto_ramp_force'] else 'false'}",
            f"ramp_start_force:={config['ramp_start_force']}",
            f"ramp_max_force:={config['ramp_max_force']}",
            f"force_ramp_rate:={config['force_ramp_rate']}",
            f"max_dZ:={config['max_dZ']}",
            f"orientation_mode:={config['orientation_mode']}",
            "enable_thz_orientation:="
            f"{'true' if config['enable_thz_orientation'] else 'false'}",
        ])
        return launch_file

    def _connect_force_controller_client(self):
        self.dyn_reconf_force_client = Client('/force_controller', timeout=5)
        descriptions = self.dyn_reconf_force_client.get_parameter_descriptions(
            timeout=2
        )
        self.force_controller_parameter_names = {
            item['name'] for item in (descriptions or [])
        }

    def update_force_controller_config(self, *_args):
        process = self.processes.get('force_controller')
        if (
            process is None
            or not process.is_alive()
            or self.dyn_reconf_force_client is None
        ):
            return
        config = self._force_controller_configuration()
        if self.force_controller_parameter_names:
            unsupported = set(config) - self.force_controller_parameter_names
            config = {
                name: value
                for name, value in config.items()
                if name in self.force_controller_parameter_names
            }
            if unsupported:
                rospy.logwarn_throttle(
                    10,
                    "Force controller build does not expose: %s. "
                    "Rebuild picobot_control to enable these controls.",
                    ", ".join(sorted(unsupported)),
                )
        if not config:
            return
        self.dyn_reconf_force = config.get(
            'desired_force',
            self.dyn_reconf_force_spinbox.value(),
        )
        try:
            result = self.dyn_reconf_force_client.update_configuration(config)
        except DynamicReconfigureParameterException as exc:
            self.status_label.setText("Force update rejected: rebuild control package")
            set_label_color(self.status_label, 'red')
            rospy.logerr("Force controller update rejected: %s", exc)
            return
        rospy.loginfo(
            "Force controller updated: desired_force=%.3f N",
            result.get('desired_force', self.dyn_reconf_force),
        )

    def _set_force_control_instructions(self):
        self.force_control_help.setText(
            "1. Enable Get Force and Bias Force while stationary. "
            "2. Set target force, ramp and speed. 3. Enable Force Controller. "
            "Choose orientation mode before or during control."
        )

    # def toggle_force_oreint_controller(self, state):
    #     if 'wrench' not in self.processes or not self.processes['wrench'].is_alive():
    #         self.status_label.setText("Cannot move: Get Force is OFF")
    #         set_label_color(self.status_label, 'red')
    #         return
    #     if 'force_controller' in self.processes and self.processes['force_controller'].is_alive():
    #         self.status_label.setText("Cannot apply: Force controller is ON")
    #         set_label_color(self.status_label, 'red')
    #         return
            
    #     if state == 2:
    #         self.toggle_process(state, 'contact_force_controller', LAUNCH_FILES['contact_force_controller'])
    #         self.dyn_reconf_force_client = Client('contact_force_controller', timeout=5) # node name
    #         self.dyn_reconf_force = self.dyn_reconf_force_spinbox.value()
    #         self.dyn_reconf_force_client.update_configuration({'desired_force': self.dyn_reconf_force})

    #         # self.timeout_duration = self.force_timeout_spinbox.value()
    #         # self.progress_bar.setRange(0, self.timeout_duration)
    #         # self.force_controller_timer.start(self.timeout_duration*1000)
    #         # self.force_controller_timer.start(1000)  # Start a timer to update progress bar
    #         if 'record_thz' not in self.processes:
    #             self.status_label.setText("Force Controller running")
    #             set_label_color(self.status_label, 'green')
    #         else:
    #             self.status_label.setText("Force Cont. ON + THz recording")
    #             set_label_color(self.status_label, 'green')
                
    #     else:
    #         # self.force_controller_timer.stop()
    #         # self.elapsed_time = QTime(0, 0, 0)
    #         # self.progress_bar.setValue(0)
    #         self.reset_main_label()
    #         if 'contact_force_controller' in self.processes:
    #             self.processes['contact_force_controller'].terminate()
    #             self.processes['contact_force_controller'].join()
    #             del self.processes['contact_force_controller']


    def _publish_anchor_now(self):
        # 立刻发布一次 anchor（latch=True，后启动的节点也能收到最后一条）
        msg = RosTimeMsg()
        msg.data = rospy.Time.now()
        self.pub_recording_start.publish(msg)
        rospy.loginfo("GUI published /recording_start anchor: %.9f", msg.data.to_sec())
        return msg.data


    def toggle_record_THz(self, state):
        # -------- START --------
        if state == 2:
            file_name = self.file_name_input.text().strip()
            if not file_name:
                self.status_label.setText("File name is empty!")
                set_label_color(self.status_label, 'red')
                self.switch_record_THz.setChecked(False)
                return

            # 生成本次录制的唯一 base name（作为所有文件名统一前缀）
            self.time_now = (datetime.date.today().isoformat() +
                            datetime.datetime.now().strftime("-%H_%M_%S"))
            self.record_base_name = file_name + self.time_now

            # 设置 launch 参数
            time_len = self.force_timeout_spinbox.value()
            LAUNCH_FILES['record_thz'][1] = "file:=" + self.record_base_name
            LAUNCH_FILES['record_thz'][2] = "time:=" + str(time_len)

            LAUNCH_FILES['record_bag'][1] = "file:=" + self.record_base_name

            # 关键：先发 anchor，再启动节点（并且 anchor 是 latch）
            self.status_label.setText("Publishing start anchor...")
            set_label_color(self.status_label, 'green')
            self._publish_anchor_now()

            # 启动 bag + thz
            self.toggle_process(2, 'record_bag', LAUNCH_FILES['record_bag'])
            self.toggle_process(2, 'record_thz', LAUNCH_FILES['record_thz'])

            self.status_label.setText("THz recording ON")
            set_label_color(self.status_label, 'green')
            return

        # -------- STOP --------
        base = getattr(self, "record_base_name", None)
        if not base:
            # 没有 base 说明其实没成功开始过（或被异常打断过）
            self.status_label.setText("Stop ignored: recording not started")
            set_label_color(self.status_label, 'red')
            return

        # 先停 thz 再停 bag
        self.toggle_process(0, 'record_thz', LAUNCH_FILES['record_thz'])
        time.sleep(0.5)
        self.toggle_process(0, 'record_bag', LAUNCH_FILES['record_bag'])

        # 尝试保存 npz（如果 txt 不齐全就给出明确提示）
        try:
            paths = self._thz_txt_paths(base)
            missing = [k for k, p in paths.items() if (not os.path.exists(p)) or os.path.getsize(p) == 0]
            if missing:
                self.status_label.setText(f"NPZ failed: missing/empty {missing}")
                set_label_color(self.status_label, 'red')
            else:
                self.save_to_npz(base)
                self.status_label.setText("THz npz saved")
                set_label_color(self.status_label, 'green')
        except Exception as e:
            self.status_label.setText(f"THz npz failed: {e}")
            set_label_color(self.status_label, 'red')

        # 最后清掉状态
        self.record_base_name = None


    def save_to_npz(self, name):
        import ast
        import numpy as np
        import os

        home = os.path.expanduser("~")
        npz_dir = os.path.join(home, "Recordings", "npz")
        os.makedirs(npz_dir, exist_ok=True)
        npz_path = os.path.join(npz_dir, f"{name}.npz")

        force_txt = os.path.join(home, "Recordings", "Force", f"Force_{name}.txt")
        pos_txt   = os.path.join(home, "Recordings", "Position", f"Position_{name}.txt")
        pulse_txt = os.path.join(home, "Recordings", "Pulse", f"Pulse_{name}.txt")
        time_txt  = os.path.join(home, "Recordings", "Time", f"Time_{name}.txt")

        # 1) 读取 force/pos/time：你现在 thz_ros 写的是两列 [t_ros_sec, value]
        force_arr = np.loadtxt(force_txt)
        pos_arr   = np.loadtxt(pos_txt)
        time_arr  = np.loadtxt(time_txt)

        if force_arr.ndim == 1:
            force_arr = force_arr.reshape(1, -1)
        if pos_arr.ndim == 1:
            pos_arr = pos_arr.reshape(1, -1)
        if time_arr.ndim == 1:
            time_arr = time_arr.reshape(1, -1)

        # 兼容：如果 time.txt 是两列 [t_ros_sec, t_rel]，优先用它当主时间轴
        if time_arr.shape[1] >= 2:
            t_ros_sec = time_arr[:, 0].astype(float)
            t_rel     = time_arr[:, 1].astype(float)
        else:
            # 如果 time.txt 只有一列（不推荐），当作 t_rel，没有 t_ros_sec 就用 force 的时间兜底
            t_rel = time_arr[:, 0].astype(float)
            if force_arr.shape[1] >= 2:
                t_ros_sec = force_arr[:, 0].astype(float)
            else:
                raise RuntimeError("Time.txt 没有 t_ros_sec，Force.txt 也没有时间列，无法生成 npz")

        # force
        if force_arr.shape[1] >= 2:
            thz_force_t = force_arr[:, 0].astype(float)
            thz_force   = force_arr[:, 1].astype(float)
        else:
            # 只有 value：用 time 的 t_ros_sec
            thz_force_t = t_ros_sec.copy()
            thz_force   = force_arr[:, 0].astype(float)

        # position
        if pos_arr.shape[1] >= 2:
            thz_position_t = pos_arr[:, 0].astype(float)
            thz_position   = pos_arr[:, 1].astype(float)
        else:
            thz_position_t = t_ros_sec.copy()
            thz_position   = pos_arr[:, 0].astype(float)

        # 2) 解析 pulse：兼容两种格式
        # A) 第一行 time_axis，后续每行: "t_ros_sec [list]"
        # B) 第一行 time_axis，后续每行: "[list]"（无时间戳）
        with open(pulse_txt, "r") as f:
            lines = [ln.strip() for ln in f.readlines() if ln.strip()]

        if len(lines) == 0:
            raise RuntimeError("Pulse.txt 为空")

        # --- time_axis ---
        first = lines[0]
        if first.startswith("#") and "time_axis" in first and "=" in first:
            first = first.split("=", 1)[1].strip()

        time_axis = None
        start_idx = 0
        try:
            time_axis = np.array(ast.literal_eval(first), dtype=float)
            start_idx = 1
        except Exception:
            # 第一行不是 time_axis，也允许
            time_axis = np.array([], dtype=float)
            start_idx = 0

        # --- pulses ---
        pulse_t = []
        pulse_list = []
        bad_count = 0

        for i, ln in enumerate(lines[start_idx:], start=start_idx + 1):
            try:
                # 优先尝试: "t [list]"
                # 判断方法：行里有空格，且空格后面包含 '['
                if " " in ln and "[" in ln:
                    t_str, data_str = ln.split(" ", 1)
                    # 如果 t_str 真的是时间戳数字，就走带时间戳解析
                    t_val = float(t_str)
                    arr = np.array(ast.literal_eval(data_str.strip()), dtype=float)
                    pulse_t.append(t_val)
                    pulse_list.append(arr)
                else:
                    # 否则按纯 list 解析
                    arr = np.array(ast.literal_eval(ln), dtype=float)
                    pulse_list.append(arr)
            except Exception:
                bad_count += 1
                print(f"[save_to_npz] Pulse parse failed at line {i}: {ln[:160]} ...")

        if len(pulse_list) == 0:
            raise RuntimeError("Pulse.txt 没解析到任何 pulse 数据（可能整文件格式不对或有坏行）")

        thz_pulse = np.vstack(pulse_list)

        # 3) 给 pulse 配时间轴
        # 如果 pulse_t 成功解析（带时间戳格式），就用 pulse_t
        # 否则用 Time.txt 的 t_ros_sec
        if len(pulse_t) > 0:
            thz_pulse_t = np.array(pulse_t, dtype=float)
        else:
            thz_pulse_t = t_ros_sec.copy()

        # 4) 长度对齐：截断到最小长度，保证一一对应
        n = min(thz_pulse.shape[0], len(thz_pulse_t), len(t_ros_sec), len(t_rel))
        thz_pulse = thz_pulse[:n, :]
        thz_pulse_t = thz_pulse_t[:n]
        t_ros_sec = t_ros_sec[:n]
        t_rel = t_rel[:n]

        # 可选：如果你希望强制 thz_pulse_t 必须等于 t_ros_sec（用于对齐 bag）
        # 那就直接覆盖：
        # thz_pulse_t = t_ros_sec.copy()

        # 4) 保存 npz（thz-only）
        np.savez(
            npz_path,
            record_name=name,

            thz_force=thz_force,
            thz_force_t=thz_force_t,

            thz_position=thz_position,
            thz_position_t=thz_position_t,

            thz_pulse=thz_pulse,
            thz_pulse_t=thz_pulse_t,

            thz_time_axis=time_axis,

            t_ros_sec=t_ros_sec,
            t_rel=t_rel,

            pulse_bad_lines=int(bad_count),
        )

        print("Saved thz npz:", npz_path)


    def merge_bag_thz_npz(self, base_name):
        home = os.path.expanduser("~")
        bag_path = os.path.join(home, "Recordings", "bags", f"{base_name}.bag")
        out_npz  = os.path.join(home, "Recordings", "npz", f"{base_name}_merged.npz")

        script = os.path.join(home, "picobotsuite_ws", "src", "picobot_control", "scripts", "merge_bag_thz_to_npz.py")
        # 或者用 rospack 找路径也行，但 subprocess 直接给绝对路径最稳

        try:
            subprocess.check_call(["python3", script, base_name, bag_path, out_npz, "0.10"])
            print("Merged npz generated:", out_npz)
        except Exception as e:
            print("ERROR in merge_bag_thz_npz:", e)



    def toggle_send_pose(self, state):
        if 'robot_motion' not in self.processes or not self.processes['robot_motion'].is_alive():
            self.status_label.setText("Cannot move: Robot Motion is OFF")
            set_label_color(self.status_label, 'red')
            return
        self.toggle_process(state, 'send_pose', LAUNCH_FILES['send_pose'])
        # self.switch_send_pose.setChecked(False)

    def toggle_plot_force(self, state):
        if state == 2:
            self.plot_run=True
        else:
            self.plot_run=False



    def _sanitize_filename(self, s: str) -> str:
        s = (s or "").strip()
        # 只保留字母数字下划线中划线，避免空格/奇怪字符造成路径问题
        s = re.sub(r"[^0-9A-Za-z_\-]", "_", s)
        return s

    def _build_record_name(self) -> str:
        base = self._sanitize_filename(self.file_name_input.text())
        if not base:
            base = "record"
        self.time_now = (datetime.date.today().isoformat() + datetime.datetime.now().strftime("-%H_%M_%S"))
        return base + self.time_now




            
    def record_bag_b(self, state, base_name_override=None):
        if state == 2:
            if 'record_bag' in self.processes and self.processes['record_bag'].is_alive():
                print("record_bag already running, skip start")
                return
            file_name = base_name_override if base_name_override else self.file_name_input.text().strip()
            LAUNCH_FILES['record_bag'][1] = "file:=" + file_name
        self.toggle_process(state, 'record_bag', LAUNCH_FILES['record_bag'])

        

    def read_bag_b(self):
        file_name = self.file_name_input.text()
        LAUNCH_FILES['read_bag'][1] = "file:=" + file_name
        self.toggle_process(2, 'read_bag', LAUNCH_FILES['read_bag'])

    def bias_force_b(self):
        call_bias_wrench_service(True)

    def update_force_value(self, msg):
        if msg is None:
            self.status_label.setText("Force N/A | Check Robot Status")
            set_label_color(self.status_label, 'red')
            return
        self.force_value_label.setText(f"Force in Z:   {np.round(msg.wrench.force.z, 3)} N")
        if self.plot_run:
            self.force_data.append(msg.wrench.force.z)
            # Keep only the most recent max_points in the buffer
            if len(self.force_data) > self.max_points:
                self.force_data = self.force_data[-self.max_points:]
            self.update_force_plot()
        else:
            self.force_data = []
            self.update_force_plot()
            pass

    def update_force_plot(self):
        self.force_plot_curve.setData(self.force_data)

    def update_current_pose_value(self, msg):
        self.current_pose_label.setText(f"Current Pose: X: {np.round(msg.transform.translation.x,3)},  Y: {np.round(msg.transform.translation.y,3)},  Z: {np.round(msg.transform.translation.z,3)}")
    
    def on_force_controller_timeout(self):
        current_value = self.progress_bar.value()
        if current_value < self.timeout_duration:
            self.progress_bar.setValue(current_value + 1)
            self.elapsed_time = self.elapsed_time.addSecs(1)
            self.clock_label.setText(self.elapsed_time.toString("hh:mm:ss"))
        else:
            self.force_controller_timer.stop()
            # self.toggle_record_THz(0)  # Turn off the record THz
            # self.switch_record_THz.setChecked(False)
            # self.toggle_force_controller(0)  # Turn off the force controller
            # self.switch_force_controller.setChecked(False)
            # self.go_home()  # Send the robot to home pose
    
    def update_status(self):
        self.gui_elapsed_time = self.gui_elapsed_time.addSecs(1)
        self.main_clock_label.setText(self.gui_elapsed_time.toString("hh:mm:ss"))
        set_label_color(self.main_clock_label, 'green')
        if self.gui_elapsed_time > QTime(0, 45, 0):
            self.status_label.setText("REBOOT ROBOT!!")
            set_label_color(self.status_label, 'red')
            set_label_color(self.main_clock_label, 'red')
        while not self.status_queue.empty():
            try:
                launch_file, status = self.status_queue.get_nowait()
                print(f"Launch file {launch_file} has {status}")
            except Exception as e:
                print(f"Error retrieving status: {e}")

    def reset_main_label(self):
        # self.status_label.setText("Ready")
        set_label_color(self.status_label, 'black')


    def toggle_process(self, state, name, launch_file):
        print("robot_run connections:", self.pub_home_pose.get_num_connections())
        if state == 2:
            process = RosLaunchProcess(self.uuid, PACKAGE_NAME, launch_file, self.status_queue)
            process.start()
            self.processes[name] = process
        else:
            if name in self.processes:
                self.processes[name].terminate()
                self.processes[name].join()
                del self.processes[name]
