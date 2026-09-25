## Launch to Node connect.
When you press a button or check a button on the PicoBot GUI, at the back it runs a launch file (`.launch` extenstion). 
Each package mostly has a launch file associate to that package and set of nodes to run. 
In some cases, each launch includes multiple launch files. 

![image](https://github.com/user-attachments/assets/16ba9267-218d-4ba2-b5be-bc36390d29a4)
 ### Launch KUKA
`Launch KUKA`, launches [this](/iiwa_ros/iiwa_driver/launch/iiwa_bringup.launch) file, with additional arguments, `controller:=CartesianImpedance_trajectory_controller`
and `model:=iiwa14`

this launch file does multiple steps:
- upoad urdf description on ROS paramters server
- Transformation info for each connected frame on the ROS
- Connect ROS to KUKA JAVA Application (on SmartPad) through `FRIOverlayGripper->Torque->0`
- Initialize various services or tools, provided by `iiwa_ros` package

 ### Launch Camera

  `Launch Camera` launches, Camera and the Cartesian trajectory planner, along with ROS Visualizer (RViz) Window for visual feedback
  [Launch File](/picobot_control/launch/cam_viz.launch)
  ```mermaid
    graph TD
      subgraph Launch Camera
      rs("RealSense Camera Launch")
      ct("Cartesian Trajectory Generator")
      rvz("RViz Window + other functions")
      end
  ```

![image](https://github.com/user-attachments/assets/77678175-63f4-45d8-a989-9aede7679225)
### Robot Motion
[Launch File](/picobot_control/launch/init_robot_motion.launch)
[Node](/picobot_control/src/plan_send_cartesian_commands.cpp)
```mermaid
graph TD
launch("init_robot_motion")-->node["Trajectory Planner to Controller Connection"]
```
Basically the process, we send Cartesian Command to planner, planner plans the path and send to controller. 

```mermaid
graph TD
Pose_Command --> |/cartesian_trajectory_planner/new_goal|cp["Cartesian Trajectory Planner"] --> |/cartesian_trajectory_planner/ref_pose|node["Trajectory Planner to Controller Connection"]
node --> |/CartesianImpedance_trajectory_controller/reference_pose|PicoBot
```
### Send Pose
Send Pose just receives a pose from the detection module and passes it as the Pose Command, as shown in the [detection code flow](/docs/code_flow_roi_detection_pose_estimation.md)

[Launch file](/picobot_control/launch/send_target_pose.launch) just launches the [Node](/picobot_control/src/send_target_pose.cpp)


### Detection
[Launch File](/picobot_control/launch/one_in_all.launch)

node list:
- [CropBox_filter](/picobot_control/launch/filters_on_camera.launch)
- [Eye_in_Hand](/picobot_control/src/eye_in_hand_raster.cpp)
- [Green_dot_detect](/roi_detection/scripts/grn_mrkr_cropbox.py)
- [PCL_Compute_Poses](/picobot_control/src/ComputePoses.cpp)
- [Central_Pose](/roi_detection/scripts/weighted_avg_normals.py)
- [Pose_wrt_Robot_base](/picobot_control/src/target_to_base.cpp)
  
Flow of the code is shown in [detection code flow](/docs/code_flow_roi_detection_pose_estimation.md)

### Get Force 
[Launch File](/picobot_control/launch/get_wrench.launch)

This launch file, launch 3 nodes:
- [Sensor Start](/picobot_control/launch/get_wrench.launch) NOTE: netft_node is not needed to change
- [Gravity Compensation](/picobot_control/scripts/sensor_grav_comp.py)
- [Force/Position rater](/picobot_control/src/tf_force_wrt_THz.cpp)

  Check [here](/docs/code_flow_force_torque_controller.md) for more details:

### Force Controller
[Launch File](picobot_control/launch/force_controller.launch)
this just launches a single node. 
