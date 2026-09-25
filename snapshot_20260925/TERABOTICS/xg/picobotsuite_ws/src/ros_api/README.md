# ROS1 API

ROS1 only supports up to Python3.8. The new GUI used Python3.11
We cannot use them at the same time.
This repo contains the Server side of the communication between the GUI and the robot.

It also contains the .sh and the .desktop files to launch the application on the intended device

## Usage

This repo is self contained, it just needs to be installed, and the file path to `start.sh` must be know. This is because the `.desktop` app we use to run the GUI points to `start.sh`

For more information on ROS and the dependancies install on the PC prior to using this, please read from [this](https://github.com/xg79/PicoBotSuite) repository.

To note, for the correct modules to be found, this repo must be in `/ppicobotsuite_ws/src`, along with `picocoms` (the GUI) and all the additional files used to control the PicoBot
