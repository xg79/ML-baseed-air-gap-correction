from PyQt6.QtWidgets import (
    QMessageBox,
    QHBoxLayout,
    QVBoxLayout,
    QButtonGroup,
    QCheckBox,
    QLabel,
    QLineEdit,
    QFileDialog,
    QPushButton,
    QSizePolicy,
    QSlider,
    QWidget,
)
from PyQt6.uic import loadUi
from PyQt6.QtCore import (
    Qt,
    QTimer,
    QTime,
    QThread,
    pyqtSignal,
    QPropertyAnimation,
    QEasingCurve,
    QPoint,
)
import logging
import subprocess
from functools import partial
from picocoms.core.data_input import input
from picocoms.utils.singleton import tarpManagerSingleton, configSingleton
from pathlib import Path
from datetime import datetime
from picocoms.config.settings import Settings
from picocoms.core.measurement_control.progress import ProgressBar
from picocoms.gui.widgets import figure, camera
from picocoms.gui.dialogs.loading_dialog import LoadingDialog
from picocoms.utils.paths import BASE, PARENT_PATH
from picocoms.utils.append import (
    thread_safe_append_bottom,
    append_bottom,
)
from picocoms.io.exporters import save
from picocoms.core.data_input import mode_select
from picocoms.utils.mode_manager import ModeManager
from picocoms.utils.move_widget import MoveWidget
from picocoms.core.robotics.robot_cam_state import RobotCamState
from picocoms.core.robotics.robot_setup import RobotMotion
from picocoms.gui.eventfilters import filters
from picocoms.utils.movable_window import MovableWindow
from picocoms.utils.noop import (
    NullQThread,
    NullRobotCamState,
    NullRobotMotion,
    NullTarp,
)
from picocoms.utils.dataclass import (
    FigureCreationContents,
    FigureRenderingComponents,
    CachedFigure,
    States,
    FigureWidgets,
    CachedFigures,
)


