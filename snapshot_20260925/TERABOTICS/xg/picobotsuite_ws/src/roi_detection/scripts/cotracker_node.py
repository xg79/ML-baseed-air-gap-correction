#!/usr/bin/env python3
import rospy
import torch
import cv2
import numpy as np
from sensor_msgs.msg import Image
from std_msgs.msg import Int32MultiArray
from cv_bridge import CvBridge

# Detect device to use
DEFAULT_DEVICE = "cuda" if torch.cuda.is_available() else "cpu"

class CoTrackerNode:
    def __init__(self):
        rospy.init_node('cotracker_node', anonymous=True)

        self.frame_index = 0

        # Load CoTracker model
        self.model = torch.hub.load("facebookresearch/co-tracker", "cotracker3_online").to(DEFAULT_DEVICE)
        self.bridge = CvBridge()

        # Publisher for 2D tracking coordinates
        self.pub_tracked_point = rospy.Publisher('/tracked_point', Int32MultiArray, queue_size=1)

        # Subscribe to camera image
        self.image_sub = rospy.Subscriber('/camera/color/image_raw', Image, self.image_callback)

        # Store frame data
        self.window_frames = []
        self.is_tracking_ready = False  # Ready to start tracking
        self.queries = None  # Selected tracking point
        self.is_first_step = False  # First frame flag
        self.current_frame = None  # Store the current frame
        self.frame_received = False  # Whether the first frame has been received

        # Create window and set mouse click listener
        cv2.namedWindow('Live Video')
        cv2.setMouseCallback('Live Video', self.draw_point)

    def draw_point(self, event, x, y, flags, param):
        """ Callback function to select a tracking point with mouse click. """
        if event == cv2.EVENT_LBUTTONDOWN:
            self.queries = torch.tensor([[0., float(x), float(y)]]).to(DEFAULT_DEVICE)  # Set CoTracker query point
            self.is_first_step = True  # Mark as first step
            self.is_tracking_ready = True  # Ready to run CoTracker

    def image_callback(self, data):
        """ Callback function to process incoming camera images. """
        self.current_frame = self.bridge.imgmsg_to_cv2(data, desired_encoding="bgr8")
        self.current_frame = cv2.cvtColor(self.current_frame, cv2.COLOR_BGR2RGB)

        # Mark that the first frame has been received
        self.frame_received = True

        # Keep only the latest 16 frames
        if len(self.window_frames) >= 16:
            self.window_frames.pop(0)  # Remove the oldest frame
        self.window_frames.append(self.current_frame)

    def process_frame(self):
        """ Handle CoTracker logic """
        if not self.is_tracking_ready:
            return  # Do nothing if no tracking point is selected

        if len(self.window_frames) < 16:
            rospy.logwarn(f"Waiting for 16 frames... Currently have {len(self.window_frames)}")
            return

        if self.queries is None:
            rospy.logwarn("No tracking point selected yet!")
            return

        # Convert frames to tensor
        video_chunk = torch.tensor(
            np.stack(self.window_frames), device=DEFAULT_DEVICE
        ).float().permute(0, 3, 1, 2)[None]  # Shape: (1, 16, 3, H, W)

        # Run CoTracker
        pred_tracks, pred_visibility = self.model(
            video_chunk,
            is_first_step=self.is_first_step,
            grid_size=500,
            grid_query_frame=0,
            queries=self.queries[None]
        )
        rospy.loginfo('aaa'+str(self.queries))
        
        # Check tracking result
        if pred_tracks is not None and pred_visibility[0, -1, 0] > 0.5:
            tracked_x, tracked_y = pred_tracks[0, -1, 0].cpu().numpy()

            # Publish 2D coordinates
            tracked_msg = Int32MultiArray()
            tracked_msg.data = [int(tracked_x), int(tracked_y)]
            self.pub_tracked_point.publish(tracked_msg)

            # Draw red dot on the window
            dot_frame = np.copy(self.current_frame)
            cv2.circle(dot_frame, (int(tracked_x), int(tracked_y)), 5, (0, 0, 255), -1)
            cv2.imshow('Tracked Point', cv2.cvtColor(dot_frame, cv2.COLOR_RGB2BGR))
            cv2.waitKey(1)  # Ensure OpenCV refreshes properly
        else:
            rospy.logwarn("CoTracker did not return valid tracking data!")
        self.is_first_step = False

    def run(self):
        """ Run ROS node and manually handle OpenCV event loop """
        rate = rospy.Rate(10)  # 10Hz
        while not rospy.is_shutdown():
            if self.frame_received and self.current_frame is not None and self.is_tracking_ready is False:
                cv2.imshow('Live Video', cv2.cvtColor(self.current_frame, cv2.COLOR_RGB2BGR))
                cv2.waitKey(1)  # Ensure OpenCV refreshes properly
            if self.is_first_step is True:
                cv2.destroyWindow('Live Video')

            # Process CoTracker
            self.process_frame()

            rate.sleep()
        cv2.destroyAllWindows()  # Close all windows

if __name__ == '__main__':
    try:
        node = CoTrackerNode()
        node.run()  # Run OpenCV event loop
    except rospy.ROSInterruptException:
        pass
    finally:
        cv2.destroyAllWindows()
