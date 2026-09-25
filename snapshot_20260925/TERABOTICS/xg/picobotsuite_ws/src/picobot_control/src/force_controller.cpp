// #include <ros/ros.h>
// #include <tf2_ros/static_transform_broadcaster.h>
// #include <geometry_msgs/TransformStamped.h>
// #include <cstdio>
// #include <tf2/LinearMath/Quaternion.h>
// #include "tf2_ros/transform_listener.h"
// #include "tf2_geometry_msgs/tf2_geometry_msgs.h"
// #include "message_filters/subscriber.h"
// #include "geometry_msgs/WrenchStamped.h"
// #include <cstdlib>
// #include <tf2_ros/static_transform_broadcaster.h>
// #include <dynamic_reconfigure/server.h>
// #include "picobot_control/ForceZConfig.h"

// float desired_force = 3.0;
// class ForceController{
//     private:
//         double  curr_force, error_fz, dFe, dZ;
//         ros::Publisher pose_pub;
//         ros::Subscriber wrench_sub;
//         tf2::Transform transform_base_ee;
//         geometry_msgs::TransformStamped transformStamped_base_to_end;
//         geometry_msgs::TransformStamped transformStamped_goal;
//         double Kp = 1.0;
//         double Kd = 1.0;
//         double Kf = 1000.0;
//         double dt = 0.1;
//         double prev_error_fz = 0.0;
//         bool first_run = true;
//         double alpha = 0.9;
//         double smoothed_dFe = 0.0;
//         geometry_msgs::PoseStamped pose_got;
        
//     public:
//     ForceController(ros::NodeHandle *nh){
      
//         tf2_ros::Buffer tfBuffer;
//         tf2_ros::TransformListener tfListener(tfBuffer);
//         //looking up transformation from base to end-effector of the robot
//         try {
//                 transformStamped_base_to_end = tfBuffer.lookupTransform("iiwa_link_0", "tool_link_ee", ros::Time(0), ros::Duration(2));
//             }
//         catch (tf2::TransformException &ex) {
//                 ROS_WARN("%s",ex.what());
//         }
        
//         std::cout << transformStamped_base_to_end << std::endl;
//         pose_pub = nh->advertise<geometry_msgs::PoseStamped>("/iiwa/CartesianImpedance_trajectory_controller/reference_pose",1);
//         wrench_sub = nh->subscribe("/cartesian_wrench_tool_biased",10, &ForceController::callback_controller, this);
// }

//     void callback_controller(const geometry_msgs::WrenchStamped& force_msg){
        
//         curr_force = force_msg.wrench.force.z;
//         // std::cout << "current_force" << curr_force << std::endl;
//         error_fz = desired_force - abs(curr_force);
//         // std::cout << "desired_force" << desired_force << std::endl;
//         //  std::cout << "Fz error" << error_fz << std::endl;
//         if (first_run){
//             prev_error_fz = error_fz;
//             first_run = false;
//         }
//         dFe = error_fz - prev_error_fz;
//         smoothed_dFe = alpha*smoothed_dFe + (1-alpha)*dFe;
//         prev_error_fz = error_fz;
//         dZ = (Kp/Kf)*error_fz*dt + (Kd/Kf)*smoothed_dFe*dt;
//         // std::cout << "dZ" << dZ << std::endl;
//         double max_dZ = 0.00025;  // Maximum allowed movement per iteration
//         if (fabs(dZ) > max_dZ) {
//             dZ = copysign(max_dZ, dZ);  // Clamp the displacement
//             std::cout << "Clamped dZ" << dZ << std::endl;
//         }
//         geometry_msgs::PoseStamped pose = update_pose(dZ);
//         pose_pub.publish(pose);
        
//     }

//     void callback_dyn_param(picobot_control::ForceZConfig &config, uint32_t level){
//         desired_force = config.desired_force;
//     }


//     geometry_msgs::PoseStamped update_pose(double& dZ){
//         transformStamped_goal.header.stamp = ros::Time::now();
//         transformStamped_goal.header.frame_id = "tool_link_ee";
//         transformStamped_goal.child_frame_id = "goal_point";
//         // std::cout << "prev_z" << transformStamped_goal.transform.translation.z << std::endl;
//         transformStamped_goal.transform.translation.x = 0.0;
//         transformStamped_goal.transform.translation.y = 0.0;
//         transformStamped_goal.transform.translation.z += dZ;
//         transformStamped_goal.transform.rotation.x = 0.0;
//         transformStamped_goal.transform.rotation.y = 0.0;
//         transformStamped_goal.transform.rotation.z = 0.0;
//         transformStamped_goal.transform.rotation.w = 1;
//         // std::cout << transformStamped_goal << std::endl;
//         tf2::Vector3 translation_goal(transformStamped_goal.transform.translation.x,
//                                         transformStamped_goal.transform.translation.y,
//                                         transformStamped_goal.transform.translation.z);

//         tf2::Quaternion quat_tf_goal;
//         tf2::convert(transformStamped_goal.transform.rotation, quat_tf_goal);
//         quat_tf_goal.normalize();
//         tf2::Transform transform_goal(quat_tf_goal,translation_goal);

//         tf2::Vector3 translation_base_ee(transformStamped_base_to_end.transform.translation.x,transformStamped_base_to_end.transform.translation.y,transformStamped_base_to_end.transform.translation.z);
//         tf2::Quaternion quat_tf_base_end;
//         tf2::convert(transformStamped_base_to_end.transform.rotation, quat_tf_base_end);
//         quat_tf_base_end.normalize();
//         tf2::Transform transform_base_ee(quat_tf_base_end,translation_base_ee);

//         tf2:: Transform transformed_goal_base = transform_base_ee*transform_goal;

//         geometry_msgs::TransformStamped static_transform_goal_base;
//         static_transform_goal_base.header.stamp = ros::Time::now();
//         static_transform_goal_base.header.frame_id = "world";
//         static_transform_goal_base.child_frame_id = "goal_frame";
//         static_transform_goal_base.transform = tf2::toMsg(transformed_goal_base);

//         // check distance
//         geometry_msgs::Vector3 goal_translation = static_transform_goal_base.transform.translation;
//         geometry_msgs::Vector3 end_translation = transformStamped_base_to_end.transform.translation;
//         double distance = sqrt(pow(goal_translation.x - end_translation.x,2)
//                                 + pow(goal_translation.y - end_translation.y,2)
//                                 + pow(goal_translation.z - end_translation.z,2));

       
//         if (distance > 0.06) {
//             // Perform action if the distance is more than 6 cm
//             ROS_WARN("Distance from start is greater than 6 cm.");
//             return pose_got; // previously saved pose goat
//         }
//         else {
//             pose_got.header.frame_id="world";
//             pose_got.header.stamp = ros::Time::now();
//             pose_got.pose.position.x = static_transform_goal_base.transform.translation.x;
//             pose_got.pose.position.y = static_transform_goal_base.transform.translation.y;
//             pose_got.pose.position.z = static_transform_goal_base.transform.translation.z;
//             pose_got.pose.orientation.x = static_transform_goal_base.transform.rotation.x;
//             pose_got.pose.orientation.y = static_transform_goal_base.transform.rotation.y;
//             pose_got.pose.orientation.z = static_transform_goal_base.transform.rotation.z;
//             pose_got.pose.orientation.w = static_transform_goal_base.transform.rotation.w;
//             // std::cout << pose_got << std::endl;

//             return pose_got;
//         }



//     }
// };

// int main(int argc, char **argv)
// {
//     ros::init(argc,argv, "force_controller");
//     ros::NodeHandle nh;
//     dynamic_reconfigure::Server<picobot_control::ForceZConfig> server;
//     dynamic_reconfigure::Server<picobot_control::ForceZConfig>::CallbackType f;
//     ForceController fc = ForceController(&nh);
//     f = boost::bind(&ForceController::callback_dyn_param, fc, _1, _2);
//     server.setCallback(f);
//     ros::spin();
// }







// #include <ros/ros.h>
// #include <geometry_msgs/WrenchStamped.h>
// #include <geometry_msgs/PoseStamped.h>
// #include <geometry_msgs/PointStamped.h>
// #include <tf2_ros/transform_listener.h>
// #include "tf2_geometry_msgs/tf2_geometry_msgs.h"
// #include <tf2/LinearMath/Quaternion.h>
// #include <algorithm>
// #include <cmath>

// class ContactForceControl {
// public:
//   ContactForceControl(ros::NodeHandle& nh)
//   : tfBuffer_(), tfListener_(tfBuffer_), rate_(100.0)
//   {
//     // 力控参数（与你能work的版本数量级一致）
//     nh.param("desired_force", desired_force_, 5.0);   // N
//     nh.param("Kp", Kp_, 1.0);
//     nh.param("Kd", Kd_, 1.0);
//     nh.param("Kf", Kf_, 1000.0);
//     nh.param("dt", dt_, 0.1);
//     nh.param("max_dZ", max_dZ_, 0.00025);             // 0.25 mm/周期
//     nh.param("alpha", alpha_, 0.9);

