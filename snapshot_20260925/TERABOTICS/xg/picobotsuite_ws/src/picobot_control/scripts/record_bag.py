#!/usr/bin/env python3
"""Record complete robot pose and wrench messages to a ROS bag."""

import os
import sys
import threading

import rosbag
import rospy
from geometry_msgs.msg import PoseStamped, TransformStamped, WrenchStamped
from sensor_msgs.msg import CameraInfo, Image, PointCloud2
from std_msgs.msg import Time as RosTimeMsg


class BagRecorder:
    def __init__(self, bag_path):
        self.bag = rosbag.Bag(bag_path, "w")
        self.lock = threading.Lock()
        self.closed = False
        self.started = not rospy.get_param("~wait_for_start_anchor", True)
        self.subscribers = []

        # Complete measured tool pose: xyz position + xyzw orientation.
        self._subscribe(
            rospy.get_param("~ee_pose_topic", "/tool_link_ee_pose"),
            TransformStamped,
        )

        # Complete 6D wrench: force xyz + torque xyz.
        self._subscribe(
            rospy.get_param("~wrench_topic", "/cartesian_wrench_tool_ts"),
            WrenchStamped,
        )

        # Optional commanded pose from the force controller.
        command_topic = rospy.get_param("~command_pose_topic", "")
        if command_topic:
            self._subscribe(command_topic, PoseStamped)

        # Optional RealSense streams. Disabled by default to control bag size.
        if rospy.get_param("~record_camera", False):
            self._subscribe("/camera/color/image_raw", Image)
            self._subscribe("/camera/color/camera_info", CameraInfo)
            self._subscribe("/camera/aligned_depth_to_color/image_raw", Image)
            self._subscribe("/camera/aligned_depth_to_color/camera_info", CameraInfo)

            if rospy.get_param("~record_pointcloud", False):
                self._subscribe("/camera/depth/color/points", PointCloud2)

        if not self.started:
            anchor_topic = rospy.get_param("~anchor_topic", "/recording_start")
            self.anchor_subscriber = rospy.Subscriber(
                anchor_topic, RosTimeMsg, self._start_callback, queue_size=1
            )
            rospy.loginfo("Waiting for recording start on %s", anchor_topic)

        rospy.on_shutdown(self.close)
        rospy.loginfo("Recording complete messages to %s", bag_path)

    def _subscribe(self, topic, message_type):
        subscriber = rospy.Subscriber(
            topic,
            message_type,
            self._message_callback,
            callback_args=topic,
            queue_size=100,
        )
        self.subscribers.append(subscriber)
        rospy.loginfo("Bag topic: %s", topic)

    def _start_callback(self, msg):
        if self.started:
            return
        self.started = True
        stamp = msg.data if msg.data.to_sec() > 0 else rospy.Time.now()
        with self.lock:
            self.bag.write("/recording_start", msg, t=stamp)
        rospy.loginfo("Recording started")

    def _message_callback(self, msg, topic):
        if not self.started or self.closed:
            return
        stamp = getattr(getattr(msg, "header", None), "stamp", None)
        if stamp is None or stamp.to_sec() <= 0:
            stamp = rospy.Time.now()
        with self.lock:
            self.bag.write(topic, msg, t=stamp)

    def close(self):
        if not self.closed:
            self.closed = True
            with self.lock:
                self.bag.close()
            rospy.loginfo("Bag closed")


def _bag_path():
    argv = rospy.myargv(argv=sys.argv)
    file_name = rospy.get_param("~file", argv[1] if len(argv) > 1 else "test")
    if not file_name.endswith(".bag"):
        file_name += ".bag"
    if os.path.isabs(file_name):
        return file_name

    bag_dir = os.path.join(os.path.expanduser("~"), "Recordings", "bags")
    os.makedirs(bag_dir, exist_ok=True)
    return os.path.join(bag_dir, file_name)


def main():
    rospy.init_node("record_bag", anonymous=False)
    recorder = BagRecorder(_bag_path())
    rospy.spin()
    recorder.close()


if __name__ == "__main__":
    main()
