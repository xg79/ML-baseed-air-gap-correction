# PicoBotSuite
```
* @file   README.md
* @author Anubhav Dogra
* @date   November 2024
* @brief  Instruction for the complete PICOBOT packages.
```
This repo contains all the packages to run/control/operate/develop PicoBot related packages/codes. 
There are attached wiki pages for more detailed instructions for each of these packages, for example How to Install, use, or make necessary changes for different PicoBot versions! 

This document is divided into multiple sections and pages, depending upon their relevance. I have tried to cover the following:
 * [Installation process](#installation-instructions), important things to note.
 * Instructions about each [individual packages](#package-list-with-instruction-links) in the related folders.
 * [Code flow diagrams](#code-flow-diagrams), explaining which codes are running in which flow to perform the particular set of tasks.
 * [Connection diagram](#connections-of-the-picobot-system) of the picobot system. 



### Installation Instructions:
> Entire Installation action will only be performed only once if you have a new computer or if you want to reset the whole installation package. For making changes to the application, you can push the changes to the repo from your computer (`git push`) and pull down the changes on the Picobot computer (`git pull`). For example, if make changes in picobot_control or roi_detection or iiwa_ros package related to URDF or something else.

 * This package is suitable for `ROS1: Noetic` running on `Ubuntu 20.04` Version. 
To control KUKA robot with Ubuntu, your Ubuntu should have real-time patch so that it runs with `rt-preempt` capibilities. 
You can follow instructions on this blog [page](https://medium.com/@anubhavdograa/setting-up-preempt-rt-for-linux-when-you-are-not-an-expert-45b67bdc3a54).

* Clone this repository first in a workspace folder, for example
```
mkdir -p ~/picobotsuite_ws/src
git clone https://github.com/anubhav-dogra/PicoBotSuite.git
cd ~/picobotsuite_ws/src
```
you can replace https or ssh version for cloning based on your preferrence. 

* To build the packages, move to base directory, `~/picobotsuite_ws` and do `catkin build`
### Important things to note
> The packages will build based on their dependencies, Check [package lists](#package-list-with-instruction-links) for each of the package dependencies. Otherwise you may face catkin build error!

> For example, [iiwa_ros](/docs/iiwa_ros_readme.md) depends on 6 different packages to build.

> The packages which are available in the current repository, are not needed to be cloned from other sources. For example, in [Cartesian Impedance Controller](/Cartesian-Impedance-Controller), [Cartesian Trajectory Generator](/cartesian_trajectory_generator)  readme files, as instructed, you **don't** need to follow all the instructions blindly, just check those commands which are required to be followed for installing dependencies if any. 



### Package list with Instruction Links.
- [iiwa_ros](/docs/iiwa_ros_readme.md) KUKA LBR main ROS package
- KUKA FRI, [check here](/docs/iiwa_ros_readme.md)
- [Cartesian Impedance Controller](/Cartesian-Impedance-Controller)
- [Cartesian Trajectory Generator](/cartesian_trajectory_generator)
- [Green Dot Marker Detection and Pose Estimation](/roi_detection)
- [PicoBot Controller (motion and force and other utilities)](/picobot_control)
- [PicoBot GUI](/picobot_gui)
  

### Code flow diagrams:
- [Calibration Process](/docs/calibration_process.md)
- [Detection and Pose Estimation](/docs/code_flow_roi_detection_pose_estimation.md)
- [Force Controller Flow](/docs/code_flow_force_torque_controller.md)
- [iiwa_ros](/docs/iiwa_ros_readme.md)
- [Launch Files to Node Connections: Basis of the GUI or Running PicoBot Functions](/docs/Launch_code_connect.md)

### Connections of the PicoBot System
```mermaid
graph TD
    %% Power connections
    Mains_Power  --> Isolation_Transformer1 --> Robot_PC
    Mains_Power  --> Robot_Controller 
    Mains_Power --> Isolation_Transformer2 --> F_T_NetBox["F/T NetBox"]
    Isolation_Transformer2 --> THz_PC
    Isolation_Transformer2 --> 2D_Stage
     Isolation_Transformer2 --> Ethernet_Switch
```
```mermaid
graph TD
    %% Network connections
    Robot_PC --> |USB| RGBD_Camera
    Robot_PC --> |192.170.10.1| Ethernet_Switch
    Robot_Controller --> |KONI: Linux| Ethernet_Switch
    Ethernet_Switch --> |192.170.10.100| F_T_NetBox
    Ethernet_Switch --> |192.170.10.10| THz_PC
    F_T_NetBox --> |M12| F_T_Sensor["F/T Sensor"]

    %% Control connections
    Robot_Controller --> SmartPad
    HandGuide_Button --> |20 Pin| Robot_Controller

    %% THz Connections
    
    THz_PC --> |Optics| THz_Probe
    2D_Stage --> |USB| THz_PC
     THz_PC--> |USB|Endoscope_Cam 
```
    
  

```
