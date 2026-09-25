# PicoComs

This is the new GUI for the PicoBot. It allows for all everything to be controlled by the Linux (Ubuntu 20.04) PC. The GUI is written runs in Python 3.11, but communicates with two servers, one running Python 3.8 (ROS API) and another running Python 3.11 (on the windows PC)

## Installation and set-up

The package manager being used is Astral Labs UV, which can be installed by running this code ([uv website](https://docs.astral.sh/uv/)):

```text
Install uv here
```

You must also have this repo (PicoComs) cloned.
In addition to cloning this repo, the application also requires [this repo](https://github.com/EdMewes/ROS_API) to control the robot

```text
cd file\path\you\want\to\put\them\in
git clone https://github.com/EdMewes/PicoComs picocoms
git clone https://github.com/EdMewes/ROS_API ros_api
```

Once the repositories have been clones, `cd` into both and run

```text
uv sync
```

to install all of the requirements and build the venv (an internet connection is required for this)

## Running the application

### Windows

From the windows PC, you must start the server. This allows for communication between the computers, so we can control the M30XY and the TeraSmart

The current method to run this is (in PowerShell or Terminal):

```text
cd C:\Users\TeraSmart\Documents\ed\PicoComs
uv run server
```

You will know the server is running as it will say

```text
Port 8282
```

However, if you see

```text
OSError: [WinError 10049] The requested address is not valid in this context
```

That means the subnet is not connected. Go to [this section](#windows-subnet)

In addition to this, you must open Menlo system`s ScanControl application and enbale both the laser and antenna voltage

## Linux

[This repo](https://github.com/EdMewes/ROS_API) contains a bash file and an example .desktop file. A copy of this .desktop file is on the desktop of the Linux PC, and is the file which opens the application. On opening, it will simultaneously start a single threaded server to listen for the ROS connection commands (`launch Kuka` and `launch camera`) and attempt to connect with the server hosted on the windows PC.

If the Linux PC is connected to the internet and not the subnet, you will see an error saying

```text
OSError: [Errno 99] Cannot assign requested address
```

That means you must connect to the subnet. Go to [this section](#linux-subnet)

If the windows server is not on, the application will open on the page below, prompting you to connect to it, i.e acting as a reminder to turn that server on.

![Image showing the server connection page](/images/server_connection_page.png)

Once this conenction is succesful, you will be taken onto the next page. The exact page is determined by the selected settings. I will cover each case in cronological order, and say which setting will stop any page showing up:

### Connection Page

![Image showing the robot connection page](/images/robot_connection_page.png)

Here you can manually connect to kuka and camera. After pressing `Launch Kuka` you must also connect to the robot via the pad (FRIOverlayGripper, and change the terring to `tool`. Torque = 0). Once this has been connected, you can pres `Launch Camera` to continue with using the gui

### Motion Page

![Image showing the robot control page](/images/robot_control_connection.png)

ONLY once the robot has been connected using the pad, you can click `Get Force` and `Get Motion`. If you do this early, there is a high chance that the signals from these buttons are not caught by the robot and it will not function properly until you shut it down fully (restart PC and turn robot socket off on the wall)

### Measurement Page

![Image showing the measurement page](/images/measurement_page.png)

This is the main page of the gui, here you can begin taking measurements

Note: The two coloured bars in the header of the application represent the connection to the M30XY and TeraSmart. Green - connected, Red - connection failed. If a bar is red, click it to re-attempt connecting. If it turns red again, check the apparatus to make sure everything is actually connected

## Shutting Down Application

If `Manual Robot Shutdown` is `True`, you will be pesented witht this page:

![Page to shutdown robot motion and force (Still running)](/images/robot_control_disconnection_page.png)

![Page to shutdown robot motion and force (Partially running)](/images/robot_control_disconnecting.png)

![Page to shutdown robot motion and force (Not running)](/images/robot_control_disconnected.png)

And have to click each botton.

Similarly, if `Manual Camera/Kuka Shutdown` is `True`, you will have to press these buttons:

![Page to shutdown robot](/images/robot_disconnection_page.png)

## Taking a Measurement

1. Choose a file path. If the path doesn`t exist, one will be crated for you
2. Choose a file name (Can leave blank). The date-time in the format `YYYY_MM_DD_hhmmss` will be appended after the chosen file name
3. Select your chosen mode (`point` or `image`) and input your measurement parameters
4. Toggle `Detection` and select a point
5. Press `Send Pose`
6. Press `Force Contorl` (Force is biased in the background for you)
7. Wait for measurement to take place (File name is save in the gui after pressing `Force Control`, so you can change the name freely and it will have no effect on the saved file name)
8. If you wish to see the results then and there press `View Results`. If not, press `Next Measurement` (go to step 10)
9. While viewing results, press the button on the figures to enable editing (zooming and moving)
10. Return to home page and begin next measurement

Exit: When closing the application, press the X and uncheck any checked buttons you are prompted with (This will varying depending on the configured settings)

## Configurable Settings

`Independant Camera/Kuka` (bool): If `True`, you can only press `Launch Camera` after `Launch Kuka`

`Manual Camera/Kuka Shutdown` (bool): If `True`, you have to manually `Stop Camera` and `Stop Kuka`

`Manual Robot Setup` (bool): If `True`, you have to manually check `Get Force` and `Get Motion`

`Manual Robot Shutdown` (bool): If `True`, you have to manually uncheck `Get Force` and `Get Motion`

All default inputs are configurable (`xmin`, `ymin`, `xmax`, `ymax`, `dy`,  `image time`)

Endoscope Acquisition Time: The time during the measurement at which the endoscope image is saved

## Swapping subnet and internet

### Connecting to subnet (connect up the PCs)

#### Windows subnet

1. Press `win + R` and type `ncpa.cpl`
2. Double click `Ethernet`
3. Click `Properties` and double click `Internet Protocol Version 4 (TCP/IPv4)`

To connect to ethernet, select `Obtain an IP addres automatically`
To connect to the subnet select `Use the following IP address` and type:

```text
IP Address: 192.170.10.10
Subnet mask: 255.255.255.0
```

Leave the rest of the options blank, press `okay` and then press `okay` again

#### Linux subnet

To connect to the subnet
Click the top right of the screen and press `Wired Connected` and select `Kuka`

To check both networks can communicate, in the `terminal` of both machines, type:
`ping 192.170.10.1` and `ping 192.170.10.10`
In the `Linux` terminal, you are required to press `ctrl+C` to stop the ping.
You will see something along the lines of `bytes recieved`. If not, restart both PCs, try to ping again. If that fails, then retry the whole process

### Connecting to internet

#### Windows Internet

1. Press `win + R` and type `ncpa.cpl`
2. Double click `Ethernet`
3. Click `Properties` and double click `Internet Protocol Version 4 (TCP/IPv4)`

To connect to ethernet, select `Obtain an IP addres automatically`

Leave the rest of the options blank, press `okay` and then press `okay` again

### Linux Internet

To connect to the internet
Click the top right of the screen and press `Wired Connected` and select `internet`

## Repo Structure



## To Do

- Put images in the read me for visualisation
- Investigate how long send pose off takes
- Endoscope
- Point measurement image not sending to plot
- stop measurement on closing
- Think about error cases:
  - Closing too fast means you can`t stop the stage because it never stared
  - There will be more
- Look at what boxes have edit permissions at different point in measurement
