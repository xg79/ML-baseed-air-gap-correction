
codes:
- [RGBD_CAM](/picobot_control/launch/cam_viz.launch)
- [Green_dot_detect](/roi_detection/scripts/grn_mrkr_cropbox.py)
- [CropBox_filter](/picobot_control/launch/filters_on_camera.launch)
- [PCL_Compute_Poses](/picobot_control/src/ComputePoses.cpp)
- [Central_Pose](/roi_detection/scripts/weighted_avg_normals.py)
- [Pose_wrt_Robot_base](/picobot_control/src/target_to_base.cpp)
- [Send_pose](/picobot_control/src/send_target_pose.cpp)
- [Eye_in_Hand](/picobot_control/src/eye_in_hand_raster.cpp)


## Code flow for Green Dot Detection and Pose Estimation
```mermaid
graph TD
    %% Message Passing
    RGBD_CAM["RGBD Camera"] -->|/camera/color/image_raw| Green_dot_detect["Green Dot Detector"]
    RGBD_CAM --> |/camera/aligned_depth_to_color/camera_info|Green_dot_detect
    RGBD_CAM --> |/camera/depth/color/points| CropBox_filter["CropBox & VoxelGrid Filter"]
    Green_dot_detect --> |/x_min, x_max, ... z_min, z_max|CropBox_filter
    Green_dot_detect --> |/detected_markers| empty1["ROS"]
    CropBox_filter --> |/cropbox/output| PCL_Compute_Poses["Poses Estimation"]
    PCL_Compute_Poses --> |/pose_output |Central_Pose["Weighted Averaging of Poses"]
    Central_Pose --> |final_pose_output| target_base["Pose wrt Robot base"]
    target_base --> |/tf_array_out_dZ| Send_pose[Send Pose]
    Send_pose --> |/cartesian_trajectory_generator/new_goal| empty2["ROS"]
    RGBD_CAM["RGBD Camera"] --> |Camera frame info |ROS_TF["Transformation info in ROS"]
    PICOBOT_LAUNCH["PICOBOT Launch"] --> |robot & joint state publisher| ROS_TF
    ROS_TF --> eye_in_hand["Eye in Hand"]
    ROS_TF --> target_base
    eye_in_hand --> |camera_wrt_base tf info|ROS_TF

```
## aditional information
```mermaid
graph TD
     RGBD_CAM["RGBD Camera"] --> |Camera frame info |ROS_TF["Transformation info in ROS"]
     PICOBOT_LAUNCH["PICOBOT Launch"] --> |robot & joint state publisher| ROS_TF
     ROS_TF --> eye_in_hand["Eye in Hand"]
     eye_in_hand --> |camera_wrt_base tf info|ROS_TF
```