//     // THz → 旋转映射参数
//     nh.param("k_ang", k_ang_, 150.0);                 // rad/m，把平面误差(米)映射到角度(弧度)
//     nh.param("ang_max", ang_max_, 0.0015);            // rad/周期（≈0.086°）
//     nh.param("deadband_m", deadband_m_, 2e-4);        // 0.2 mm 死区
//     nh.param("thz_timeout", thz_timeout_, 1.0);       // s
//     nh.param("contact_enable_N", contact_enable_N_, 0.3);

//     // 初始 TF：base->ee（与你原版一致）
//     try {
//       T_base_ee_ = tfBuffer_.lookupTransform("iiwa_link_0", "tool_link_ee",
//                                              ros::Time(0), ros::Duration(1.0));
//     } catch (tf2::TransformException &e) {
//       ROS_ERROR("%s", e.what());
//     }

//     // 姿态累计：以当前EE姿态为起点
//     tf2::convert(T_base_ee_.transform.rotation, q_prev_);
//     q_prev_.normalize();

//     // 局部累计变量初始化
//     z_accum_ = 0.0;
//     q_accum_delta_.setRPY(0,0,0); q_accum_delta_.normalize();

//     pub_pose_   = nh.advertise<geometry_msgs::PoseStamped>(
//                     "/iiwa/CartesianImpedance_trajectory_controller/reference_pose", 1);
//     sub_wrench_ = nh.subscribe("/cartesian_wrench_tool_biased", 1,
//                                &ContactForceControl::wrenchCb, this);
//     sub_thz_    = nh.subscribe("/thz_gap_point", 1,
//                                &ContactForceControl::thzCb, this);
//   }

// private:
//   // THz 坐标回调（建议 frame_id=tool_link_ee，单位米）
//   void thzCb(const geometry_msgs::PointStamped::ConstPtr& msg) {
//     try {
//       geometry_msgs::PointStamped p_ee;
//       if (msg->header.frame_id != "tool_link_ee") {
//         p_ee = tfBuffer_.transform(*msg, "tool_link_ee", ros::Duration(0.05));
//       } else {
//         p_ee = *msg;
//       }
//       ex_ = p_ee.point.x;     // EE平面 x 方向误差（m）
//       ey_ = p_ee.point.y;     // EE平面 y 方向误差（m）
//       thz_stamp_ = p_ee.header.stamp;
//       have_thz_ = true;
//     } catch (const tf2::TransformException& e) {
//       ROS_WARN_THROTTLE(1.0, "THz TF failed: %s", e.what());
//     }
//   }

//   // 力回调（主循环）
//   void wrenchCb(const geometry_msgs::WrenchStamped::ConstPtr& msg) {
//     const double Fz = msg->wrench.force.z;
//     const double error_fz = desired_force_ - std::fabs(Fz);

//     if (first_run_) {
//       prev_error_fz_ = error_fz;
//       first_run_ = false;
//       prev_time_ = ros::Time::now();
//     }

//     // 时间步
//     ros::Time now = ros::Time::now();
//     double dt_cb = (now - prev_time_).toSec();
//     prev_time_ = now;
//     if (dt_cb <= 0.0) { rate_.sleep(); return; }

//     // 平滑微分
//     const double dFe = error_fz - prev_error_fz_;
//     smoothed_dFe_ = alpha_ * smoothed_dFe_ + (1.0 - alpha_) * dFe;
//     prev_error_fz_ = error_fz;

//     // 力控位移增量（按你原来成功公式）
//     double dZ = (Kp_/Kf_) * error_fz * dt_ + (Kd_/Kf_) * smoothed_dFe_ * dt_;
//     dZ = std::max(std::min(dZ,  max_dZ_), -max_dZ_);
//     z_accum_ += dZ;  // 关键：累计

//     // THz → 旋转增量（只在接触且不过期时作用）
//     double dRoll = 0.0;   // 绕X
//     double dPitch = 0.0;  // 绕Y
//     const bool thz_fresh  = have_thz_ && ((ros::Time::now() - thz_stamp_).toSec() < thz_timeout_);
//     const bool in_contact = std::fabs(Fz) >= contact_enable_N_;
//     if (thz_fresh && in_contact) {
//       const double norm = std::hypot(ex_, ey_);
//       if (norm > deadband_m_) {
//         // 约定：+ex -> +pitch（朝 +x 低头），+ey -> -roll（朝 +y 低头）
//         const double roll_err  =  -k_ang_ * ey_;
//         const double pitch_err =  k_ang_ * ex_;
//         dRoll  = std::max(std::min(roll_err,  ang_max_), -ang_max_);
//         dPitch = std::max(std::min(pitch_err, ang_max_), -ang_max_);
//       }
//     }

//     // 姿态累计（每周期小转角叠加）
//     tf2::Quaternion q_delta; q_delta.setRPY(dRoll, dPitch, 0.0); q_delta.normalize();
//     q_accum_delta_ = q_delta * q_accum_delta_;  q_accum_delta_.normalize();
//     q_new_         = q_delta * q_prev_;         q_new_.normalize();

//     // 在 EE 局部构造累计目标变换：z_accum_ + q_accum_delta_
//     geometry_msgs::TransformStamped T_goal_ee;
//     T_goal_ee.header.stamp = ros::Time::now();
//     T_goal_ee.header.frame_id = "tool_link_ee";
//     T_goal_ee.child_frame_id  = "goal_point";
//     T_goal_ee.transform.translation.x = 0.0;
//     T_goal_ee.transform.translation.y = 0.0;
//     T_goal_ee.transform.translation.z = z_accum_;
//     T_goal_ee.transform.rotation = tf2::toMsg(q_accum_delta_);

//     // TF 链路：base * goal_ee
//     tf2::Vector3 t_goal(T_goal_ee.transform.translation.x,
//                         T_goal_ee.transform.translation.y,
//                         T_goal_ee.transform.translation.z);
//     tf2::Quaternion q_goal_tf; tf2::convert(T_goal_ee.transform.rotation, q_goal_tf); q_goal_tf.normalize();
//     tf2::Transform TF_goal(q_goal_tf, t_goal);

//     tf2::Vector3 t_base_ee(T_base_ee_.transform.translation.x,
//                            T_base_ee_.transform.translation.y,
//                            T_base_ee_.transform.translation.z);
//     tf2::Quaternion q_base_ee; tf2::convert(T_base_ee_.transform.rotation, q_base_ee); q_base_ee.normalize();
//     tf2::Transform TF_base_ee(q_base_ee, t_base_ee);

//     tf2::Transform TF_goal_in_base = TF_base_ee * TF_goal;

//     geometry_msgs::TransformStamped T_goal_base;
//     T_goal_base.header.stamp = ros::Time::now();
//     T_goal_base.header.frame_id = "world";   // 如需可换成 "iiwa_link_0"
//     T_goal_base.child_frame_id  = "goal_frame";
//     T_goal_base.transform = tf2::toMsg(TF_goal_in_base);

//     // 输出 Pose：位置用TF映射后的累计位置；姿态用累计绝对姿态（与你原风格一致）
//     geometry_msgs::PoseStamped pose_out;
//     pose_out.header.frame_id = "world";
//     pose_out.header.stamp = ros::Time::now();
//     pose_out.pose.position.x = T_goal_base.transform.translation.x;
//     pose_out.pose.position.y = T_goal_base.transform.translation.y;
//     pose_out.pose.position.z = T_goal_base.transform.translation.z;
//     pose_out.pose.orientation = tf2::toMsg(q_new_);

//     pub_pose_.publish(pose_out);

//     // 持久化累计绝对姿态
//     q_prev_ = q_new_;

//     rate_.sleep();
//   }

// private:
//   // 力控参数
//   double desired_force_{5.0}, Kp_{1.0}, Kd_{1.0}, Kf_{1000.0}, dt_{0.1}, max_dZ_{0.00025}, alpha_{0.9};
//   double prev_error_fz_{0.0}, smoothed_dFe_{0.0};
//   bool first_run_{true};
//   ros::Time prev_time_;

//   // THz 输入
//   ros::Subscriber sub_thz_;
//   double ex_{0.0}, ey_{0.0};  // m（EE平面）
//   ros::Time thz_stamp_;
//   bool have_thz_{false};
//   double k_ang_{150.0}, ang_max_{0.0015}, deadband_m_{2e-4}, thz_timeout_{1.0}, contact_enable_N_{0.3};

//   // ROS IO
//   ros::Subscriber sub_wrench_;
//   ros::Publisher  pub_pose_;
//   ros::Rate       rate_;

//   // TF 与姿态累计
//   tf2_ros::Buffer tfBuffer_;
//   tf2_ros::TransformListener tfListener_;
//   geometry_msgs::TransformStamped T_base_ee_;
//   double z_accum_{0.0};
//   tf2::Quaternion q_accum_delta_;  // EE局部累计旋转
//   tf2::Quaternion q_prev_, q_new_; // 绝对姿态累计（保持你原风格）
// };

