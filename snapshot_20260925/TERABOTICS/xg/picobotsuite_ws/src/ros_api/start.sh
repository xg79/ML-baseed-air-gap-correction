#!/bin/bash

source /opt/ros/noetic/setup.bash
source /home/picobothz/picobotsuite_ws/devel/setup.bash

export PYTHONPATH=$PYTHONPATH:~/picobotsuite_ws/src/picocoms/src
export PYTHONPATH=$PYTHONPATH:~/picobotsuite_ws/src/ros_api/src
export PYTHONPATH=$PYTHONPATH:~/picobotsuite_ws/devel/lib/python3/dist-packages
export PYTHONPATH=$PYTHONPATH:/opt/ros/noetic/lib/python3/dist-packages
export ROS_IP=192.170.10.1
export ROS_MASTER_URL=http://$ROS_IP:11311

source /home/picobothz/picobotsuite_ws/src/ros_api/.venv/bin/activate
python3 /home/picobothz/picobotsuite_ws/src/ros_api/src/ros_api/api_launcher.py &
LAUNCHER_PID=$!

cleanup() {
    echo "Shutting down launcher..."
    if ps -p $LAUNCHER_PID > /dev/null; then
        kill -SIGTERM $LAUNCHER_PID 2>/dev/null
        sleep 3
        if ps -p $LAUNCHER_PID > /dev/null; then
            kill -SIGKILL $LAUNCHER_PID 2>/dev/null
        fi
    fi
}
trap cleanup SIGINT SIGTERM EXIT

source /home/picobothz/picobotsuite_ws/src/picocoms/.venv/bin/activate
cd /home/picobothz/picobotsuite_ws/src/picocoms/
uv run gui

read
