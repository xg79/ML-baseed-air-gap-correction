## Code flow for Force Controller
codes:
- [Sensor Start](/picobot_control/launch/get_wrench.launch) NOTE: netft_node is not needed to change
- [Gravity Compensation](/picobot_control/scripts/sensor_grav_comp.py)
- [Force Controller](/picobot_control/src/force_controller.cpp)
- [Force/Position rater](/picobot_control/src/tf_force_wrt_THz.cpp)
- [THz recorder](/picobot_control/scripts/thz_ros.py)
  
```mermaid
graph TD
    %% Message Passing
    ft_sensor["F/T Sensor"] -->|192.170.10.100| ft_node["F/T Sensor node"]
    ft_node --> |/netft_data| gc["Gravity Compensation"]
    RSC["ROS Service Call"] --> |Set Bias| gc
    RDC["ROS dynamic Reconfiguration"] --> |/desired_force| fc["Force Controller"]
    gc --> decision{"Set Bias called?"}
    decision --> Yes --> |/cartesian_wrench_tool_biased @ 200Hz| fc
    decision --> No --> No_action
    fc --> |/CartesianImpedance_trajectory_controller/reference_pose|PicoBot
    Yes --> |/cartesian_wrench_tool_biased| fr["Force Rater"]
    ROS_TF["Transformation info in ROS"] --> fr
    fr --> |/cartesian_wrench_tool_ts @ 10 Hz, /tool_link_ee_pose| THzRecorder["THz Recorder"]
    
```
codes:
- [Calculate mass and COM](/picobot_control/scripts/calculate_load_data.py)

## F/T sensor Calibration.
```mermaid
  graph TD
    rec_data["Record F/T data"] --> |/netft_data|record_manually["Record Manually, F/T values in diff. poses"]
    record_manually --> Calculate["Calculate Mass and COM"]
    Calculate --> |put mass and com value|gc["Gravity Compensation Code"]

```