// int main(int argc, char **argv)
// {
//   ros::init(argc, argv, "contact_force_control");
//   ros::NodeHandle nh("~");     // 私有命名空间：/contact_force_control/*
//   ContactForceControl node(nh);
//   ros::spin();
//   return 0;
// }







// #include <ros/ros.h>
// #include <tf2_ros/static_transform_broadcaster.h>
// #include <geometry_msgs/TransformStamped.h>
// #include <tf2/LinearMath/Quaternion.h>
// #include <tf2_ros/transform_listener.h>
// #include <tf2_geometry_msgs/tf2_geometry_msgs.h>
// #include <message_filters/subscriber.h>
// #include <geometry_msgs/WrenchStamped.h>
// #include <geometry_msgs/PoseStamped.h>
// #include <dynamic_reconfigure/server.h>
// #include <std_msgs/Float64.h>

// #include <cmath>
// #include <algorithm>
// #include <iostream>

// #include "picobot_control/ForceZConfig.h"

// class ForceController {
// private:
//   // --- core state ---
//   double curr_force_{0.0}, error_fz_{0.0}, dFe_{0.0}, dZ_{0.0};

//   // pubs/subs
//   ros::Publisher pose_pub_;
//   ros::Subscriber wrench_sub_;
//   ros::Subscriber desired_force_sub_; // optional runtime update from GUI

//   // transforms & poses
//   geometry_msgs::TransformStamped transformStamped_base_to_end_;
//   geometry_msgs::TransformStamped transformStamped_goal_;
//   geometry_msgs::PoseStamped      pose_got_;

//   // controller params
//   double Kp_ = 1.0;
//   double Kd_ = 1.0;
//   double Kf_ = 1000.0;      // scale position step from force error
//   double prev_error_fz_ = 0.0;
//   bool   first_run_ = true;
//   double alpha_ = 0.9;       // expo smoothing for D
//   double smoothed_dFe_ = 0.0;

//   // desired force (runtime settable)
//   double desired_force_ = 3.0;  // [N]

//   // time bookkeeping for dynamic dt
//   ros::Time last_stamp_;

// public:
//   explicit ForceController(ros::NodeHandle* nh) {
//     // Optional: allow initial desired_force from param server
//     nh->param("desired_force", desired_force_, desired_force_);
//     nh->param("Kp", Kp_, Kp_);
//     nh->param("Kd", Kd_, Kd_);
//     nh->param("Kf", Kf_, Kf_);
//     nh->param("alpha", alpha_, alpha_);

//     // One-shot TF lookup: base -> end-effector
//     tf2_ros::Buffer tfBuffer;
//     tf2_ros::TransformListener tfListener(tfBuffer);
//     try {
//       transformStamped_base_to_end_ = tfBuffer.lookupTransform(
//           "iiwa_link_0", "tool_link_ee", ros::Time(0), ros::Duration(2.0));
//     } catch (tf2::TransformException& ex) {
//       ROS_WARN("TF lookup failed: %s", ex.what());
//     }

//     // publishers / subscribers
//     pose_pub_ = nh->advertise<geometry_msgs::PoseStamped>(
//         "/iiwa/CartesianImpedance_trajectory_controller/reference_pose", 1);

//     wrench_sub_ = nh->subscribe(
//         "/cartesian_wrench_tool_biased", 10,
//         &ForceController::wrenchCallback, this);

//     // Optional interface: runtime change desired force via topic (from GUI)
//     desired_force_sub_ = nh->subscribe(
//         "/force_controller/desired_force", 10,
//         &ForceController::desiredForceCb, this);

//     // init goal frame (tool frame origin initially)
//     transformStamped_goal_.header.frame_id = "tool_link_ee";
//     transformStamped_goal_.child_frame_id  = "goal_point";
//     transformStamped_goal_.transform.translation.x = 0.0;
//     transformStamped_goal_.transform.translation.y = 0.0;
//     transformStamped_goal_.transform.translation.z = 0.0;
//     transformStamped_goal_.transform.rotation.x = 0.0;
//     transformStamped_goal_.transform.rotation.y = 0.0;
//     transformStamped_goal_.transform.rotation.z = 0.0;
//     transformStamped_goal_.transform.rotation.w = 1.0;
//   }

//   // dynamic_reconfigure callback (sets desired_force_ at runtime)
//   void callback_dyn_param(picobot_control::ForceZConfig& config, uint32_t /*level*/) {
//     desired_force_ = config.desired_force;
//     smoothed_dFe_ = 0.0;           // gentle reset of D term to avoid spikes
//     // prev_error_fz_ = 0.0;       // optional: uncomment if you prefer full reset
//   }

//   // Optional topic interface for GUI-driven updates
//   void desiredForceCb(const std_msgs::Float64::ConstPtr& msg) {
//     desired_force_ = msg->data;
//     smoothed_dFe_ = 0.0;
//   }

//   void wrenchCallback(const geometry_msgs::WrenchStamped& force_msg) {
//     // dynamic dt from message stamp
//     ros::Time now = force_msg.header.stamp.isZero() ? ros::Time::now() : force_msg.header.stamp;
//     double dt = 0.1;  // fallback
//     if (!last_stamp_.isZero()) {
//       dt = std::max(1e-3, (now - last_stamp_).toSec());
//     }
//     last_stamp_ = now;

//     curr_force_ = force_msg.wrench.force.z;

//     // Use magnitude for contact intensity; if you need directional control, remove fabs
//     error_fz_ = desired_force_ - std::fabs(curr_force_);

//     if (first_run_) {
//       prev_error_fz_ = error_fz_;
//       first_run_ = false;
//     }

//     dFe_ = error_fz_ - prev_error_fz_;
//     smoothed_dFe_ = alpha_ * smoothed_dFe_ + (1.0 - alpha_) * dFe_;
//     prev_error_fz_ = error_fz_;

//     dZ_ = (Kp_ / Kf_) * error_fz_ * dt + (Kd_ / Kf_) * smoothed_dFe_ * dt;

//     // step clamp (safety)
//     const double max_dZ = 0.00025; // 0.25 mm per iteration
//     if (std::fabs(dZ_) > max_dZ) {
//       dZ_ = std::copysign(max_dZ, dZ_);
//     }

//     geometry_msgs::PoseStamped pose = update_pose(dZ_);
//     pose_pub_.publish(pose);
//   }

//   geometry_msgs::PoseStamped update_pose(double dZ) {
//     transformStamped_goal_.header.stamp = ros::Time::now();

//     // accumulate goal in tool frame (move along tool Z)
//     transformStamped_goal_.transform.translation.z += dZ;

//     // Convert goal (tool frame) to base/world frame: T_base^ee * T_ee^goal
//     tf2::Vector3 t_goal(
//         transformStamped_goal_.transform.translation.x,
//         transformStamped_goal_.transform.translation.y,
//         transformStamped_goal_.transform.translation.z);

//     tf2::Quaternion q_goal;
//     tf2::fromMsg(transformStamped_goal_.transform.rotation, q_goal);
//     q_goal.normalize();
//     tf2::Transform T_ee_goal(q_goal, t_goal);

//     tf2::Vector3 t_base_ee(
//         transformStamped_base_to_end_.transform.translation.x,
//         transformStamped_base_to_end_.transform.translation.y,
//         transformStamped_base_to_end_.transform.translation.z);

//     tf2::Quaternion q_base_ee;
//     tf2::fromMsg(transformStamped_base_to_end_.transform.rotation, q_base_ee);
//     q_base_ee.normalize();
//     tf2::Transform T_base_ee(q_base_ee, t_base_ee);

//     tf2::Transform T_base_goal = T_base_ee * T_ee_goal;

//     geometry_msgs::TransformStamped goal_in_base;
//     goal_in_base.header.stamp = ros::Time::now();
//     goal_in_base.header.frame_id = "world";  // keep as in your original code
//     goal_in_base.child_frame_id  = "goal_frame";
//     goal_in_base.transform = tf2::toMsg(T_base_goal);

//     // safety: do not exceed 6 cm from the start
//     geometry_msgs::Vector3 g = goal_in_base.transform.translation;
//     geometry_msgs::Vector3 e = transformStamped_base_to_end_.transform.translation;
//     double distance = std::sqrt(std::pow(g.x - e.x, 2) +
//                                 std::pow(g.y - e.y, 2) +
//                                 std::pow(g.z - e.z, 2));

//     if (distance > 0.06) {
//       ROS_WARN_THROTTLE(1.0, "Distance from start exceeds 6 cm — holding last pose.");
//       return pose_got_; // return last valid pose
//     } else {
//       pose_got_.header.frame_id = "world";
//       pose_got_.header.stamp = ros::Time::now();
//       pose_got_.pose.position.x = goal_in_base.transform.translation.x;
//       pose_got_.pose.position.y = goal_in_base.transform.translation.y;
//       pose_got_.pose.position.z = goal_in_base.transform.translation.z;
//       pose_got_.pose.orientation = goal_in_base.transform.rotation;
//       return pose_got_;
//     }
//   }
// };

