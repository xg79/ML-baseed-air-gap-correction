import rospy
from sensor_msgs.msg import PointCloud2
from geometry_msgs.msg import PoseArray, PoseStamped, Pose
import message_filters
import numpy as np
import math

class WeightedAvgNormals:
    def __init__(self):
        rospy.init_node('weighted_avg_normals', anonymous=True)
        self.d_max=0.4
        self.a = 0.3
        self.b= 4
        self.pub = rospy.Publisher('final_pose_output', PoseArray, queue_size=1)
        self.sub_poses = message_filters.Subscriber('/pose_output', PoseArray, queue_size=1)
        self.sub_center = message_filters.Subscriber('/hull_Center', PoseStamped, queue_size=1)
        ts = message_filters.ApproximateTimeSynchronizer([self.sub_poses, self.sub_center], 1, 0.1, allow_headerless=True)
        ts.registerCallback(self.callback)

    def callback(self, poses, center):
        pose_array = PoseArray()
        pose_array.header = poses.header
        pose_array.poses = poses.poses
        weights = []
        sum_weight = []
        x, y, z = 0, 0, 0
        q = []

        if not poses.poses:
            rospy.logwarn("⚠️ No poses received! Skipping calculation.")
            return

        for i in range(len(pose_array.poses)):
            d = np.sqrt(
                math.pow((center.pose.position.x - pose_array.poses[i].position.x), 2)
                + math.pow((center.pose.position.y - pose_array.poses[i].position.y), 2)
                + math.pow((center.pose.position.z - pose_array.poses[i].position.z), 2)
            )

            if math.pow(d, 2) >= math.pow(self.d_max, 2):  # 避免计算 NaN
                rospy.logwarn(f"🚨 Ignoring pose {i} due to large distance: d={d:.4f}")
                continue

            weight = np.round(self.a * np.exp(1 / (self.b * (math.pow(d, 2) - math.pow(self.d_max, 2)))), 5)
            if np.isnan(weight) or np.isinf(weight):  # 避免异常数值
                rospy.logwarn(f"⚠️ Invalid weight (NaN/Inf) at pose {i}, skipping!")
                continue

            weights.append(weight)
            x += weight * pose_array.poses[i].position.x
            y += weight * pose_array.poses[i].position.y
            z += weight * pose_array.poses[i].position.z
            q.append([
                pose_array.poses[i].orientation.w,
                pose_array.poses[i].orientation.x,
                pose_array.poses[i].orientation.y,
                pose_array.poses[i].orientation.z
            ])

        if not weights or len(q) == 0:
            rospy.logwarn("⚠️ No valid weights or orientations, skipping publishing.")
            return

        total_weight = np.sum(weights)
        x = np.float64(x / total_weight)
        y = np.float64(y / total_weight)
        z = np.float64(z / total_weight)
        q = np.array(q)
        weights = np.array(weights)

        q_avgd = self.quatWAvgMarkley(q, weights)
        if q_avgd is not None:
            avg_pose = PoseArray()
            avg_pose.header = pose_array.header
            avg_pose.header.stamp = rospy.Time.now()
            P = Pose()
            P.position.x = center.pose.position.x
            P.position.y = center.pose.position.y
            P.position.z = center.pose.position.z
            P.orientation.w = q_avgd[0]
            P.orientation.x = q_avgd[1]
            P.orientation.y = q_avgd[2]
            P.orientation.z = q_avgd[3]
            avg_pose.poses.append(P)
            self.pub.publish(avg_pose)

    def quatWAvgMarkley(self, Q, weights):
        """Averaging Quaternions."""
        if Q.shape[0] == 0:
            rospy.logwarn("⚠️ No quaternions received, returning identity quaternion.")
            return [0.0, 0.0, 0.0, 1.0]

        A = np.zeros((4, 4))
        wSum = 0
        for i in range(Q.shape[0]):
            q = Q[i, :]
            w_i = weights[i]
            A += w_i * (np.outer(q, q))
            wSum += w_i

        A /= wSum

        try:
            eigvals, eigvecs = np.linalg.eigh(A)
            return eigvecs[:, -1]  # 取最大特征值对应的特征向量
        except np.linalg.LinAlgError:
            rospy.logerr("❌ Eigenvalues did not converge! Returning identity quaternion.")
            return [0.0, 0.0, 0.0, 1.0]

if __name__ == '__main__':
    try:
        WeightedAvgNormals()
        rospy.spin()
    except rospy.ROSInterruptException:
        pass
