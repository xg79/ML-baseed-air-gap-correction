#!/usr/bin/env python3
"""Experiment recorder based on the recorder launched by picobot_gui."""

import os
import threading

import rosbag
import rospy
from geometry_msgs.msg import PointStamped, PoseArray, PoseStamped, TransformStamped, WrenchStamped
from sensor_msgs.msg import CameraInfo, Image, PointCloud2
from std_msgs.msg import Bool, String, Time as RosTimeMsg, UInt32
from tf2_msgs.msg import TFMessage


class ExperimentBagRecorder:
    def __init__(self):
        self.lock = threading.Lock()
        self.closed = False
        self.started = False
        self.stop_after_contact_s = float(
            rospy.get_param("~stop_after_contact_s", 10.0)
        )
        self.max_duration_s = float(rospy.get_param("~max_duration_s", 45.0))
        self.contact_stop_timer = None
        self.maximum_duration_timer = None
        self.bag = rosbag.Bag(self._bag_path(), "w")
        self.subscribers = []

        topics = [
            ("/tool_link_ee_pose", TransformStamped),
            ("/iiwa/CartesianImpedance_trajectory_controller/reference_pose", PoseStamped),
            ("/tf", TFMessage),
            ("/tf_static", TFMessage),
            ("/pose_output", PoseArray),
            ("/final_pose_output", PoseArray),
            ("/tf_array_out_dZ", PoseArray),
            ("/netft_data", WrenchStamped),
            ("/cartesian_wrench_tool", WrenchStamped),
            ("/cartesian_wrench_tool_unfiltered", WrenchStamped),
            ("/cartesian_wrench_tool_biased", WrenchStamped),
            ("/cartesian_wrench_tool_ts", WrenchStamped),
            ("/camera/color/camera_info", CameraInfo),
            ("/camera/aligned_depth_to_color/camera_info", CameraInfo),
            ("/experiment/trial_metadata", String),
            ("/experiment/thz_scan_status", String),
            ("/experiment/contact_confirmed", Bool),
            ("/experiment/thz_stage_pose", PointStamped),
            ("/experiment/thz_sample_index", UInt32),
            ("/thz_bridge/fetch_result", String),
            ("/thz_bridge/status", String),
            ("/thz_bridge/correction_target", PoseStamped),
            ("/thz_bridge/correction_decision", String),
            ("/thz_gap_point", PointStamped),
            ("/air_gap_control_panel/fetch_request", Bool),
            ("/air_gap_control_panel/publish_status", String),
        ]
        if rospy.get_param("~record_realsense_images", False):
            topics.extend([
                ("/camera/color/image_raw", Image),
                ("/camera/aligned_depth_to_color/image_raw", Image),
            ])
        if rospy.get_param("~record_pointcloud", False):
            topics.append(("/camera/depth/color/points", PointCloud2))
        for topic, message_type in topics:
            self._subscribe(topic, message_type)

        self.anchor_subscriber = rospy.Subscriber(
            "/recording_start", RosTimeMsg, self._start, queue_size=1
        )
        rospy.on_shutdown(self.close)
        rospy.loginfo("Experiment bag open; waiting for /recording_start")

    def _bag_path(self):
        path = os.path.expanduser(rospy.get_param("~file", "experiment"))
        if not path.endswith(".bag"):
            path += ".bag"
        directory = os.path.dirname(path)
        if directory:
            os.makedirs(directory, exist_ok=True)
        return path

    def _subscribe(self, topic, message_type):
        self.subscribers.append(rospy.Subscriber(
            topic, message_type, self._write, callback_args=topic, queue_size=100
        ))

    def _start(self, msg):
        stamp = msg.data if msg.data.to_sec() > 0 else rospy.Time.now()
        with self.lock:
            if self.started or self.closed:
                return
            self.started = True
            self.bag.write("/recording_start", msg, t=stamp)
            if self.max_duration_s > 0.0:
                self.maximum_duration_timer = threading.Timer(
                    self.max_duration_s, self._maximum_duration_stop
                )
                self.maximum_duration_timer.daemon = True
                self.maximum_duration_timer.start()
        rospy.loginfo("Experiment recording started at %.9f", stamp.to_sec())

    def _write(self, msg, topic):
        stamp = getattr(getattr(msg, "header", None), "stamp", None)
        if stamp is None or stamp.to_sec() <= 0:
            stamp = rospy.Time.now()
        with self.lock:
            if not self.started or self.closed:
                return
            self.bag.write(topic, msg, t=stamp)
        if (
            (
                topic == "/experiment/thz_scan_status"
                and msg.data == "force_contact_settling"
            )
            or (
                topic == "/experiment/contact_confirmed"
                and bool(msg.data)
            )
        ):
            self._schedule_contact_stop()

    def _schedule_contact_stop(self):
        if self.stop_after_contact_s <= 0:
            return
        with self.lock:
            if self.closed or self.contact_stop_timer is not None:
                return
            self.contact_stop_timer = threading.Timer(
                self.stop_after_contact_s, self._contact_stop
            )
            self.contact_stop_timer.daemon = True
            self.contact_stop_timer.start()
        rospy.loginfo(
            "Contact confirmed; bag will close in %.3f s",
            self.stop_after_contact_s,
        )

    def _contact_stop(self):
        rospy.loginfo(
            "Closing experiment bag %.3f s after contact",
            self.stop_after_contact_s,
        )
        self.close()

    def _maximum_duration_stop(self):
        rospy.logwarn(
            "Closing experiment bag at the %.3f s hard duration limit",
            self.max_duration_s,
        )
        self.close()

    def close(self):
        with self.lock:
            if self.closed:
                return
            self.closed = True
            timer = self.contact_stop_timer
            if timer is not None and timer is not threading.current_thread():
                timer.cancel()
            maximum_timer = self.maximum_duration_timer
            if (
                maximum_timer is not None
                and maximum_timer is not threading.current_thread()
            ):
                maximum_timer.cancel()
            self.bag.close()
        rospy.loginfo("Experiment bag closed")


def main():
    rospy.init_node("experiment_bag_recorder", anonymous=False)
    recorder = ExperimentBagRecorder()
    rospy.spin()
    recorder.close()


if __name__ == "__main__":
    main()