// int main(int argc, char** argv) {
//   ros::init(argc, argv, "force_controller");
//   ros::NodeHandle nh;

//   ForceController fc(&nh);

//   // dynamic_reconfigure server
//   dynamic_reconfigure::Server<picobot_control::ForceZConfig> server;
//   dynamic_reconfigure::Server<picobot_control::ForceZConfig>::CallbackType f;
//   f = boost::bind(&ForceController::callback_dyn_param, &fc, _1, _2); // pass pointer (not copy)
//   server.setCallback(f);

//   ros::spin();
//   return 0;
// }



// force_controller.cpp (ROS1)
// Timer-driven force controller with runtime-tunable parameters via dynamic_reconfigure
// and optional GUI topic inputs.

// Runtime tuning (no recompiling, after you extend ForceZ.cfg once):
// - desired_force [N]
// - max_dZ [m per tick]
// - control_rate_hz [Hz]
// - Kp, Kd, Kf, alpha
// - use_abs_force

// Optional topic inputs (also runtime):
// - /force_controller/desired_force  (std_msgs/Float64)
// - /force_controller/max_dZ         (std_msgs/Float64)
// - /force_controller/control_rate_hz(std_msgs/Float64)









// #include <ros/ros.h>
// #include <tf2_ros/transform_listener.h>
// #include <tf2_geometry_msgs/tf2_geometry_msgs.h>

// #include <geometry_msgs/WrenchStamped.h>
// #include <geometry_msgs/PoseStamped.h>
// #include <geometry_msgs/TransformStamped.h>

// #include <dynamic_reconfigure/server.h>
// #include "picobot_control/ForceZConfig.h"

// #include <cmath>
// #include <algorithm>

// // timer-driven controller
// class ForceController {
// private:
//   ros::Publisher  pose_pub_;
//   ros::Subscriber wrench_sub_;
//   ros::Timer      ctrl_timer_;

//   // dynamic_reconfigure server
//   dynamic_reconfigure::Server<picobot_control::ForceZConfig> dr_server_;

//   // TF: base -> ee
//   geometry_msgs::TransformStamped T_base_ee_;

//   // internal goal in tool frame (z accumulates)
//   geometry_msgs::TransformStamped T_ee_goal_;

//   // last published pose
//   geometry_msgs::PoseStamped last_pose_pub_;

//   // latest wrench
//   geometry_msgs::WrenchStamped last_wrench_;
//   bool wrench_ready_ = false;

//   // params
//   double desired_force_ = 2.0;   // runtime via rqt_reconfigure
//   double Kp_ = 1.0;
//   double Kd_ = 1.0;
//   double Kf_ = 800.0;
//   double alpha_ = 0.9;
//   bool   use_abs_force_ = true;

//   // speed-related: startup only via rosparam (yaml/launch)
//   double control_rate_hz_ = 100.0;
//   double max_dZ_ = 0.00002; // m/tick

//   // controller states
//   double prev_error_fz_ = 0.0;
//   double smoothed_dFe_  = 0.0;
//   bool   first_run_     = true;

// public:
//   explicit ForceController(ros::NodeHandle& nh, ros::NodeHandle& pnh) {
//     // read startup params (set before launch via yaml/launch)
//     pnh.param("control_rate_hz", control_rate_hz_, control_rate_hz_);
//     pnh.param("max_dZ",          max_dZ_,          max_dZ_);
//     pnh.param("Kp",              Kp_,              Kp_);
//     pnh.param("Kd",              Kd_,              Kd_);
//     pnh.param("Kf",              Kf_,              Kf_);
//     pnh.param("alpha",           alpha_,           alpha_);
//     pnh.param("use_abs_force",   use_abs_force_,   use_abs_force_);

//     control_rate_hz_ = std::max(10.0, control_rate_hz_);
//     max_dZ_ = std::max(0.0, max_dZ_);

//     // one-shot TF lookup: iiwa_link_0 -> tool_link_ee
//     tf2_ros::Buffer tfBuffer;
//     tf2_ros::TransformListener tfListener(tfBuffer);
//     try {
//       T_base_ee_ = tfBuffer.lookupTransform(
//           "iiwa_link_0", "tool_link_ee", ros::Time(0), ros::Duration(2.0));
//     } catch (tf2::TransformException& ex) {
//       ROS_WARN("TF lookup failed: %s", ex.what());
//     }

//     pose_pub_ = nh.advertise<geometry_msgs::PoseStamped>(
//         "/iiwa/CartesianImpedance_trajectory_controller/reference_pose", 1);

//     wrench_sub_ = nh.subscribe(
//         "/cartesian_wrench_tool_biased", 50,
//         &ForceController::wrenchCb, this);

//     // init goal transform in tool frame
//     T_ee_goal_.header.frame_id = "tool_link_ee";
//     T_ee_goal_.child_frame_id  = "goal_point";
//     T_ee_goal_.transform.translation.x = 0.0;
//     T_ee_goal_.transform.translation.y = 0.0;
//     T_ee_goal_.transform.translation.z = 0.0;
//     T_ee_goal_.transform.rotation.x = 0.0;
//     T_ee_goal_.transform.rotation.y = 0.0;
//     T_ee_goal_.transform.rotation.z = 0.0;
//     T_ee_goal_.transform.rotation.w = 1.0;

//     // dynamic_reconfigure: only desired_force (from ForceZ.cfg)
//     dynamic_reconfigure::Server<picobot_control::ForceZConfig>::CallbackType f;
//     f = boost::bind(&ForceController::dynCb, this, _1, _2);
//     dr_server_.setCallback(f);

//     // start control timer
//     ctrl_timer_ = nh.createTimer(
//         ros::Duration(1.0 / control_rate_hz_),
//         &ForceController::controlTick, this);

//     ROS_INFO("force_controller up. desired_force=%.3f N (rqt), rate=%.1f Hz, max_dZ=%.6g m/tick",
//              desired_force_, control_rate_hz_, max_dZ_);
//     ROS_INFO("speed upper bound approx: %.3f mm/s",
//              (max_dZ_ * control_rate_hz_) * 1000.0);
//   }

//   void dynCb(picobot_control::ForceZConfig& cfg, uint32_t /*level*/) {
//     desired_force_ = cfg.desired_force;
//     smoothed_dFe_ = 0.0; // avoid D spike when changing setpoint
//   }

//   void wrenchCb(const geometry_msgs::WrenchStamped& msg) {
//     last_wrench_ = msg;
//     wrench_ready_ = true;
//   }

//   void controlTick(const ros::TimerEvent&) {
//     if (!wrench_ready_) return;

//     const double dt = 1.0 / control_rate_hz_;

//     const double Fz = last_wrench_.wrench.force.z;
//     const double measured = use_abs_force_ ? std::fabs(Fz) : Fz;

//     double e = desired_force_ - measured;

//     if (first_run_) {
//       prev_error_fz_ = e;
//       first_run_ = false;
//     }

//     double de = e - prev_error_fz_;
//     smoothed_dFe_ = alpha_ * smoothed_dFe_ + (1.0 - alpha_) * de;
//     prev_error_fz_ = e;

//     double raw_dZ = (Kp_ / Kf_) * e * dt + (Kd_ / Kf_) * smoothed_dFe_ * dt;
//     double dZ = raw_dZ;

//     if (std::fabs(dZ) > max_dZ_) dZ = std::copysign(max_dZ_, dZ);

//     // accumulate goal in tool frame
//     T_ee_goal_.header.stamp = ros::Time::now();
//     T_ee_goal_.transform.translation.z += dZ;

//     // T_base_goal = T_base_ee * T_ee_goal
//     tf2::Vector3 t_goal(
//         T_ee_goal_.transform.translation.x,
//         T_ee_goal_.transform.translation.y,
//         T_ee_goal_.transform.translation.z);
//     tf2::Quaternion q_goal;
//     tf2::fromMsg(T_ee_goal_.transform.rotation, q_goal);
//     q_goal.normalize();
//     tf2::Transform T_ee_goal_tf(q_goal, t_goal);

//     tf2::Vector3 t_base_ee(
//         T_base_ee_.transform.translation.x,
//         T_base_ee_.transform.translation.y,
//         T_base_ee_.transform.translation.z);
//     tf2::Quaternion q_base_ee;
//     tf2::fromMsg(T_base_ee_.transform.rotation, q_base_ee);
//     q_base_ee.normalize();
//     tf2::Transform T_base_ee_tf(q_base_ee, t_base_ee);

//     tf2::Transform T_base_goal_tf = T_base_ee_tf * T_ee_goal_tf;

//     geometry_msgs::TransformStamped goal_in_base;
//     goal_in_base.header.stamp = ros::Time::now();
//     goal_in_base.header.frame_id = "world";
//     goal_in_base.child_frame_id  = "goal_frame";
//     goal_in_base.transform = tf2::toMsg(T_base_goal_tf);

