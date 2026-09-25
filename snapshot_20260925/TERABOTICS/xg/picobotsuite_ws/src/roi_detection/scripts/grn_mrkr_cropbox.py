#!/usr/bin/env python3
import rospy
import numpy as np
import cv2
from sensor_msgs.msg import Image, CameraInfo
from geometry_msgs.msg import PoseStamped
from std_msgs.msg import Int32MultiArray
from cv_bridge import CvBridge
import dynamic_reconfigure.client

class CropBoxUpdater:
    def __init__(self):
        rospy.init_node('grn_mrkr_cropbox', anonymous=True)

        self.bridge = CvBridge()
        self.pub_marker = rospy.Publisher('hull_Center', PoseStamped, queue_size=1)
        self.pub_image = rospy.Publisher('detected_markers', Image, queue_size=1)  # Show CropBox on image

        self.depth_sub = rospy.Subscriber('/camera/aligned_depth_to_color/image_raw', Image, self.depth_callback)
        self.camera_info_sub = rospy.Subscriber('/camera/aligned_depth_to_color/camera_info', CameraInfo, self.camera_info_callback)
        self.tracked_point_sub = rospy.Subscriber('/tracked_point', Int32MultiArray, self.tracked_point_callback)
        self.image_sub = rospy.Subscriber('/camera/color/image_raw', Image, self.image_callback)

        self.current_depth_image = None
        self.camera_intrinsics = None
        self.tracked_2D = None
        self.current_frame = None

        self.client = dynamic_reconfigure.client.Client("cropbox")

        rospy.loginfo("🚀 CropBox Updater Node Initialized")

    def camera_info_callback(self, data):
        self.camera_intrinsics = data.K

    def depth_callback(self, data):
        self.current_depth_image = self.bridge.imgmsg_to_cv2(data, desired_encoding="passthrough")

    def image_callback(self, data):
        """Store the latest RGB image"""
        self.current_frame = self.bridge.imgmsg_to_cv2(data, desired_encoding="bgr8")

    def tracked_point_callback(self, msg):
        """Receive 2D target location from CoTracker and compute 3D position"""
        self.tracked_2D = (msg.data[0], msg.data[1])
        self.convert_to_3D()

    def convert_to_3D(self):
        """Use depth data to compute 3D coordinates and update the CropBox"""
        if self.current_depth_image is None or self.camera_intrinsics is None or self.tracked_2D is None:
            rospy.logwarn("⚠️ Data error, cannot compute 3D position")
            return

        x_2D, y_2D = self.tracked_2D
        fx, fy, cx, cy = self.camera_intrinsics[0], self.camera_intrinsics[4], self.camera_intrinsics[2], self.camera_intrinsics[5]
        z = self.current_depth_image[int(y_2D), int(x_2D)] / 1000  # Convert to meters
        if z <= 0.15 or z > 0.8:
            rospy.logwarn(f"Invalid depth value at ({x_2D}, {y_2D}): {z}.")
            return
        x = (x_2D - cx) * z / fx
        y = (y_2D - cy) * z / fy

        self.publish_pose(x, y, z)
        self.update_cropbox(x, y, z)
        self.draw_cropbox_on_image(x_2D, y_2D)  # Show CropBox on camera view

    def publish_pose(self, x, y, z):
        """Publish 3D position"""
        pose = PoseStamped()
        pose.header.frame_id = "camera_color_optical_frame"
        pose.header.stamp = rospy.Time.now()
        pose.pose.position.x = x
        pose.pose.position.y = y
        pose.pose.position.z = z
        pose.pose.orientation.w = 1.0
        self.pub_marker.publish(pose)

    def update_cropbox(self, x, y, z):
        """Adjust CropBox size automatically based on target distance"""
        size_factor = 0.02*(1.5-z)**(1/2)
        self.size_factor = size_factor
        params = {
            'min_x': x - size_factor, 'max_x': x + size_factor,
            'min_y': y - size_factor, 'max_y': y + size_factor,
            'min_z': z - 0.005, 'max_z': z + 0.005
        }

        self.client.update_configuration(params)

    def draw_cropbox_on_image(self, x_2D, y_2D):
        """Draw CropBox on camera view and publish it to detected_markers topic"""
        if self.current_frame is None:
            rospy.logwarn("⚠️ No RGB image received, cannot draw CropBox!")
            return

        img = self.current_frame.copy()

        # Calculate CropBox boundary in image space
        size_factor = self.size_factor*2000  # Define fixed size in pixel space
        rospy.loginfo('s '+str(y_2D- size_factor))
        x_min, x_max = int(x_2D - size_factor),  int(x_2D+ size_factor)
        y_min, y_max = int(y_2D- size_factor), int(y_2D+ size_factor)

        # Draw CropBox (green) on the image
        cv2.rectangle(img, (x_min, y_min), (x_max, y_max), (0, 255, 0), 2)

        # Publish the updated image
        img_msg = self.bridge.cv2_to_imgmsg(img, encoding="bgr8")
        self.pub_image.publish(img_msg)

if __name__ == '__main__':
    try:
        node = CropBoxUpdater()
        rospy.spin()
    except rospy.ROSInterruptException:
        pass
