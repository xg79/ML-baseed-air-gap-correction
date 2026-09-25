#!/bin/bash


# 1. ROS 环境
source /opt/ros/noetic/setup.bash

# 2. 你的工作空间（如果 GUI 里用到了 ROS package）
source ~/picobotsuite_ws/devel/setup.bash


python3 /home/picobothz/Videos/GUI.py