//     // safety: do not exceed 6 cm from start
//     geometry_msgs::Vector3 g = goal_in_base.transform.translation;
//     geometry_msgs::Vector3 epos = T_base_ee_.transform.translation;
//     double distance = std::sqrt(std::pow(g.x - epos.x, 2) +
//                                 std::pow(g.y - epos.y, 2) +
//                                 std::pow(g.z - epos.z, 2));

//     if (distance <= 0.06) {
//       last_pose_pub_.header.frame_id = "world";
//       last_pose_pub_.header.stamp    = ros::Time::now();
//       last_pose_pub_.pose.position.x = goal_in_base.transform.translation.x;
//       last_pose_pub_.pose.position.y = goal_in_base.transform.translation.y;
//       last_pose_pub_.pose.position.z = goal_in_base.transform.translation.z;
//       last_pose_pub_.pose.orientation = goal_in_base.transform.rotation;
//     } else {
//       ROS_WARN_THROTTLE(1.0, "Distance from start exceeds 6 cm, holding pose.");
//     }

//     pose_pub_.publish(last_pose_pub_);
//   }
// };

// int main(int argc, char** argv) {
//   ros::init(argc, argv, "force_controller");
//   ros::NodeHandle nh;
//   ros::NodeHandle pnh("~"); // private params: ~max_dZ, ~control_rate_hz
//   ForceController fc(nh, pnh);
//   ros::spin();
//   return 0;
// }




#include <ros/ros.h>
#include <tf2_ros/transform_listener.h>
#include <tf2_geometry_msgs/tf2_geometry_msgs.h>

#include <geometry_msgs/WrenchStamped.h>
#include <geometry_msgs/PoseStamped.h>
#include <geometry_msgs/PointStamped.h>
#include <geometry_msgs/TransformStamped.h>
#include <std_msgs/String.h>

#include <dynamic_reconfigure/server.h>
#include "picobot_control/ForceZConfig.h"

#include <cmath>
#include <algorithm>
#include <sstream>

// timer-driven controller
class ForceController {
private:
  static constexpr int ORIENTATION_OFF = 0;
  static constexpr int ORIENTATION_THZ = 1;
  static constexpr int ORIENTATION_FORCE_XY = 2;

  ros::Publisher  pose_pub_;
  ros::Publisher  thz_status_pub_;
  ros::Subscriber wrench_sub_;
  ros::Subscriber thz_sub_;
  ros::Timer      ctrl_timer_;

  // dynamic_reconfigure server
  dynamic_reconfigure::Server<picobot_control::ForceZConfig> dr_server_;

  // TF: base -> ee
  tf2_ros::Buffer tf_buffer_;
  tf2_ros::TransformListener tf_listener_;
  geometry_msgs::TransformStamped T_base_ee_;

  // internal goal in tool frame (z accumulates)
  geometry_msgs::TransformStamped T_ee_goal_;

  // last published pose
  geometry_msgs::PoseStamped last_pose_pub_;

  // latest wrench
  geometry_msgs::WrenchStamped last_wrench_;
  bool wrench_ready_ = false;

  // controller params
  double desired_force_ = 3.0;   // manual mode target force, runtime via rqt_reconfigure
  double Kp_ = 1.0;
  double Kd_ = 1.0;
  double Kf_ = 800.0;
  double alpha_ = 0.9;
  bool   use_abs_force_ = true;

  // automatic force ramp params, runtime via rqt_reconfigure
  bool   auto_ramp_force_ = true;
  double ramp_start_force_ = 0.0;
  double ramp_max_force_ = 5.0;
  double force_ramp_rate_ = 0.2;     // N/s
  double current_ramp_force_ = 0.0;
  bool   ramp_initialized_ = false;
  bool   ramp_waiting_for_wrench_ = false;
  double ramp_start_margin_ = 0.05;   // N
  double ramp_control_scale_ = 0.1;

  // optional roll/pitch orientation correction
  int    orientation_mode_ = ORIENTATION_OFF;
  bool   enable_thz_orientation_ = false;

  // THz gap-based orientation correction
  double thz_ex_ = 0.0;
  double thz_ey_ = 0.0;
  ros::Time thz_last_msg_stamp_;
  ros::Time thz_stamp_;
  bool   have_thz_ = false;
  bool   thz_target_ready_ = false;
  bool   thz_target_reached_ = false;
  tf2::Quaternion thz_target_rotation_;
  double thz_k_ang_ = 60.0;           // rad/m
  double thz_ang_max_ = 0.0005;       // rad/tick
  double thz_deadband_m_ = 0.0002;    // m
  double thz_timeout_ = 5.0;          // s
  double thz_contact_enable_N_ = 0.3; // N
  ros::Time last_thz_status_stamp_;

  // lateral-force-based orientation correction
  double force_xy_fx_ = 0.0;
  double force_xy_fy_ = 0.0;
  bool   force_xy_filter_ready_ = false;
  double force_xy_k_ang_ = 0.00005;          // rad / N / tick
  double force_xy_ang_max_ = 0.0005;         // rad / tick
  double force_xy_deadband_N_ = 0.02;        // N
  double force_xy_contact_enable_N_ = 0.3;   // N
  double force_xy_filter_alpha_ = 0.8;
  double force_xy_total_angle_limit_ = 0.10; // rad
  bool   force_xy_swap_axes_ = false;
  bool   force_xy_reverse_roll_ = false;
  bool   force_xy_reverse_pitch_ = false;
  tf2::Quaternion force_xy_limit_baseline_;
  bool   force_xy_limit_baseline_ready_ = false;

  // timing and speed limit
  double control_rate_hz_ = 100.0;
  double max_dZ_ = 0.00002; // m/tick
  double max_travel_m_ = 0.12; // m; 0 disables the travel guard

  // controller states
  double prev_error_fz_ = 0.0;
  double smoothed_dFe_  = 0.0;
  bool   first_run_     = true;

private:
  double clampForce(double value) {
    return std::max(0.0, std::min(5.0, value));
  }

  void resetDerivativeTerm() {
    prev_error_fz_ = 0.0;
    smoothed_dFe_ = 0.0;
    first_run_ = true;
  }

  void publishThzStatus(const std::string& text, bool throttle = false) {
    const ros::Time now = ros::Time::now();
    if (
        throttle
        && !last_thz_status_stamp_.isZero()
        && (now - last_thz_status_stamp_).toSec() < 0.5) {
      return;
    }
    last_thz_status_stamp_ = now;
    std_msgs::String msg;
    msg.data = text;
    thz_status_pub_.publish(msg);
  }

  static const char* orientationModeName(int mode) {
    switch (mode) {
      case ORIENTATION_THZ:
        return "THz";
      case ORIENTATION_FORCE_XY:
        return "Force XY";
      default:
        return "Off";
    }
  }

  static double shortestQuaternionAngle(
      const tf2::Quaternion& current,
      tf2::Quaternion* target) {
    double dot = current.x() * target->x()
        + current.y() * target->y()
        + current.z() * target->z()
        + current.w() * target->w();
    if (dot < 0.0) {
      *target = tf2::Quaternion(
          -target->x(),
          -target->y(),
          -target->z(),
          -target->w());
      dot = -dot;
    }
    dot = std::max(-1.0, std::min(1.0, dot));
    return 2.0 * std::acos(dot);
  }

  void clearThzTarget() {
    have_thz_ = false;
    thz_target_ready_ = false;
    thz_target_reached_ = false;
  }

  void resetForceXYLimitBaseline(const std::string& status_text) {
    tf2::Quaternion q_current;
    tf2::fromMsg(T_ee_goal_.transform.rotation, q_current);
    q_current.normalize();
    force_xy_limit_baseline_ = q_current;
    force_xy_limit_baseline_.normalize();
    force_xy_limit_baseline_ready_ = true;

    if (!status_text.empty()) {
      publishThzStatus(status_text);
    }
  }

