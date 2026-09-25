cmake_minimum_required(VERSION 3.0.2)
project(picobot_experiments)

find_package(catkin REQUIRED COMPONENTS
  dynamic_reconfigure
  geometry_msgs
  picobot_control
  roslaunch
  rospy
  std_msgs
  std_srvs
)

catkin_package()

catkin_install_python(PROGRAMS
  scripts/angle_force_thz_sweep.py
  scripts/airgap_validation_sweep.py
  scripts/human_airgap_validation.py
  scripts/human_airgap_confirmation_panel.py
  scripts/experiment_bag_recorder.py
  scripts/air_gap_image_measurement.py
  scripts/legacy_square_scan.py
  scripts/inspect_trial.py
  scripts/extract_contact_window.py
  scripts/extract_force_xyz.py
  scripts/replay_airgap_detection.py
  scripts/analyze_airgap_correction.py
  scripts/summarize_airgap_validation.py
  DESTINATION ${CATKIN_PACKAGE_BIN_DESTINATION}
)

install(DIRECTORY config launch
  DESTINATION ${CATKIN_PACKAGE_SHARE_DESTINATION}
)