class MainWindow(MovableWindow):
    main_window_file = BASE / "gui" / "ui" / "test_mainwindow.ui"
    getStageSettings = pyqtSignal()
    getProgressTimer = pyqtSignal()
    runMeasurement = pyqtSignal(str, dict)
    removeStopFlag = pyqtSignal()
    plotResults = pyqtSignal()
    requestSettings = pyqtSignal()
    saveReady = pyqtSignal()
    configReload = pyqtSignal()
    resultsCollected = pyqtSignal()
    startedMeasurement = pyqtSignal()

    def __init__(self, dev_mode=False, *args, **kwargs):
        self._logger = logging.getLogger("picocoms.gui.main_window")
        self._logger.info("MainWindow.__init__ starting")
        self.dev_mode = dev_mode
        print("dev mode is", self.dev_mode)
        try:
            super(MainWindow, self).__init__()
            self._logger.info("Super init completed")

            # ----- Load UI from file -----
            self._logger.info(f"Loading UI from: {self.main_window_file}")
            loadUi(self.main_window_file, self)
            self._logger.info("UI loaded successfully")

            # ----- Control window size -----
            self._logger.info("Setting up window controls")
            self._draggable_widgets = [self.header, self.blank_space]
            self.centralwidget.setMouseTracking(True)
            self.window_toggle.clicked.connect(self.window_fullscreen)
            self.window_toggle_2.clicked.connect(self.window_fullscreen)
            self.minimise.clicked.connect(self.showMinimized)
            self.minimise_2.clicked.connect(self.showMinimized)
            self.exit_button.clicked.connect(self.close)
            self.exit_button_2.clicked.connect(self.close)
            self._logger.info("Window controls setup complete")

            # ----- Record elapsed time -----
            self._logger.info("Setting up timer")
            timer = QTimer(self)
            self.start_time = QTime.currentTime()
            timer.timeout.connect(self._time_gui)
            timer.start(1000)
            self._logger.info("Timer setup complete")

            # ----------------------------------------------------------------------
            # Config setup
            # ----------------------------------------------------------------------
            # ----- Read defaults form config -----
            self._logger.info("Setting up config")
            self.config = configSingleton.get_instance()
            self.configReload.connect(self._on_config_reload)
            self.THz_defaults = {
                "time_point": lambda: self.config.gui.thz.point_default.point_time,
                "time_image": lambda: self.config.gui.thz.image_default.point_time,
                "xmin": lambda: self.config.gui.thz.image_default.xmin,
                "xmax": lambda: self.config.gui.thz.image_default.xmax,
                "ymin": lambda: self.config.gui.thz.image_default.ymin,
                "ymax": lambda: self.config.gui.thz.image_default.ymax,
                "dy": lambda: self.config.gui.thz.image_default.dy,
                "force": lambda: self.config.ros.force,
            }

            self.save_default = {
                "folder": lambda: self._get_folder_name(),
                "file": lambda: self.file.text(),
            }
            self.save_info = {
                "folder": self.config.gui.paths.results,
                "file": "",
            }
            self._logger.info("Config setup complete")

            # ----------------------------------------------------------------------
            # Variable definition
            # ----------------------------------------------------------------------
            # ----- Define variables -----
            self._logger.info("Defining variables")
            self.measurement_vals = {
                "time_point": None,
                "time_image": None,
                "xmin": None,
                "xmax": None,
                "ymin": None,
                "ymax": None,
                "dy": None,
                "force": None,
            }
            self.measurement_results = {
                "time": None,
                "point_wfs": None,
                "coords": None,
                "wfs": None,
                "ref_start": None,
                "z": None,
                "F": None,
                "robot_time": None,
                "aborted": None,
                "comments": None,
            }
            self.progress_bars = {
                "point": self.point_progress,
                "image": self.image_progress,
            }
            self.text_outputs = {
                "tarp_output": self.tarp_log,
                "kuka_output": self.connection_output,
                "main_output": self.system_output,
            }

            self.default_coords = None
            self.valid_inputs = False
            self.progress_thread = None

            self.save_path = Path(self.config.gui.paths.results)
            self.save_time = None

            self.start_page_index = 0

            self.tarp_server_connected = False
            self.kuka_launched = False
            self.camera_launched = False
            self.stage_connected = False
            self.fri_recorder_process = None

            # ----------------------------------------------------------------------
            # TARP setup
            # ----------------------------------------------------------------------
            self.tarp = NullTarp(logger=self._logger)
            self.tarp_thread = NullQThread(logger=self._logger)
            if not self.dev_mode:
                try:
                    # ----- Connect to TARP PC in other thread -----
                    self.tarp = tarpManagerSingleton.get_instance()
                    self.tarp_thread = QThread()
                    self.tarp.moveToThread(self.tarp_thread)

                    self._logger.debug("Starting TARP thread")
                    self.tarp_thread.start()
                    # self.tarp = real_tarp

                except Exception as e:
                    self._logger.exception(f"TARP setup failed — using NullTarp: {e}")
            # ----- Server connection buttons -----
            self.tarp_thread.started.connect(partial(self.tarp.connect_to_server))
            self.tarp.textOutput.connect(self.append_text)
            self.connect_tarp.clicked.connect(partial(self.tarp.connect_to_server))
            self.connect_tarp.clicked.connect(
                partial(self.disable_button, self.connect_tarp)
            )
            self.tarp.serverConnectionFailed.connect(
                partial(self.enable_button, self.connect_tarp)
            )
            self.tarp.serverConnected.connect(
                partial(self.connection_button_sucess, self.connect_tarp)
            )

            self.tarp.serverConnected.connect(self._tarp_connected)
            # ----- Stage connection buttons -----
            self.tarp.serverConnected.connect(self.tarp.get_settings)
            # self.stage_connect.clicked.connect(self.tarp.get_settings)

            # self.stage_connect.clicked.connect(
            #     partial(self.disable_button, self.stage_connect)
            # )
            # self.tarp.stageConnectionFailed.connect(
            #     partial(self.enable_button, self.stage_connect)
            # )
            # self.tarp.stageConnected.connect(
            #     partial(self.connection_button_sucess, self.stage_connect)
            # )
            self.tarp.stageConnected.connect(self._tarp_stage_connected)
            # ----- Additional TARP wiring -----
            self.tarp.measurementFinished.connect(self.measurement_finished)
            self.tarp.measurementState.connect(self.measurement_status)
            self.tarp.imageFinished.connect(self.get_data)
            self.tarp.refFinished.connect(self.get_ref)
            self.tarp.pointFinished.connect(self.get_point)
            self.tarp.thzConnection.connect(self.get_time)
            self.tarp.thzConnection.connect(self._thz_connected)
            self.tarp.stageConnection.connect(self._stage_connected)
            self.tarp.stageDisconnected.connect(self._stage_disconnected)
            self.tarp.measurementStartTime.connect(self.initiate_save)

            self.removeStopFlag.connect(self.tarp.remove_stop_flag)
            self.runMeasurement.connect(self.tarp.run_measurement)

            # ----------------------------------------------------------------------
            # KUKA/Camera setup
            # ----------------------------------------------------------------------
            self.robot_cam_state = NullRobotCamState(logger=self._logger)
            self.robot_cam_state_thread = NullQThread(logger=self._logger)
            if not self.dev_mode:
                try:
                    print("NOT DEV MODE")
                    # ----- Connect to TARP PC in other thread -----
                    self.robot_cam_state = RobotCamState()
                    self.robot_cam_state_thread = QThread()
                    self.robot_cam_state.moveToThread(self.robot_cam_state_thread)
                    self._logger.debug("Starting robot_cam_state thread")
                    self.robot_cam_state_thread.start()
                    # self.robot_cam_state = real_robot_cam_state

                except Exception as e:
                    self._logger.exception(
                        f"RobotCamState setup failed — using NullRobotCamState: {e}"
                    )

            # ----- KUKA connection buttons -----
            # using distinct buttons here (legacy)
            self.robot_cam_state.textOutput.connect(self.append_text)
            self.launch_kuka.clicked.connect(self.robot_cam_state.launch_robot)
            self.launch_kuka.clicked.connect(
                partial(self.disable_button, self.launch_kuka)
            )
            self.robot_cam_state.robotTimeout.connect(
                partial(self.enable_button, self.launch_kuka)
            )
            self.robot_cam_state.robotConnected.connect(
                partial(self.connection_button_sucess, self.launch_kuka)
            )
            self.robot_cam_state.robotConnected.connect(self._kuka_connected)
            self.robot_cam_state.robotConnected.connect(
                self.kuka_camera_independant_sucess
            )
            # ----- KUKA disconnection buttons -----
            self.stop_kuka.clicked.connect(self.robot_cam_state.stop_robot)
            self.stop_kuka.clicked.connect(partial(self.disable_button, self.stop_kuka))
            self.robot_cam_state.robotDTimeout.connect(
                partial(self.enable_button, self.stop_kuka)
            )
            self.robot_cam_state.robotDisconnected.connect(
                partial(self.disconnection_button_sucess, self.stop_kuka)
            )
            self.robot_cam_state.robotDisconnected.connect(self._kuka_disconnected)

            # ----- Camera connection buttons -----
            self.launch_camera.setEnabled(
                self.config.gui.start_stop.kuka_camera_independant
            )

            self.launch_camera.clicked.connect(self.robot_cam_state.launch_cam)
            self.launch_camera.clicked.connect(
                partial(self.disable_button, self.launch_camera)
            )
            self.robot_cam_state.cameraTimeout.connect(
                partial(self.enable_button, self.launch_camera)
            )
            self.robot_cam_state.cameraConnected.connect(
                partial(self.connection_button_sucess, self.launch_camera)
            )
            self.robot_cam_state.cameraConnected.connect(self._camera_connected)
            # ----- Camera disconnection buttons -----
            self.stop_camera.clicked.connect(self.robot_cam_state.cam_stop)
            self.stop_camera.clicked.connect(
                partial(self.disable_button, self.stop_camera)
            )
            self.robot_cam_state.cameraDTimeout.connect(
                partial(self.enable_button, self.stop_camera)
            )
            self.robot_cam_state.cameraDisconnected.connect(
                partial(self.disconnection_button_sucess, self.stop_camera)
            )
            self.robot_cam_state.cameraDisconnected.connect(self._camera_disconnected)

            self.robot_cam_state.cameraTimeout.connect(
                partial(self.enable_button, self.launch_camera)
            )
            self.robot_cam_state.cameraConnected.connect(
                partial(self.connection_button_sucess, self.launch_camera)
            )
            self.robot_cam_state.cameraConnected.connect(self._camera_connected)

            self.robot_cam_state.ros_setup.connect(self.connect_operations_server)

            self.resultsCollected.connect(self.save_results)

            # Group "Point" and "Image" buttons
            self.mode_group = QButtonGroup(self)
            self.mode_group.addButton(self.point, 1)
            self.mode_group.addButton(self.image, 2)
            self.mode_group.setExclusive(True)

            # Build all widgets
            # self.plot_widget =
            # self.kuka_widget =
            self.mode_widget = mode_select.ThzModeSelect(
                imaging_button=self.image,
                point_button=self.point,
                text_output=self.system_output,
                parent=self,
            )

            self.thz_input = input.Inputs(
                folder=self.folder,
                file=self.file,
                time_point=self.time_point,
                time_image=self.time_image,
                xmin=self.xmin,
                xmax=self.xmax,
                ymin=self.ymin,
                ymax=self.ymax,
                dy=self.dy,
                force=self.force,
                text_output=self.system_output,
                defaults=self.THz_defaults,
                paths=self.save_default,
                parent=self,
            )

            self.mode_manager = ModeManager(self.system_output, self.display_screen)
            # self.robotPointThing =
            # self.robotSimThing =

            # ----- Image buttons -----
            self.image_hover.clicked.connect(self.hover)
            self.image_new_measurement.clicked.connect(self.reset_to_main_display)
            self.image_view_results.clicked.connect(self.mode_manager.to_results_page)
            self.image_next_measurement.clicked.connect(self.reset_to_main_display)
            self.abort_image.clicked.connect(self.stop_measurement)

            # ----- Point buttons -----
            self.point_hover.clicked.connect(self.hover)
            self.point_new_measurement.clicked.connect(self.reset_to_main_display)
            self.point_view_results.clicked.connect(self.mode_manager.to_results_page)
            self.point_next_measurement.clicked.connect(self.reset_to_main_display)
            self.abort_point.clicked.connect(self.stop_measurement)

            self.aborted = False

            self.saved_name = ""

            # ----- Connect endoscope -----
            """
            Attemped to put into a new Thread
            Currently Untested:
                    This does not work, cannot put a widget into another thread
                    try moving the code in the camera class into a thread
            """
            self.endo_widgets = {
                None: self.endo_feed,
                "point": self.endo_feed_point,
                "image": self.endo_feed_image,
            }
            self.endo_stream = camera.CameraWidget()
            print("endo stream is", self.endo_stream._worker._running)
            self.endo_stream.cameraConnected.connect(self.connect_endo)

            self.mode_widget.modeChanged.connect(self.control_parameter_widget)
            self.mode_widget.modeChanged.connect(self.change_mode)
            self.thz_input.valueChanged.connect(self.on_thz_input)
            self.file_name = None
            self.thz_input.fileName.connect(self.on_file_name)
            self._setup_force_controls()

            self.movement_canvas = figure.PyQtGraphPlotWidget(parent=self)
            self.progress_plot_layout = QVBoxLayout(self.progress_plot)
            self.progress_plot_layout.addWidget(self.movement_canvas)

            self.tarp.coordGrid.connect(self.movement_canvas.plot_path)
            self.tarp.nodeNumber.connect(self.movement_canvas.update_plot)

            self.image_scroll_area.setHorizontalScrollBarPolicy(
                Qt.ScrollBarPolicy.ScrollBarAlwaysOff
            )
            self.image_scroll_area.setVerticalScrollBarPolicy(
                Qt.ScrollBarPolicy.ScrollBarAsNeeded
            )
            self.point_scroll_area.setHorizontalScrollBarPolicy(
                Qt.ScrollBarPolicy.ScrollBarAlwaysOff
            )
            self.point_scroll_area.setVerticalScrollBarPolicy(
                Qt.ScrollBarPolicy.ScrollBarAsNeeded
            )

            self.settings.clicked.connect(self.open_settings_dialog)

            self.figure_creation_contents: FigureCreationContents = {
                "image": {
                    "contour": FigureWidgets(
                        self.image_p2p,
                        self.image_p2p_edit_widget,
                        self.image_p2p_edit_button,
                    ),
                    "coordinates": FigureWidgets(
                        self.image_path,
                        self.image_path_edit_widget,
                        self.image_path_edit_button,
                    ),
                    "occlusion": FigureWidgets(
                        self.image_point_occlusion,
                        self.image_point_edit_widget,
                        self.image_point_edit_button,
                    ),
                    "force": FigureWidgets(
                        self.image_force,
                        self.image_force_edit_widget,
                        self.image_force_edit_button,
                    ),
                    "z": FigureWidgets(
                        self.image_z,
                        self.image_z_edit_widget,
                        self.image_z_edit_button,
                    ),
                },
                "point": {
                    "occlusion": FigureWidgets(
                        self.point_point_occlusion,
                        self.point_point_edit_widget,
                        self.point_point_edit_button,
                    ),
                    "force": FigureWidgets(
                        self.point_force,
                        self.point_force_edit_widget,
                        self.point_force_edit_button,
                    ),
                    "z": FigureWidgets(
                        self.point_z,
                        self.point_z_edit_widget,
                        self.point_z_edit_button,
                    ),
                },
            }
            self.figure_rendering_components: FigureRenderingComponents = {
                "image": {
                    "viewport": self.image_scroll_area.viewport(),
                    "button": self.image_next_measurement,
                },
                "point": {
                    "viewport": self.point_scroll_area.viewport(),
                    "button": self.point_next_measurement,
                },
            }
            self._plot_method_by_name = {
                "contour": lambda w: w.plot_contour,
                "coordinates": lambda w: w.plot_coord_path,
                "occlusion": lambda w: w.plot_point_occlusion,
                "force": lambda w: w.plot_force,
                "z": lambda w: w.plot_z,
            }

            self.cached_figures: CachedFigures = {}
            self._store_figures()
            self.mode_manager.cache_results_page.connect(self.cache_results_page)

            self.plotResults.connect(self.plot_results)

            self.thz_input.invalidEntry.connect(self.on_error)

            self.parameterInput.hide()

            self.folder_button.clicked.connect(self.set_directory)

            self.coordinates = None

            self.runtime_value.setFocusPolicy(Qt.FocusPolicy.NoFocus)
            self.force_out_value.setFocusPolicy(Qt.FocusPolicy.NoFocus)
            self.zPosition_value.setFocusPolicy(Qt.FocusPolicy.NoFocus)
            self.system_output.setFocusPolicy(Qt.FocusPolicy.NoFocus)

            self.prev = None

            # self.double_click_filer = filters.doubleClick(double_click_interval=180)
            # self.double_click_filer.doubleClicked.connect(self._double_clicked)
            self.single_click_filer = filters.singleClick()
            self.single_click_filer.Pressed.connect(self._on_detection)
            # self.bias_force.installEventFilter(self.double_click_filer)
            self.pose_estimation.installEventFilter(self.single_click_filer)

            # self.debug_filter = filters.DebugFilter()
            # self.bias_force.installEventFilter(self.debug_filter)

            self.display_results.clicked.connect(self._send_home)

            self.thz_connection.clicked.connect(self.tarp.connect_thz)
            self.stage_connection.clicked.connect(self.tarp.reconnect_stage)

            self.robot_control = None
            self.robot_control_thread = None

            self.settings_dialog = None

            self.states = States

            self.double_clicked_bias = False
            self.bias_timer = QTimer()

            # self.force_control.setEnabled(False)

            # ----- Show GUI -----
            self._logger.info("Showing main window (initial show)")
            print("showing main window")
            # self.show()

            # ----- Show loading screen while initializing layouts -----
            self._logger.info("Showing loading screen")
            self._show_loading_dialog()
            self._logger.info("MainWindow.__init__ completed successfully")

        except Exception as e:
            self._logger.error(f"Error in MainWindow.__init__: {e}", exc_info=True)
            raise

    def check_button(self, button: QPushButton):
        button.setChecked(True)

    def uncheck_button(self, button: QPushButton):
        button.setChecked(False)

    def _thz_connected(self, emitted_object):
        if emitted_object:
            print("EMITTED OBJECT IS", len(emitted_object))
        if emitted_object:
            self.check_button(self.thz_connection)
            self.thz_connection.setEnabled(False)
        else:
            self.uncheck_button(self.thz_connection)
            self.thz_connection.setEnabled(True)

    def _stage_connected(self):
        self.check_button(self.stage_connection)
        self.stage_connection.setEnabled(False)

    def _stage_disconnected(self):
        self.uncheck_button(self.stage_connection)
        self.stage_connection.setEnabled(True)

    def append_text(self, textbox_name: str, text: str):
        textbox = self.text_outputs.get(textbox_name)
        if textbox is not None:
            thread_safe_append_bottom(textbox, text)

    def connect_operations_server(self):
        # ----------------------------------------------------------------------
        # PicoBot motion setup
        # ----------------------------------------------------------------------
        self.robot_control = NullRobotMotion(logger=self._logger)
        self.robot_control_thread = NullQThread(logger=self._logger)
        if not self.dev_mode:
            try:
                # using checkable buttons here (legacy)
                print("IN TRY: 1")

                self.robot_control = RobotMotion()
                print("IN TRY: 2")

                self.robot_control_thread = QThread()
                self.robot_control.moveToThread(self.robot_control_thread)
                print("IN TRY: 3")

                self._logger.debug("Starting robot_control thread")
                self.robot_control_thread.start()
                print("IN TRY: 4")

            except Exception as e:
                self._logger.exception(
                    f"RobotMotion setup failed — using NullRobotMotion: {e}"
                )

        self.robot_control.textOutput.connect(self.append_text)
        # self.robot_control.callFunc.connect(self.robot_control._call)

        # self.robot_control.toggleMotion.connect()

        self.robot_motion.toggled.connect(
            self.robot_control.toggle_robot_motion_slot.emit
        )
        self.robot_control.toggleMotion.connect(self.motion_toggle)

        self.robot_motion.clicked.connect(
            partial(self.disable_button, self.launch_camera)
        )

        self.get_force.toggled.connect(self.robot_control.toggle_wrench_slot.emit)
        self.robot_control.toggleForce.connect(self.force_toggled)

        self.send_pose.clicked.connect(self._send_pose)
        # self.robot_control.sendPoseOn.connect(self.pose_reached)

        self.force_control.clicked.connect(self._force_control)

        # self.bias_force.clicked.connect(self.robot_control.bias_force_b)
        self.home_stage.clicked.connect(self.tarp.homeStage.emit)

        self.home_robot.clicked.connect(self._send_home)
        self.robot_control.home.connect(self.home_reached)

        self.robot_control.currentF.connect(self.update_force_display)
        self.robot_control.currentZ.connect(self.update_z_display)

        # self.send_pose.clicked.connect(
        #     lambda: self.robot_control.callFunc.emit("toggle_send_pose", self.send_pose.isChecked())
        # )
        # self.robot_control.funcState.connect(self.set_toggle)

    def cache_results_page(self, mode: str):
        components = self.figure_rendering_components[mode]
        viewport = components["viewport"]
        next_btn = components["button"]

        next_btn.setParent(viewport)
        next_btn.raise_()

        for name, fig in self.cached_figures[mode].items():
            widget = self.figure_creation_contents[mode][name].edit_widget
            QTimer.singleShot(
                0, partial(self._position_figure_edit_button, fig.plot, widget)
            )

        QTimer.singleShot(0, lambda: self._setup_floating_buttons(viewport, next_btn))
        QTimer.singleShot(
            0, lambda: self._position_next_measurement_button(viewport, next_btn)
        )
        QTimer.singleShot(0, self.plot_results)

    def _store_figures(self):
        for mode, figures in self.figure_creation_contents.items():
            for name, spec in figures.items():
                plot, layout = self._create_figure(spec)

                get_plot_fn = self._plot_method_by_name.get(name)
                if not get_plot_fn:
                    self._logger.warning("No plot method for %s", name)
                    continue

                cached = CachedFigure(
                    plot=plot,
                    layout=layout,
                    plot_fn=get_plot_fn(plot),
                )

                self.cached_figures.setdefault(mode, {})[name] = cached

    def _create_figure(
        self, spec: FigureWidgets
    ) -> tuple[figure.PyQtGraphPlotWidget, QVBoxLayout]:
        plot = figure.PyQtGraphPlotWidget(parent=spec.parent)

        layout = QVBoxLayout(spec.parent)
        layout.addWidget(plot)
        layout.setAlignment(plot, Qt.AlignmentFlag.AlignCenter)

        plot.enterEvent = lambda e: spec.edit_widget.show()
        plot.leaveEvent = lambda e: spec.edit_widget.hide()

        spec.toggle_button.clicked.connect(plot.toggle_interaction)

        spec.edit_widget.setParent(plot)
        spec.edit_widget.hide()

        return plot, layout

    def _show_loading_dialog(self) -> None:
        """Show loading screen while initializing all layouts, keep main window hidden until complete"""
        # Hide the main window until initialization is complete
        # self.hide()

        self.loading_dialog = LoadingDialog()

        # Create completion callback that will show the window and setup buttons
        def on_initialization_complete():
            print("Initialization complete, hiding loading screen")

            self.show()

            self.go_to_page()

        self.loading_dialog.start_loading(self, self.main_display)
        self.loading_dialog.finished.connect(on_initialization_complete)

    def _setup_floating_buttons(self, parent_viewport, button) -> None:
        """Setup and position all floating buttons - called after window is shown"""
        # Reparent all edit widgets to their respective canvases (deferred from __init__ to avoid thread issues)
        button.setParent(parent_viewport)
        button.raise_()

    def _position_figure_edit_button(self, canvas, button) -> None:
        """Position image p2p edit button at top-right after widgets are painted with actual sizes"""
        canvas_width = canvas.width()
        button_width = button.width()
        # button_height = button.height()

        x_pos = canvas_width - button_width
        button.move(max(0, x_pos), 0)

    def _position_next_measurement_button(self, canvas, button) -> None:
        canvas_width = canvas.width()
        canvas_height = canvas.height()
        button_width = button.width()
        button_height = button.height()

        x_pos = canvas_width - button_width
        y_pos = canvas_height - button_height - 10
        print(x_pos, y_pos)

        button.move(max(0, x_pos), max(0, y_pos))

    def open_settings_dialog(self):
        if not self.settings_dialog:
            self.settings_dialog = Settings(BASE / "gui" / "ui" / "settings.ui", self)
            self.settings_dialog.configUpdated.connect(self._on_config_reload)
        self.settings_dialog.exec()

    # def _double_clicked(self):
    #     """This is currently only on self.bias_force"""
    #     print("double clicked worked")
    #     if not self.double_clicked_bias:
    #         self.bias_force.setStyleSheet(
    #             "QPushButton{border: 2px solid rgb(77, 255, 77);}"
    #             "QPushButton:hover{background-color: rgb(77, 255, 77);}"
    #         )
    #         self.double_clicked_bias = True
    #         self.bias_timer.start(1000)
    #         return
    #     self.double_clicked_bias = False
    #     self.bias_timer.stop()
    #     self.bias_force.setStyleSheet(
    #         "QPushButton{border: 2px solid rgb(77, 200, 255);}"
    #         "QPushButton:hover{background-color: rgb(77, 200, 255);}"
    #     )

    def _on_detection(self):
        self.states.detection_state = not self.states.detection_state
        self.robot_control.toggle_detection_slot.emit(self.states.detection_state)
        print(f"detection {self.states.detection_state}")

    def connect_endo(self):
        self.check_endo_stream(MoveWidget.create_widget)
        self.startedMeasurement.connect(
            partial(self.check_endo_stream, MoveWidget.move_widget)
        )
        self.tarp.measurementStartTime.connect(self.endo_stream.start_time)
        self.tarp.measurementStartTime.connect(self._send_endo_wait)
        self.saveReady.connect(self._send_endo_files)

    # ----------------------------------------------------------------------
    # Display elapsed time
    # ----------------------------------------------------------------------
    def _time_gui(self):
        """Updates GUI runtime
        BUG: goes white after 1 hour"""
        elapsed_secs = self.start_time.secsTo(QTime.currentTime())
        elapsed = QTime(0, 0).addSecs(elapsed_secs)

        minutes = elapsed.minute()

        prev_color = getattr(self, "_last_color", None)
        if minutes >= 50:
            color = "red"
            bold = "700"
        elif minutes >= 45:
            color = "yellow"
            bold = "700"

        else:
            color = "white"
            bold = ""

        if prev_color != color:
            self._last_color = color
            self.runtime_value.setStyleSheet(
                f"color: {color}; font: {bold} 18pt 'Arial'"
            )
        self.runtime_value.setText(elapsed.toString("hh:mm:ss"))

    # ----------------------------------------------------------------------
    # Mode widget animation
    # ----------------------------------------------------------------------
    def control_parameter_widget(self, opened: bool, previous: int | None, mode: str):
        """
        0 - point measurement
        1 - image measurement
        """
        self.mode_manager.select_mode(mode)
        self.page_index = self.mode_manager.modes[mode]["input_page"]

        prev_index = -1 if previous is None else previous

        if not opened:
            self._ensure_params_visible()
            self._animate_open()

        elif previous != self.page_index:
            self._animate_transition(prev_index, self.page_index)

        self.previous = previous
        self.current = self.page_index

    def _cache_input_pages(self) -> None:
        """Cahche to avoid lasy loading"""
        count = self.parameterInput.count()
        if count >= 2:
            self.parameterInput.setCurrentIndex(0)
            self.parameterInput.setCurrentIndex(1)

    def _ensure_params_visible(self) -> None:
        """Show the correct parameter and cache the other page"""
        self.parameterInput.show()
        self._cache_input_pages()
        self.parameterInput.setCurrentIndex(self.page_index)

    def _animate_open(self) -> None:
        """Animates input opening"""
        animation = QPropertyAnimation(self.parameterInput, b"maximumHeight")
        animation.setDuration(500)
        animation.setStartValue(0)
        animation.setEndValue(100)
        animation.setEasingCurve(QEasingCurve.Type.OutCubic)
        animation.start()
        self.open_animation = animation

    def _animate_transition(self, previous: int, next_index: int) -> None:
        current_page = self.parameterInput.currentWidget()
        next_page = self.parameterInput.widget(next_index)
        if current_page is None or next_page is None:
            self.parameterInput.widget(next_index)
            return

        direction = 1 if self.page_index > previous else -1
        start_x = direction * self.parameterInput.width()

        self._cache_input_pages()

        self.parameterInput.setCurrentIndex(previous)

        next_page.hide()
        next_page.move(start_x, 0)
        next_page.show()

        animation_out = QPropertyAnimation(current_page, b"pos")
        animation_out.setDuration(400)
        animation_out.setStartValue(current_page.pos())
        animation_out.setEndValue(QPoint(-start_x, 0))
        animation_out.setEasingCurve(QEasingCurve.Type.OutCubic)
        animation_out.start()
        self.page_animation_out = animation_out

        animation_in = QPropertyAnimation(next_page, b"pos")
        animation_in.setDuration(400)
        animation_in.setStartValue(next_page.pos())
        animation_in.setEndValue(QPoint(0, 0))
        animation_in.setEasingCurve(QEasingCurve.Type.OutCubic)
        animation_in.start()
        self.page_animation_in = animation_in

        def finish_animation():
            self.parameterInput.setCurrentIndex(self.page_index)
            current_page.move(0, 0)

        animation_in.finished.connect(finish_animation)

    # ----------------------------------------------------------------------
    # Clear values from previous page
    # ----------------------------------------------------------------------
    def change_mode(self) -> None:
        """Clean input fields when switching mode"""
        if self.previous == self.page_index:
            return

        for i in range(self.parameterInput.count()):
            page = self.parameterInput.widget(i)
            if page is None:
                continue
            for child in page.findChildren(QLineEdit):
                child.clear()

        for k in self.measurement_vals.keys():
            self.measurement_vals[k] = None

    def on_file_name(self, key, name):
        if name is None:
            return
        if key == "file":
            if self._name_validation(name):
                self.saved_name = name
                self.save_info[key] = name
            else:
                print("INVALID FILE NAME")
            return
        if self._name_validation(name):
            idx = self._get_folder_name(True)
            path = self.config.gui.paths.results[:idx] + name
            new_path = path.replace("\\", "/")
            self.save_info[key] = Path(new_path)
            print(key, self.save_info[key], type(self.save_info[key]))
        else:
            print("INVALID FOLDER NAME")

    def on_thz_input(self, input_key: str, input_val: float) -> None:
        """
        Check to make sure inputs are good - but defaults should sort that
        """
        if input_key is None:
            return
        try:
            val = float(input_val)
        except (ValueError, TypeError):
            print("INPUT ERROR")
            return
        self.measurement_vals[input_key] = val
        self.confirmed = False
        if input_key == "force":
            self._update_force_controller_if_active()

    def _setup_force_controls(self) -> None:
        self._last_force_settings = None
        self.force_label.setText("Target force (N, live)")
        self.force.setMaximumWidth(80)
        self.force.setToolTip(
            "While Force Control is active, pause typing for 0.35 s or press Enter "
            "to apply the new target."
        )
        self.force_update_timer = QTimer(self)
        self.force_update_timer.setSingleShot(True)
        self.force_update_timer.setInterval(350)
        self.force_update_timer.timeout.connect(self._apply_live_force_edit)
        self.force.textEdited.connect(self._queue_live_force_edit)

        self.force_ramp_toggle = QCheckBox("Ramp force")
        self.force_ramp_toggle.setToolTip(
            "Bias the force sensor, then increase force smoothly to the target. "
            "The ramp starts just above post-bias sensor noise."
        )
        self.force_ramp_rate_slider = QSlider(Qt.Orientation.Horizontal)
        self.force_ramp_rate_slider.setRange(1, 200)
        self.force_ramp_rate_slider.setValue(20)
        self.force_ramp_rate_slider.setPageStep(10)
        self.force_ramp_rate_label = QLabel()

        self.force_speed_slider = QSlider(Qt.Orientation.Horizontal)
        self.force_speed_slider.setRange(1, 250)
        self.force_speed_slider.setValue(200)
        self.force_speed_slider.setPageStep(10)
        self.force_speed_slider.setToolTip(
            "Maximum probe speed, from 0.1 to 25.0 mm/s."
        )
        self.force_speed_label = QLabel()

        self.force_control_help = QLabel()
        self.force_control_help.setWordWrap(True)
        self.force_control_help.setStyleSheet("color: rgb(190, 205, 220);")

        panel = QWidget(self)
        panel.setObjectName("force_runtime_controls")
        panel.setMinimumHeight(210)
        panel.setSizePolicy(
            QSizePolicy.Policy.Preferred,
            QSizePolicy.Policy.Fixed,
        )
        panel.setStyleSheet(
            "QLabel, QCheckBox { font: 12pt 'Arial'; border: none; }"
        )
        layout = QVBoxLayout(panel)
        layout.setContentsMargins(8, 2, 8, 4)
        layout.setSpacing(4)
        mode_layout = QHBoxLayout()
        mode_layout.setContentsMargins(0, 0, 0, 0)
        mode_layout.addWidget(self.force_ramp_toggle)
        mode_layout.addStretch(1)
        layout.addLayout(mode_layout)
        layout.addWidget(self.force_ramp_rate_label)
        layout.addWidget(self.force_ramp_rate_slider)
        layout.addWidget(self.force_speed_label)
        layout.addWidget(self.force_speed_slider)
        layout.addWidget(self.force_control_help)

        force_index = self.verticalLayout_43.indexOf(self.force_input)
        self.verticalLayout_43.insertWidget(force_index + 1, panel)

        self.force_ramp_toggle.toggled.connect(self._force_settings_changed)
        self.force_ramp_rate_slider.valueChanged.connect(
            self._refresh_force_control_labels
        )
        self.force_speed_slider.valueChanged.connect(
            self._refresh_force_control_labels
        )
        self.force_ramp_rate_slider.sliderReleased.connect(
            self._force_settings_changed
        )
        self.force_speed_slider.sliderReleased.connect(
            self._force_settings_changed
        )
        self._refresh_force_control_labels()
        self._set_force_control_help(False)

    def _force_target(self) -> float:
        force_text = self.force.text().strip()
        if force_text:
            value = float(force_text)
        else:
            value = float(
                self.measurement_vals.get("force") or self.THz_defaults["force"]()
            )
        if not 0.0 <= value <= 5.0:
            raise ValueError("Target force must be between 0 and 5 N")
        return value

    def _force_controller_settings(self) -> dict:
        target_force = self._force_target()
        self.measurement_vals["force"] = target_force
        return {
            "desired_force": target_force,
            "auto_ramp_force": self.force_ramp_toggle.isChecked(),
            "ramp_start_force": 0.0,
            "ramp_max_force": target_force,
            "force_ramp_rate": self.force_ramp_rate_slider.value() / 100.0,
            "max_speed_mm_s": self.force_speed_slider.value() / 10.0,
            "orientation_mode": 0,
            "enable_thz_orientation": False,
        }

    def _refresh_force_control_labels(self) -> None:
        ramp_rate = self.force_ramp_rate_slider.value() / 100.0
        speed = self.force_speed_slider.value() / 10.0
        self.force_ramp_rate_label.setText(f"Ramp rate: {ramp_rate:.2f} N/s")
        self.force_speed_label.setText(
            f"Probe speed limit: {speed:.1f} mm/s (max 25.0)"
        )

    def _set_force_control_help(self, active: bool) -> None:
        if active:
            self.force_control_help.setText(
                "Active: target force, ramp rate and speed are live. "
                "With Ramp on, Target force is the final ramp target. "
                "Basic Z-force mode is active; Ramp mode requires a restart."
            )
        else:
            self.force_control_help.setText(
                "1. Select Point/Image and enable Get Force. "
                "2. Set target force, Ramp and speed. "
                "3. Start Force Control; bias is refreshed automatically."
            )

    def _force_settings_changed(self, *_args) -> None:
        self._refresh_force_control_labels()
        self._update_force_controller_if_active()

    def _queue_live_force_edit(self, _text: str) -> None:
        if self.states.force_control_state:
            self.force_update_timer.start()

    def _apply_live_force_edit(self) -> None:
        if not self.states.force_control_state:
            return
        try:
            self._force_target()
        except (TypeError, ValueError):
            # Partial values such as an empty field are ignored while typing.
            return
        self._update_force_controller_if_active()

    def _update_force_controller_if_active(self) -> None:
        if not self.states.force_control_state:
            return
        try:
            settings = self._force_controller_settings()
            if settings == self._last_force_settings:
                return
            self._last_force_settings = settings.copy()
            self.robot_control.update_force_controller_slot.emit(settings)
        except (TypeError, ValueError):
            self.on_error("Force Control", "Target force must be between 0 and 5 N")

    def on_start(self, mode):
        """
        Start measurement:  -   Check inputs?
                            -   Prep progress bar
                            -   Wire signals
                            -   Emit start
                            -   Lock inputs
        """
        print("Started")
        self.startedMeasurement.emit()
        self.robot_control.measurement_started()
        # ----- PBar instance -----
        self._setup_pbar(mode)
        print("settign up pbar")
        # ----- Connecting progress thread and measurement thread -----
        self._wire_tarp_and_progress()
        print("wiring tarp and progress")
        # ----- Set blank values -----
        self._lock_input_apply_defaults()
        print("locking inputs")

        # ----- Remove any present stop flags -----
        self.removeStopFlag.emit()

        # ----- Start measurement -----
        self.runMeasurement.emit(self.mode_manager.current_mode, self.measurement_vals)
        print("running")

        # ----- Change page -----
        self.mode_manager.to_measurment_page()
        # self.home_stage.setEnabled(False)
        # self.home_robot.setEnabled(False)

    def _setup_pbar(self, mode: str) -> None:
        self.progress = ProgressBar(mode, self.measurement_vals)
        if getattr(self, "progress_thread", None) is None:
            self.progress_thread = QThread()
        self.progress.moveToThread(self.progress_thread)
        self._logger.debug("Starting progress thread")
        self.progress_thread.finished.connect(self.progress.stop_timer)
        self.progress_thread.start()

    def _wire_tarp_and_progress(self) -> None:
        """GUI control"""
        t = self.tarp
        p = self.progress

        # ----- Wiring -----
        t.measurementFinished.connect(
            p.get_measurement_complete, type=Qt.ConnectionType.UniqueConnection
        )
        t.measurementStartTime.connect(
            p.measurement_start, type=Qt.ConnectionType.UniqueConnection
        )
        p.barValue.connect(
            self.progress_bars[self.mode_manager.current_mode].setValue,
            type=Qt.ConnectionType.UniqueConnection,
        )
        t.estimatedTime.connect(
            p.get_estimation, type=Qt.ConnectionType.UniqueConnection
        )
        t.nodeNumber.connect(p.on_node_reached, type=Qt.ConnectionType.UniqueConnection)
        t.measurementState.connect(p.get_state, type=Qt.ConnectionType.UniqueConnection)

        # ----- Abort buttons -----
        self.abort_image.clicked.connect(p.abort)
        self.abort_point.clicked.connect(p.abort)

        # ----- Diable interaction ------
        # self.bias_force.setEnabled(False)
        # self.home.setEnabled(False)

    def _lock_input_apply_defaults(self) -> None:
        selected_page = self.parameterInput.currentWidget()
        for child in selected_page.findChildren(QLineEdit):
            if child.text():
                print(child.text())
            if child.objectName() in self.THz_defaults and not child.text():
                child.setText(str(self.THz_defaults[child.objectName()]()))
                self.measurement_vals[child.objectName()] = self.THz_defaults[
                    child.objectName()
                ]()
            child.setReadOnly(True)
        if not self.force.text():
            self.force.setText(str(self.THz_defaults["force"]()))
            self.measurement_vals["force"] = self.THz_defaults["force"]()
        self.force.setReadOnly(False)
        self.image.setEnabled(False)
        self.point.setEnabled(False)

    def measurement_status(self, state: str) -> None:
        if state in self.progress_bars:
            self.status_label.setText(f"Recording {state} measurement...")
        else:
            self.status_label.setText(state)

    def measurement_finished(self, completed: bool) -> None:
        print("Measurement finished with completed =", completed)
        self._logger.debug("Measurement finished signal received")
        print("Saving too:", self.save_info["folder"])

        try:
            self.robot_control.measurement_stopped()
        except Exception:
            self._logger.exception("Failed to notify robot measurement stopped")

        try:
            self.get_robot_data()
        except Exception:
            self._logger.exception("Failed to collect robot measurement data")

        if self.states.force_control_state:
            self._logger.info(
                "Measurement finished; force controller remains active for manual stop."
            )

        if self.aborted:
            self.status_label.setText("ABORTED")
        elif completed:
            print("Measurement completed successfully")
            self.status_label.setText("Measurement Finished")
        else:
            self.status_label.setText("Measurement Finished")

        try:
            figure.PyQtGraphPlotWidget.connect_results(
                self.measurement_results,
                self.mode_manager.current_mode,
                self.measurement_vals,
            )
        except Exception:
            self._logger.exception("PLOTTING ERROR during measurement finish")

        self.plotResults.emit()
        self.mode_manager.on_measurement_finish()
        self._stop_progress_thread_after_measurement()
        self.resultsCollected.emit()
        if not self.states.force_control_state:
            self.home_stage.setEnabled(True)
            self.home_robot.setEnabled(True)
        print("Measurement finished function ran to completion")

    def _stop_progress_thread_after_measurement(self) -> None:
        thread = getattr(self, "progress_thread", None)
        if thread is None:
            return
        try:
            thread.quit()
            if not thread.wait(2000):
                self._logger.warning("Progress thread did not exit; terminating")
                thread.terminate()
                thread.wait()
        except Exception:
            self._logger.exception("Error stopping progress thread")

    def reset_to_main_display(self):
        """Clear all the variables"""
        self.comment_box.clear()
        for name, fig in self.cached_figures[self.mode_manager.current_mode].items():
            fig.plot.clear()
        self.display_screen.setCurrentIndex(0)
        self._unlock_inputs()
        self.save_info["file"] = self.saved_name
        self.image_progress.setValue(0)
        self.point_progress.setValue(0)
        self.endo_stream.reset_for_next_measurement()
        self.enable_button(self.send_pose)
        self.check_endo_stream(MoveWidget.move_widget, True)
        self.aborted = False
        # Ensure force/send-pose UI state is cleared when returning to main display
        try:
            # self.force_control.setEnabled(False)
            print("robot_motion_state", self.states.robot_motion_state)
            print("get_force_state", self.states.get_force_state)
            print("detection_state", self.states.detection_state)
            print("force_control_state", self.states.force_control_state)
            print("send_pose_state", self.states.send_pose_state)
            # print("home_pose_reached_state", self.states.home_pose_reached_state)
        except Exception as e:
            self._logger.exception(
                "Failed to clear send/force UI state in reset_to_main_display"
            )
            print(e)

    def _unlock_inputs(self) -> None:
        selected_page = self.parameterInput.currentWidget()
        for child in selected_page.findChildren(QLineEdit):
            child.setReadOnly(False)
        self.force.setReadOnly(False)
        self.image.setEnabled(True)
        self.point.setEnabled(True)

    # ----------------------------------------------------------------------
    # Abort
    # ----------------------------------------------------------------------
    def stop_measurement(self):
        self.aborted = True
        # Must abort in a different thread to the thread being used in TarpManager
        # Here, use main thread
        self.tarp.abort_measurement()
        self.status_label.setText("ABORTED MEASUREMENT!")
        """PicoBot will go to home position"""

    # ----------------------------------------------------------------------
    # Retrieve data
    # ----------------------------------------------------------------------
    def get_time(self, time_array):
        self.measurement_results["time"] = time_array

    def get_ref(self, ref_pulse):
        self.measurement_results["ref_start"] = ref_pulse

    def get_point(self, point):
        self.measurement_results["point_wfs"] = point

    def get_data(self):
        self.measurement_results.update(self.tarp.tarpAsync.collect_results())
        print("GOT DATA")
        if self.aborted:
            self.measurement_results["aborted"] = "This measurement was aborted"
        # Update robot F and z too

    def get_robot_data(self):
        self.measurement_results.update(self.robot_control.collect_results())

    def check_endo_stream(self, func, back_to_start: bool = False):
        if not self.endo_stream._worker._running:
            append_bottom(self.system_output, "Endoscope not connected")
            # self.system_output.appendPlainText("Endoscope not connected")
            return
        # Maybe done need "self" here
        if back_to_start:
            print(self.endo_stream, self.endo_widgets[None])
            func(self, self.endo_stream, self.endo_widgets[None])
            return
        func(self, self.endo_stream, self.endo_widgets[self.mode_manager.current_mode])

    def initiate_save(self):
        self.save_time = datetime.now().strftime("%Y_%m_%d_%H%M%S")
        if not self.save_info["file"]:
            self.save_info["file"] = self.save_time
        else:
            self.save_info["file"] = self.save_info["file"] + "_" + self.save_time
        self.saveReady.emit()
        print("READY TO SAVE")

    def save_results(self):
        self._logger.debug("Saving results to file")
        if self.comment_box.toPlainText():
            self.measurement_results["comments"] = self.comment_box.toPlainText()
        save.save_results(
            self.measurement_results, self.save_info["folder"], self.save_info["file"]
        )
        print("SAVED")
        print("folder", self.save_info["folder"])
        print("file", self.save_info["file"])

    def plot_results(self):
        figure.PyQtGraphPlotWidget.connect_results(
            self.measurement_results,
            self.mode_manager.current_mode,
            self.measurement_vals,
        )
        mode = self.mode_manager.current_mode
        figures = self.cached_figures.get(mode)
        print(figures)
        if not figures:
            self._logger.warning("No cached figures for mode: %s", mode)
            return

        for name, components in figures.items():
            print(f"plotting {name}")
            components.plot_fn()

    # ----------------------------------------------------------------------
    # PicoBot movement
    # ----------------------------------------------------------------------
    def hover(self):
        """PicoBot will hover"""
        pass

    # ----------------------------------------------------------------------
    # Resize event
    # ----------------------------------------------------------------------

    def resizeEvent(self, a0):
        h = self.button_container.height()
        self.button_container.setMinimumWidth(int(h / 2))

        if self.mode_manager.current_mode:
            mode = self.mode_manager.current_mode
            self._position_next_measurement_button(
                self.figure_rendering_components[mode]["viewport"],
                self.figure_rendering_components[mode]["button"],
            )
        return super().resizeEvent(a0)

    # ----------------------------------------------------------------------
    # GUI error handling
    # ----------------------------------------------------------------------
    def on_error(self, message: str, info: str) -> None:
        """Pop up error message."""
        msg = QMessageBox()
        msg.setText(f"{message}:")
        msg.setInformativeText(info)
        msg.setWindowTitle("Error")
        msg.exec()

    # ----------------------------------------------------------------------
    # Utils
    # ----------------------------------------------------------------------

    def kuka_camera_independant_sucess(self):
        if not self.config.gui.start_stop.kuka_camera_independant:
            self.launch_camera.setEnabled(True)

    def _name_validation(self, name) -> bool:
        """Validate name"""
        return True

    def _get_folder_name(self, get_index: bool = False) -> str:
        save_path = self.config.gui.paths.results
        if save_path:
            idx = self._go_to_folder_depth(save_path)
            if get_index:
                return idx
            return save_path[idx:]
        return self.config.gui.paths.results

    def _go_to_folder_depth(self, path: str):
        depth = int(self.config.gui.paths.visual_depth)
        idx = -1
        for i in range(depth):
            idx = path.rfind("/", 0, idx)
        return idx + 1

    def go_to_page(self, page_index: int | None = None) -> None:
        if not self.tarp_server_connected:
            self._tarp_connection(error=True)
            return

        self._tarp_connection(error=False)

        if not self._check_connection():
            self.main_display.setCurrentIndex(1)
            return
        if not self._check_motion_reqs():
            self.main_display.setCurrentIndex(2)
            return

        self.main_display.setCurrentIndex(0)
        if self.display_screen.currentIndex != 0:
            self.display_screen.setCurrentIndex(0)
        return

    def _tarp_connection(self, error: bool):
        index = 1 if error else 0
        if self.loading_screen.currentIndex() != index:
            self.loading_screen.setCurrentIndex(index)

    def _tarp_connected(self):
        self._logger.debug("Tarp connection: True")
        self.tarp_server_connected = True
        self.go_to_page()

    def _tarp_stage_connected(self):
        self._logger.debug("Stage connection: True")
        self.stage_connected = True
        self.go_to_page()

    def _kuka_connected(self):
        self._logger.debug("KUKA connection: True")
        self.kuka_launched = True
        self._start_fri_event_recorder()
        self.go_to_page()

    def _camera_connected(self):
        self._logger.debug("Camera connection: True")
        self.camera_launched = True
        self.go_to_page()

    def _kuka_disconnected(self):
        self._logger.debug("KUKA connection: false")
        self.kuka_launched = False

    def _camera_disconnected(self):
        self._logger.debug("camera connection: false")
        self.camera_launched = False

    def _start_fri_event_recorder(self) -> None:
        process = self.fri_recorder_process
        if process is not None and process.poll() is None:
            return

        script = BASE / "tools" / "fri_event_recorder.py"
        ros_python = PARENT_PATH / "ros_api" / ".venv" / "bin" / "python3"
        log_dir = Path(self.config.gui.paths.logs)
        stderr_path = log_dir / "fri_recorder_stderr.log"
        log_dir.mkdir(parents=True, exist_ok=True)

        try:
            if not ros_python.is_file():
                raise FileNotFoundError(
                    f"ROS Python interpreter not found: {ros_python}"
                )
            with stderr_path.open("ab", buffering=0) as stderr:
                self.fri_recorder_process = subprocess.Popen(
                    [
                        str(ros_python),
                        str(script),
                        "--log-dir",
                        str(log_dir),
                    ],
                    stdin=subprocess.DEVNULL,
                    stdout=subprocess.DEVNULL,
                    stderr=stderr,
                    start_new_session=True,
                )
            self._logger.info(
                "FRI event recorder started with PID %s using %s",
                self.fri_recorder_process.pid,
                ros_python,
            )
            QTimer.singleShot(500, self._check_fri_event_recorder_process)
            QTimer.singleShot(7000, self._check_fri_event_recorder_process)
        except Exception:
            self.fri_recorder_process = None
            self._logger.exception("Failed to start FRI event recorder")

    def _check_fri_event_recorder_process(self) -> None:
        process = self.fri_recorder_process
        if process is None:
            return

        return_code = process.poll()
        if return_code is not None:
            self.fri_recorder_process = None
            self._logger.error(
                "FRI event recorder exited immediately with return code %s; "
                "see fri_recorder_stderr.log",
                return_code,
            )

    def _stop_fri_event_recorder(self) -> None:
        process = self.fri_recorder_process
        self.fri_recorder_process = None
        if process is None or process.poll() is not None:
            return

        process.terminate()
        try:
            process.wait(timeout=2)
        except subprocess.TimeoutExpired:
            process.kill()
            process.wait(timeout=2)

    def motion_toggle(self, state: bool):
        self._logger.debug(f"Toggled robot motion state: {state}")
        self.toggle_style_sheet(state, self.robot_motion)
        self.states.robot_motion_state = state
        print(self.states)
        self.go_to_page()

    def force_toggled(self, state: bool):
        self._logger.debug(f"Toggled rogot get_force state: {state}")
        self.toggle_style_sheet(state, self.get_force)
        self.states.get_force_state = state
        print(state)
        self.go_to_page()

    def toggle_style_sheet(self, state: bool, button: QPushButton):
        if state:
            button.setStyleSheet("background-color: green;")
        else:
            button.setStyleSheet("background-color: red;")

    def _try_send_pose(self):
        if not self.states.detection_state:
            thread_safe_append_bottom(self.system_output, "Please enable detection")
            return False
        if self.states.send_pose_state:
            thread_safe_append_bottom(self.system_output, "Pose already sent")
            return False
        return True

    def _send_pose(self):
        if self._try_send_pose():
            self.robot_control.send_pose_slot.emit(True)
            self.disable_button(self.send_pose)
            # self.states.home_pose_reached_state = False
            self.states.send_pose_state = False
            print(self.states.send_pose_state)
            # QTimer.singleShot(200, self.tarp.homeStage.emit)
            # print("pose sent, home state = ", self.states.home_pose_reached_state)

    def pose_reached(self):
        append_bottom(self.system_output, "Pose reached")
        # self.enable_button(self.force_control)
        # self.enable_button(self.send_pose)
        self.states.send_pose_state = True
        print(self.states.send_pose_state)

    def _try_force_control(self, mode):
        self._logger.info("in _try_force_control")
        if not self.config.gui.paths.results:
            self.on_error("Path Error", "No file path selected")
            self.check_directory()
            return False

        if not mode:
            append_bottom(self.system_output, "Please select a mode")
            return False
        return True

    def _force_control(self):
        if self.states.force_control_state:
            self._disable_force_controller()
            return

        mode = self.mode_manager.current_mode
        if self._try_force_control(mode):
            if self.bias_timer.isActive():
                self.bias_timer.stop()
            self.tarp.tarpAsync.clear_results()
            try:
                settings = self._force_controller_settings()
            except (TypeError, ValueError):
                self.on_error(
                    "Force Control", "Target force must be between 0 and 5 N"
                )
                return
            self._last_force_settings = settings.copy()
            self.robot_control.toggle_force_controller_slot.emit(True, settings)
            self.states.force_control_state = True
            self.force_ramp_toggle.setEnabled(False)
            self.force_control.setText("Stop\nForce\nControl")
            self._set_force_control_help(True)
            self.on_start(mode)
            self.disable_button(self.home_robot)
            self.disable_button(self.home_stage)

    def _send_home(self):
        print("Sending picobot home")
        if self.states.force_control_state:
            append_bottom(self.system_output, "Force control active")
            return
        self.robot_control.go_home_slot.emit()
        QTimer.singleShot(
            1000, lambda state=False: self.robot_control.send_pose_slot.emit(state)
        )
        self.states.send_pose_state = False
        # self.states.home_pose_reached_state = False
        print(self.states.send_pose_state)
        print("Finished sending picobot home")

    def _disable_force_controller(self):
        print("FC DISABLED")
        self.robot_control.toggle_force_controller_slot.emit(False, None)
        self.states.force_control_state = False
        self._last_force_settings = None
        self.force_ramp_toggle.setEnabled(True)
        self.force_control.setText("Force\nControl")
        self._set_force_control_help(False)
        self.home_robot.setEnabled(True)
        self.home_stage.setEnabled(True)

        # QTimer.singleShot(1000, self._send_home)

    def home_reached(self):
        # self.states.home_pose_reached_state = True
        # self.force_control.setEnabled(False)
        self.send_pose.setEnabled(True)

    def _check_connection(
        self, robot_only: bool = False, stage_only: bool = False
    ) -> bool:
        if robot_only:
            return all([self.kuka_launched, self.camera_launched])
        if stage_only:
            return self.stage_connected
        return all([self.kuka_launched, self.camera_launched, self.stage_connected])

    def _check_motion_reqs(self) -> bool:
        print([self.states.robot_motion_state, self.states.get_force_state])
        # print(self.robot_motion_state, self.get_force_state)
        return all([self.states.robot_motion_state, self.states.get_force_state])

    def window_fullscreen(self):
        if self.isFullScreen():
            self.showNormal()
        else:
            self.showFullScreen()

    def check_directory(self):
        if not self.config.gui.paths.results:
            self.set_directory()

    def set_directory(self) -> None:
        selected_path = QFileDialog.getExistingDirectory(
            self,
            "Select save file path",
            str(Path.home()),
            QFileDialog.Option.ShowDirsOnly,
        )
        self.config.gui.paths.results = selected_path
        self.config.reload()
        self.configReload.emit()
        self.save_path = Path(selected_path)
        self.save_info["folder"] = selected_path

    def disable_button(self, button) -> None:
        button.setEnabled(False)

    def enable_button(self, button) -> None:
        button.setEnabled(True)

    def connection_button_sucess(self, button) -> None:
        button.setEnabled(True)
        button.setStyleSheet("background-color: green;")
        button.setAttribute(Qt.WidgetAttribute.WA_TransparentForMouseEvents, True)

    def disconnection_button_sucess(self, button) -> None:
        button.setEnabled(True)
        button.setStyleSheet("background-color: red;")
        button.setAttribute(Qt.WidgetAttribute.WA_TransparentForMouseEvents, True)

    def _on_config_reload(self):
        """Add anything that needs updating which is called in any __init___"""
        self.thz_input.updated_config()

    # ----------------------------------------------------------------------
    # Close Application
    # ----------------------------------------------------------------------
    def _stop_workers(self):
        self._stop_fri_event_recorder()
        self.endo_stream.stop_worker()

        if self.states.detection_state:
            self.robot_control.toggle_detection_slot.emit(False)

        if self.states.force_control_state:
            self.robot_control.toggle_force_controller_slot.emit(False, None)

        if self.states.send_pose_state:
            self.robot_control.send_pose_slot.emit(False)

        if self.states.get_force_state:
            self.robot_control.toggle_wrench_slot.emit(False)

        if self.states.robot_motion_state:
            self.robot_control.toggle_robot_motion_slot.emit(False)

        # if self.states.robot_motion_state:
        #     self.robot_control.shutdownRequest.emit()

        self.robot_cam_state.shutdownRequest.emit()

        if self.tarp and self.tarp.device_connected:
            self.tarp.end_polling()
            self.tarp.end_sim()

        if self.tarp.thz_connection:
            self.tarp.stop_thz()

        self._stop_thread(self.tarp_thread, "tarp_thread")
        self._stop_thread(self.progress_thread, "progress_thread")
        self._stop_thread(self.robot_control_thread, "robot_control_thread")
        self._stop_thread(self.robot_cam_state_thread, "robot_cam_state_thread")

        self._logger.info("Shutdown complete")

    def _stop_thread(self, thread, name):
        if not thread:
            return

        thread.quit()

        if not thread.wait(3000):
            self._logger.warning(f"{name} did not exit in time")

    def graceful_shutdown(self):
        if getattr(self, "_shutting_down", False):
            return

        self._shutting_down = True
        self._logger.info("Starting graceful shutdown")

        self._stop_workers()

    def closeEvent(self, a0):
        if (
            self.config.gui.start_stop.manual_robot_shutdown
            and self._check_motion_reqs()
        ):
            self.main_display.setCurrentIndex(2)
            a0.ignore()
            return

        if (
            self.config.gui.start_stop.manual_camera_kuka_shutdown
            and self._check_connection(robot_only=True)
        ):
            self.main_display.setCurrentIndex(3)
            a0.ignore()
            return

        self.hide()
        QTimer.singleShot(0, self.graceful_shutdown)
        a0.accept()

    def _send_endo_files(self):
        self.endo_stream.get_file_paths(
            self.save_info["folder"], self.save_info["file"]
        )

    def _send_endo_wait(self):
        self.endo_stream.wait_time(self.config.gui.endo.save_wait_time)

    def update_force_display(self, force: float) -> None:
        self.force_out_label.setText(f"{force:.4f} N")

    def update_z_display(self, z: float) -> None:
        self.zPosition_label.setText(f"{z:.4f} m")