  void applyForceXYOrientation(double measured_force_z) {
    if (measured_force_z < force_xy_contact_enable_N_) {
      force_xy_filter_ready_ = false;
      std::ostringstream status;
      status << "Force XY waiting: force " << measured_force_z
             << " N is below threshold " << force_xy_contact_enable_N_
             << " N";
      publishThzStatus(status.str(), true);
      return;
    }

    const double raw_fx = last_wrench_.wrench.force.x;
    const double raw_fy = last_wrench_.wrench.force.y;

    if (!force_xy_filter_ready_) {
      force_xy_fx_ = raw_fx;
      force_xy_fy_ = raw_fy;
      force_xy_filter_ready_ = true;
    } else {
      const double alpha = std::max(
          0.0, std::min(0.99, force_xy_filter_alpha_));
      force_xy_fx_ = alpha * force_xy_fx_ + (1.0 - alpha) * raw_fx;
      force_xy_fy_ = alpha * force_xy_fy_ + (1.0 - alpha) * raw_fy;
    }

    const double mapped_x = force_xy_swap_axes_ ? force_xy_fy_ : force_xy_fx_;
    const double mapped_y = force_xy_swap_axes_ ? force_xy_fx_ : force_xy_fy_;
    const double lateral_norm = std::hypot(mapped_x, mapped_y);

    if (lateral_norm <= force_xy_deadband_N_) {
      std::ostringstream status;
      status << "Force XY waiting: |Fxy|=" << lateral_norm
             << " N is inside deadband " << force_xy_deadband_N_ << " N";
      publishThzStatus(status.str(), true);
      return;
    }

    double roll_step = -force_xy_k_ang_ * mapped_y;
    double pitch_step = force_xy_k_ang_ * mapped_x;

    if (force_xy_reverse_roll_) {
      roll_step = -roll_step;
    }
    if (force_xy_reverse_pitch_) {
      pitch_step = -pitch_step;
    }

    if (std::fabs(roll_step) > force_xy_ang_max_) {
      roll_step = std::copysign(force_xy_ang_max_, roll_step);
    }
    if (std::fabs(pitch_step) > force_xy_ang_max_) {
      pitch_step = std::copysign(force_xy_ang_max_, pitch_step);
    }

    if (force_xy_ang_max_ <= 0.0 || force_xy_k_ang_ <= 0.0) {
      publishThzStatus(
          "Force XY waiting: angular gain or speed is zero",
          true);
      return;
    }

    tf2::Quaternion q_current;
    tf2::fromMsg(T_ee_goal_.transform.rotation, q_current);
    q_current.normalize();
    if (!force_xy_limit_baseline_ready_) {
      force_xy_limit_baseline_ = q_current;
      force_xy_limit_baseline_.normalize();
      force_xy_limit_baseline_ready_ = true;
    }

    tf2::Quaternion q_delta;
    q_delta.setRPY(roll_step, pitch_step, 0.0);
    q_delta.normalize();

    tf2::Quaternion q_updated = q_delta * q_current;
    q_updated.normalize();

    tf2::Quaternion q_candidate = q_updated;
    const double total_angle = shortestQuaternionAngle(
        force_xy_limit_baseline_,
        &q_candidate);
    if (total_angle > force_xy_total_angle_limit_) {
      std::ostringstream status;
      status << "Force XY held: relative angle " << total_angle
             << " rad exceeds limit " << force_xy_total_angle_limit_
             << " rad";
      publishThzStatus(status.str(), true);
      return;
    }

    T_ee_goal_.transform.rotation = tf2::toMsg(q_updated);

    std::ostringstream status;
    status << "Force XY active: Fx=" << force_xy_fx_
           << " N, Fy=" << force_xy_fy_
           << " N, roll_step=" << roll_step
           << " rad, pitch_step=" << pitch_step
           << " rad, relative_angle=" << total_angle
           << " rad";
    publishThzStatus(status.str(), true);
  }

public:
  explicit ForceController(ros::NodeHandle& nh, ros::NodeHandle& pnh)
      : tf_listener_(tf_buffer_) {
    // read startup params (set before launch via yaml/launch)
    pnh.param("control_rate_hz", control_rate_hz_, control_rate_hz_);
    pnh.param("max_dZ",          max_dZ_,          max_dZ_);
    pnh.param("max_travel_m",    max_travel_m_,    max_travel_m_);
    pnh.param("Kp",              Kp_,              Kp_);
    pnh.param("Kd",              Kd_,              Kd_);
    pnh.param("Kf",              Kf_,              Kf_);
    pnh.param("alpha",           alpha_,           alpha_);
    pnh.param("use_abs_force",   use_abs_force_,   use_abs_force_);
    pnh.param("desired_force", desired_force_, desired_force_);
    pnh.param("auto_ramp_force", auto_ramp_force_, auto_ramp_force_);
    pnh.param("ramp_start_force", ramp_start_force_, ramp_start_force_);
    pnh.param("ramp_max_force", ramp_max_force_, ramp_max_force_);
    pnh.param("force_ramp_rate", force_ramp_rate_, force_ramp_rate_);
    pnh.param("ramp_start_margin", ramp_start_margin_, ramp_start_margin_);
    pnh.param("ramp_control_scale", ramp_control_scale_, ramp_control_scale_);
    pnh.param("orientation_mode", orientation_mode_, orientation_mode_);
    pnh.param(
        "enable_thz_orientation",
        enable_thz_orientation_,
        enable_thz_orientation_);
    pnh.param("thz_k_ang", thz_k_ang_, thz_k_ang_);
    pnh.param("thz_ang_max", thz_ang_max_, thz_ang_max_);
    pnh.param("thz_deadband_m", thz_deadband_m_, thz_deadband_m_);
    pnh.param("thz_timeout", thz_timeout_, thz_timeout_);
    pnh.param(
        "thz_contact_enable_N",
        thz_contact_enable_N_,
        thz_contact_enable_N_);
    pnh.param("force_xy_k_ang", force_xy_k_ang_, force_xy_k_ang_);
    pnh.param("force_xy_ang_max", force_xy_ang_max_, force_xy_ang_max_);
    pnh.param(
        "force_xy_deadband_N",
        force_xy_deadband_N_,
        force_xy_deadband_N_);
    pnh.param(
        "force_xy_contact_enable_N",
        force_xy_contact_enable_N_,
        force_xy_contact_enable_N_);
    pnh.param(
        "force_xy_filter_alpha",
        force_xy_filter_alpha_,
        force_xy_filter_alpha_);
    pnh.param(
        "force_xy_total_angle_limit",
        force_xy_total_angle_limit_,
        force_xy_total_angle_limit_);
    pnh.param("force_xy_swap_axes", force_xy_swap_axes_, force_xy_swap_axes_);
    pnh.param(
        "force_xy_reverse_roll",
        force_xy_reverse_roll_,
        force_xy_reverse_roll_);
    pnh.param(
        "force_xy_reverse_pitch",
        force_xy_reverse_pitch_,
        force_xy_reverse_pitch_);

    control_rate_hz_ = std::max(10.0, control_rate_hz_);
    max_dZ_ = std::max(0.0, max_dZ_);
    max_travel_m_ = std::max(0.0, max_travel_m_);
    ramp_start_margin_ = std::max(0.0, ramp_start_margin_);
    ramp_control_scale_ = std::max(0.01, std::min(1.0, ramp_control_scale_));
    orientation_mode_ = std::max(
        ORIENTATION_OFF,
        std::min(ORIENTATION_FORCE_XY, orientation_mode_));
    if (enable_thz_orientation_ && orientation_mode_ == ORIENTATION_OFF) {
      orientation_mode_ = ORIENTATION_THZ;
    }
    enable_thz_orientation_ = (orientation_mode_ == ORIENTATION_THZ);
    force_xy_k_ang_ = std::max(0.0, force_xy_k_ang_);
    force_xy_ang_max_ = std::max(0.0, force_xy_ang_max_);
    force_xy_deadband_N_ = std::max(0.0, force_xy_deadband_N_);
    force_xy_contact_enable_N_ = std::max(0.0, force_xy_contact_enable_N_);
    force_xy_filter_alpha_ = std::max(
        0.0, std::min(0.99, force_xy_filter_alpha_));
    force_xy_total_angle_limit_ = std::max(0.0, force_xy_total_angle_limit_);

    // one-shot TF lookup: iiwa_link_0 -> tool_link_ee
    try {
      T_base_ee_ = tf_buffer_.lookupTransform(
          "iiwa_link_0", "tool_link_ee", ros::Time(0), ros::Duration(2.0));
    } catch (tf2::TransformException& ex) {
      ROS_WARN("TF lookup failed: %s", ex.what());
    }

    pose_pub_ = nh.advertise<geometry_msgs::PoseStamped>(
        "/iiwa/CartesianImpedance_trajectory_controller/reference_pose", 1);
    thz_status_pub_ = pnh.advertise<std_msgs::String>(
        "thz_status", 1, true);

    wrench_sub_ = nh.subscribe(
        "/cartesian_wrench_tool_biased", 50,
        &ForceController::wrenchCb, this);
    thz_sub_ = nh.subscribe(
        "/thz_gap_point", 1,
        &ForceController::thzCb, this);

    // init goal transform in tool frame
    T_ee_goal_.header.frame_id = "tool_link_ee";
    T_ee_goal_.child_frame_id  = "goal_point";
    T_ee_goal_.transform.translation.x = 0.0;
    T_ee_goal_.transform.translation.y = 0.0;
    T_ee_goal_.transform.translation.z = 0.0;
    T_ee_goal_.transform.rotation.x = 0.0;
    T_ee_goal_.transform.rotation.y = 0.0;
    T_ee_goal_.transform.rotation.z = 0.0;
    T_ee_goal_.transform.rotation.w = 1.0;
    thz_target_rotation_.setRPY(0.0, 0.0, 0.0);
    thz_target_rotation_.normalize();
    force_xy_limit_baseline_.setRPY(0.0, 0.0, 0.0);
    force_xy_limit_baseline_.normalize();

    last_pose_pub_.header.frame_id = "world";
    last_pose_pub_.pose.position.x = T_base_ee_.transform.translation.x;
    last_pose_pub_.pose.position.y = T_base_ee_.transform.translation.y;
    last_pose_pub_.pose.position.z = T_base_ee_.transform.translation.z;
    last_pose_pub_.pose.orientation = T_base_ee_.transform.rotation;

    // dynamic_reconfigure
    dynamic_reconfigure::Server<picobot_control::ForceZConfig>::CallbackType f;
    f = boost::bind(&ForceController::dynCb, this, _1, _2);
    dr_server_.setCallback(f);

    // start control timer
    ctrl_timer_ = nh.createTimer(
        ros::Duration(1.0 / control_rate_hz_),
        &ForceController::controlTick, this);

    ROS_INFO(
        "force_controller up. rate=%.1f Hz, max_dZ=%.6g m/tick, "
        "max_travel=%s",
        control_rate_hz_,
        max_dZ_,
        max_travel_m_ > 0.0
            ? (std::to_string(max_travel_m_) + " m").c_str()
            : "disabled");
    ROS_INFO("speed upper bound approx: %.3f mm/s",
             (max_dZ_ * control_rate_hz_) * 1000.0);
    ROS_INFO("orientation mode: %s", orientationModeName(orientation_mode_));
  }

  void dynCb(picobot_control::ForceZConfig& cfg, uint32_t /*level*/) {
    const bool was_auto = auto_ramp_force_;
    const bool was_thz_enabled = enable_thz_orientation_;
    const int was_orientation_mode = orientation_mode_;

    desired_force_ = clampForce(cfg.desired_force);

    auto_ramp_force_ = cfg.auto_ramp_force;
    ramp_start_force_ = clampForce(cfg.ramp_start_force);
    ramp_max_force_ = clampForce(cfg.ramp_max_force);
    force_ramp_rate_ = std::max(0.0, cfg.force_ramp_rate);
    ramp_start_margin_ = std::max(0.0, cfg.ramp_start_margin);
    ramp_control_scale_ = std::max(
        0.01, std::min(1.0, cfg.ramp_control_scale));
    max_dZ_ = std::max(0.0, cfg.max_dZ);
    max_travel_m_ = std::max(0.0, cfg.max_travel_m);
    int requested_orientation_mode = std::max(
        ORIENTATION_OFF,
        std::min(ORIENTATION_FORCE_XY, cfg.orientation_mode));
    if (cfg.enable_thz_orientation
        && requested_orientation_mode == ORIENTATION_OFF) {
      requested_orientation_mode = ORIENTATION_THZ;
    }
    if (cfg.enable_thz_orientation != was_thz_enabled) {
      if (cfg.enable_thz_orientation) {
        requested_orientation_mode = ORIENTATION_THZ;
      } else if (requested_orientation_mode == ORIENTATION_THZ) {
        requested_orientation_mode = ORIENTATION_OFF;
      }
    }
    orientation_mode_ = requested_orientation_mode;
    enable_thz_orientation_ = (orientation_mode_ == ORIENTATION_THZ);
    cfg.orientation_mode = orientation_mode_;
    cfg.enable_thz_orientation = enable_thz_orientation_;
    thz_k_ang_ = std::max(0.0, cfg.thz_k_ang);
    thz_ang_max_ = std::max(0.0, cfg.thz_ang_max);
    thz_deadband_m_ = std::max(0.0, cfg.thz_deadband_m);
    thz_timeout_ = std::max(0.0, cfg.thz_timeout);
    thz_contact_enable_N_ = std::max(0.0, cfg.thz_contact_enable_N);
    force_xy_k_ang_ = std::max(0.0, cfg.force_xy_k_ang);
    force_xy_ang_max_ = std::max(0.0, cfg.force_xy_ang_max);
    force_xy_deadband_N_ = std::max(0.0, cfg.force_xy_deadband_N);
    force_xy_contact_enable_N_ = std::max(0.0, cfg.force_xy_contact_enable_N);
    force_xy_filter_alpha_ = std::max(
        0.0, std::min(0.99, cfg.force_xy_filter_alpha));
    force_xy_total_angle_limit_ = std::max(
        0.0, cfg.force_xy_total_angle_limit);
    force_xy_swap_axes_ = cfg.force_xy_swap_axes;
    force_xy_reverse_roll_ = cfg.force_xy_reverse_roll;
    force_xy_reverse_pitch_ = cfg.force_xy_reverse_pitch;
    if (cfg.force_xy_reset_limit) {
      resetForceXYLimitBaseline("Force XY limit baseline reset");
      cfg.force_xy_reset_limit = false;
    }

    // make sure max >= start
    if (ramp_max_force_ < ramp_start_force_) {
      ramp_max_force_ = ramp_start_force_;
    }

    // The effective ramp start depends on the first measured force. Deferring
    // initialization prevents a zero target from commanding an initial
    // retraction when the sensor has a small positive residual.
    if (auto_ramp_force_ && (!was_auto || !ramp_initialized_)) {
      ramp_initialized_ = false;
      ramp_waiting_for_wrench_ = true;
      resetDerivativeTerm();

      ROS_INFO(
          "Auto force ramp enabled: requested_start=%.3f N, max=%.3f N, "
          "rate=%.3f N/s, control_scale=%.3f",
          ramp_start_force_,
          ramp_max_force_,
          force_ramp_rate_,
          ramp_control_scale_);
    }

    // When manual mode is enabled, use desired_force_ directly.
    if (!auto_ramp_force_) {
      ramp_initialized_ = false;
      ramp_waiting_for_wrench_ = false;
      resetDerivativeTerm();

      ROS_INFO("Manual force mode: desired_force=%.3f N", desired_force_);
    }

    if (orientation_mode_ != was_orientation_mode) {
      if (orientation_mode_ != ORIENTATION_THZ) {
        clearThzTarget();
      }
      if (orientation_mode_ == ORIENTATION_FORCE_XY) {
        force_xy_filter_ready_ = false;
        resetForceXYLimitBaseline("Force XY limit baseline reset");
      } else {
        force_xy_filter_ready_ = false;
        force_xy_limit_baseline_ready_ = false;
      }
      std::ostringstream status;
      status << "Orientation mode: " << orientationModeName(orientation_mode_);
      ROS_INFO("%s", status.str().c_str());
      publishThzStatus(status.str());
    } else if (enable_thz_orientation_ != was_thz_enabled) {
      publishThzStatus(
          enable_thz_orientation_
              ? "THz correction enabled; publish a fresh air-gap point"
              : "THz correction disabled");
    }
  }

  void wrenchCb(const geometry_msgs::WrenchStamped& msg) {
    last_wrench_ = msg;
    wrench_ready_ = true;
  }

  void thzCb(const geometry_msgs::PointStamped::ConstPtr& msg) {
    try {
      geometry_msgs::PointStamped point_ee;
      if (
          msg->header.frame_id.empty()
          || msg->header.frame_id == "tool_link_ee") {
        point_ee = *msg;
        point_ee.header.frame_id = "tool_link_ee";
      } else {
        point_ee = tf_buffer_.transform(
            *msg, "tool_link_ee", ros::Duration(0.05));
      }

      const ros::Time incoming_stamp = point_ee.header.stamp.isZero()
          ? ros::Time::now()
          : point_ee.header.stamp;
      if (
          incoming_stamp == thz_last_msg_stamp_
          && std::fabs(point_ee.point.x - thz_ex_) < 1e-9
          && std::fabs(point_ee.point.y - thz_ey_) < 1e-9) {
        return;
      }

      thz_ex_ = point_ee.point.x;
      thz_ey_ = point_ee.point.y;
      thz_last_msg_stamp_ = incoming_stamp;
      thz_stamp_ = incoming_stamp;
      have_thz_ = true;
      thz_target_ready_ = true;
      thz_target_reached_ = false;

      tf2::Quaternion q_current;
      tf2::fromMsg(T_ee_goal_.transform.rotation, q_current);
      q_current.normalize();

      double roll_target = 0.0;
      double pitch_target = 0.0;
      const double norm = std::hypot(thz_ex_, thz_ey_);
      if (norm > thz_deadband_m_) {
        const double total_angle_limit = std::max(
            thz_ang_max_,
            thz_ang_max_ * control_rate_hz_ * thz_timeout_);
        roll_target = std::max(
            -total_angle_limit,
            std::min(total_angle_limit, -thz_k_ang_ * thz_ey_));
        pitch_target = std::max(
            -total_angle_limit,
            std::min(total_angle_limit, thz_k_ang_ * thz_ex_));
      }

      tf2::Quaternion q_delta;
      q_delta.setRPY(roll_target, pitch_target, 0.0);
      q_delta.normalize();

      thz_target_rotation_ = q_delta * q_current;
      thz_target_rotation_.normalize();

      ROS_INFO(
          "THz gap point received in tool frame: x=%.6f m, y=%.6f m",
          thz_ex_,
          thz_ey_);
      std::ostringstream status;
      status << "THz point received: x=" << thz_ex_
             << " m, y=" << thz_ey_
             << " m, target_roll=" << roll_target
             << " rad, target_pitch=" << pitch_target
             << " rad";
      publishThzStatus(status.str());
    } catch (const tf2::TransformException& ex) {
      ROS_WARN_THROTTLE(1.0, "THz point transform failed: %s", ex.what());
      publishThzStatus(std::string("THz point transform failed: ") + ex.what());
    }
  }

  void controlTick(const ros::TimerEvent&) {
    if (!wrench_ready_) return;

    const double dt = 1.0 / control_rate_hz_;

    const double Fz = last_wrench_.wrench.force.z;
    const double measured = use_abs_force_ ? std::fabs(Fz) : Fz;

    // -------------------------------
    // target force selection
    // -------------------------------
    double target_force = desired_force_;

    if (auto_ramp_force_) {
      if (!ramp_initialized_ || ramp_waiting_for_wrench_) {
        current_ramp_force_ = std::min(
            ramp_max_force_,
            std::max(ramp_start_force_, measured + ramp_start_margin_));
        ramp_initialized_ = true;
        ramp_waiting_for_wrench_ = false;
        resetDerivativeTerm();
        ROS_INFO(
            "Auto ramp initialized from measured force: measured=%.3f N, "
            "effective_start=%.3f N",
            measured,
            current_ramp_force_);
      }

      target_force = current_ramp_force_;

      // update ramp for next tick
      current_ramp_force_ += force_ramp_rate_ * dt;
      if (current_ramp_force_ > ramp_max_force_) {
        current_ramp_force_ = ramp_max_force_;
      }
      if (current_ramp_force_ < ramp_start_force_) {
        current_ramp_force_ = ramp_start_force_;
      }
    }

    target_force = clampForce(target_force);

    ROS_INFO_THROTTLE(
        1.0,
        "target_force=%.3f N | measured=%.3f N | auto=%s | ramp_rate=%.3f N/s",
        target_force,
        measured,
        auto_ramp_force_ ? "true" : "false",
        force_ramp_rate_
    );

    double e = target_force - measured;

    if (first_run_) {
      prev_error_fz_ = e;
      first_run_ = false;
    }

    double de = e - prev_error_fz_;
    smoothed_dFe_ = alpha_ * smoothed_dFe_ + (1.0 - alpha_) * de;
    prev_error_fz_ = e;

    double raw_dZ = (Kp_ / Kf_) * e * dt + (Kd_ / Kf_) * smoothed_dFe_ * dt;
    if (auto_ramp_force_) {
      raw_dZ *= ramp_control_scale_;
    }
    double dZ = raw_dZ;

    if (std::fabs(dZ) > max_dZ_) {
      dZ = std::copysign(max_dZ_, dZ);
    }

    // Accumulate goal in the tool frame. Clamp the integral itself so the
    // controller cannot wind up beyond the configured travel guard.
    T_ee_goal_.header.stamp = ros::Time::now();
    const double previous_goal_z = T_ee_goal_.transform.translation.z;
    const double candidate_goal_z = previous_goal_z + dZ;
    T_ee_goal_.transform.translation.z = candidate_goal_z;
    if (max_travel_m_ > 0.0) {
      T_ee_goal_.transform.translation.z = std::max(
          -max_travel_m_, std::min(max_travel_m_, candidate_goal_z));
    }
    if (
        max_travel_m_ > 0.0
        && T_ee_goal_.transform.translation.z != candidate_goal_z) {
      ROS_WARN_THROTTLE(
          1.0,
          "Force controller reached the %.1f cm travel limit; integral held.",
          max_travel_m_ * 100.0);
    }

    if (orientation_mode_ == ORIENTATION_FORCE_XY) {
      applyForceXYOrientation(measured);
    } else if (orientation_mode_ == ORIENTATION_THZ) {
      const bool thz_fresh = have_thz_
          && ((ros::Time::now() - thz_stamp_).toSec() <= thz_timeout_);
      const bool in_contact = measured >= thz_contact_enable_N_;

      if (thz_fresh && in_contact && thz_target_ready_) {
        tf2::Quaternion q_current;
        tf2::fromMsg(T_ee_goal_.transform.rotation, q_current);
        q_current.normalize();

        tf2::Quaternion q_target = thz_target_rotation_;
        q_target.normalize();
        const double angle_remaining = shortestQuaternionAngle(
            q_current,
            &q_target);

        if (angle_remaining <= 1e-5) {
          T_ee_goal_.transform.rotation = tf2::toMsg(q_target);
          thz_target_ready_ = false;
          thz_target_reached_ = true;
          have_thz_ = false;
          publishThzStatus("THz correction target reached");
        } else if (thz_ang_max_ <= 0.0) {
          publishThzStatus(
              "THz correction waiting: angular speed is zero",
              true);
        } else {
          const double step = std::min(thz_ang_max_, angle_remaining);
          const double ratio = step / angle_remaining;
          tf2::Quaternion q_updated = q_current.slerp(q_target, ratio);
          q_updated.normalize();
          T_ee_goal_.transform.rotation = tf2::toMsg(q_updated);

          std::ostringstream status;
          status << "THz correction active: x=" << thz_ex_
                 << " m, y=" << thz_ey_
                 << " m, remaining=" << angle_remaining
                 << " rad";
          publishThzStatus(status.str(), true);
        }

        ROS_INFO_THROTTLE(
            1.0,
            "THz correction active: ex=%.6f m, ey=%.6f m, "
            "remaining=%.6f rad",
            thz_ex_,
            thz_ey_,
            angle_remaining);
      } else if (!thz_fresh) {
        if (!thz_target_reached_) {
          ROS_WARN_THROTTLE(
              2.0,
              "THz correction enabled but no fresh /thz_gap_point is available.");
          publishThzStatus(
              "THz correction waiting: no fresh /thz_gap_point",
              true);
        }
      } else if (!in_contact) {
        std::ostringstream status;
        status << "THz correction waiting: force " << measured
               << " N is below threshold " << thz_contact_enable_N_ << " N";
        publishThzStatus(status.str(), true);
      }
    }

    // T_base_goal = T_base_ee * T_ee_goal
    tf2::Vector3 t_goal(
        T_ee_goal_.transform.translation.x,
        T_ee_goal_.transform.translation.y,
        T_ee_goal_.transform.translation.z);

    tf2::Quaternion q_goal;
    tf2::fromMsg(T_ee_goal_.transform.rotation, q_goal);
    q_goal.normalize();
    tf2::Transform T_ee_goal_tf(q_goal, t_goal);

    tf2::Vector3 t_base_ee(
        T_base_ee_.transform.translation.x,
        T_base_ee_.transform.translation.y,
        T_base_ee_.transform.translation.z);

    tf2::Quaternion q_base_ee;
    tf2::fromMsg(T_base_ee_.transform.rotation, q_base_ee);
    q_base_ee.normalize();
    tf2::Transform T_base_ee_tf(q_base_ee, t_base_ee);

    tf2::Transform T_base_goal_tf = T_base_ee_tf * T_ee_goal_tf;

    geometry_msgs::TransformStamped goal_in_base;
    goal_in_base.header.stamp = ros::Time::now();
    goal_in_base.header.frame_id = "world";
    goal_in_base.child_frame_id  = "goal_frame";
    goal_in_base.transform = tf2::toMsg(T_base_goal_tf);

    // Safety: do not exceed the configured distance from the start pose.
    geometry_msgs::Vector3 g = goal_in_base.transform.translation;
    geometry_msgs::Vector3 epos = T_base_ee_.transform.translation;

    double distance = std::sqrt(std::pow(g.x - epos.x, 2) +
                                std::pow(g.y - epos.y, 2) +
                                std::pow(g.z - epos.z, 2));

    if (max_travel_m_ <= 0.0 || distance <= max_travel_m_) {
      last_pose_pub_.header.frame_id = "world";
      last_pose_pub_.header.stamp    = ros::Time::now();
      last_pose_pub_.pose.position.x = goal_in_base.transform.translation.x;
      last_pose_pub_.pose.position.y = goal_in_base.transform.translation.y;
      last_pose_pub_.pose.position.z = goal_in_base.transform.translation.z;
      last_pose_pub_.pose.orientation = goal_in_base.transform.rotation;
    } else {
      ROS_WARN_THROTTLE(
          1.0,
          "Distance from start exceeds %.1f cm, holding pose.",
          max_travel_m_ * 100.0);
    }

    pose_pub_.publish(last_pose_pub_);
  }
};

int main(int argc, char** argv) {
  ros::init(argc, argv, "force_controller");
  ros::NodeHandle nh;
  ros::NodeHandle pnh("~");
  ForceController fc(nh, pnh);
  ros::spin();
  return 0;
}
