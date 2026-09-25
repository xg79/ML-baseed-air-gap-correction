#!/usr/bin/env python3
"""Run an additive robot-angle, force-control, and HTTP stage/THz sweep."""

import json
import math
import os
import subprocess
import sys
import threading
import time
from datetime import datetime
from multiprocessing import Process, Queue

import numpy as np
import roslaunch
import rospkg
import rospy
from dynamic_reconfigure.client import Client as DynamicReconfigureClient
from geometry_msgs.msg import PointStamped, PoseStamped, TransformStamped, WrenchStamped
from picobot_control.srv import SensorBias, SensorBiasRequest
from std_msgs.msg import Bool, String, Time as RosTimeMsg, UInt32


def _quat_normalize(q):
    q = np.asarray(q, dtype=float)
    norm = np.linalg.norm(q)
    if norm < 1e-12:
        raise ValueError("Reference quaternion has zero length")
    return q / norm


def _quat_multiply(a, b):
    ax, ay, az, aw = a
    bx, by, bz, bw = b
    return np.array([
        aw * bx + ax * bw + ay * bz - az * by,
        aw * by - ax * bz + ay * bw + az * bx,
        aw * bz + ax * by - ay * bx + az * bw,
        aw * bw - ax * bx - ay * by - az * bz,
    ])


def _angle_between_quaternions(a, b):
    dot = abs(float(np.dot(_quat_normalize(a), _quat_normalize(b))))
    return 2.0 * math.acos(max(-1.0, min(1.0, dot)))


def _rotation_axis_vector(value):
    if isinstance(value, str):
        axes = {
            "x": [1.0, 0.0, 0.0],
            "y": [0.0, 1.0, 0.0],
            "z": [0.0, 0.0, 1.0],
        }
        key = value.strip().lower()
        if key not in axes:
            raise ValueError("rotation_axis must be x, y, z, or an xyz vector")
        axis = np.asarray(axes[key], dtype=float)
    elif isinstance(value, dict):
        axis = np.asarray(
            [value.get("x", 0.0), value.get("y", 0.0), value.get("z", 0.0)],
            dtype=float,
        )
    else:
        axis = np.asarray(value, dtype=float)
    if axis.shape != (3,) or not np.all(np.isfinite(axis)):
        raise ValueError("rotation_axis must contain three finite xyz values")
    norm = np.linalg.norm(axis)
    if norm < 1e-12:
        raise ValueError("rotation_axis cannot be zero")
    return axis / norm


class RosLaunchProcess(Process):
    """The same launch-process lifecycle used by picobot_gui."""

    def __init__(self, uuid, name, launch_file, status_queue):
        super().__init__()
        self.uuid = uuid
        self.name = name
        self.launch_file = launch_file
        self.status_queue = status_queue

    def run(self):
        resolved = roslaunch.rlutil.resolve_launch_arguments([self.launch_file[0]])[0]
        launch_args = self.launch_file[1:] if len(self.launch_file) > 1 else []
        parent = roslaunch.parent.ROSLaunchParent(
            self.uuid, [(resolved, launch_args)]
        )
        parent.start()
        self.status_queue.put((self.launch_file, "started"))
        parent.spin()
        self.status_queue.put((self.launch_file, "stopped"))


class StageScanError(RuntimeError):
    """Recoverable remote stage/THz acquisition failure."""


class AngleForceThzSweep:
    def __init__(self, require_reference_pose=True):
        ns = "~"
        self.reference = rospy.get_param(ns + "reference_pose", None)
        if require_reference_pose and self.reference is None:
            raise KeyError("~reference_pose is required for an angle sweep")
        self.sweep = rospy.get_param(ns + "sweep")
        self.force = rospy.get_param(ns + "force")
        self.thz = rospy.get_param(ns + "thz")
        self.recording = rospy.get_param(ns + "recording")
        self.dry_run = bool(rospy.get_param(ns + "dry_run", True))
        single = float(rospy.get_param(ns + "single_angle_deg", -1.0))
        self.angles = [
            float(angle)
            for angle in (self.sweep["angles_deg"] if single < 0 else [single])
        ]
        minimum_angle = float(self.sweep.get("minimum_angle_deg", 0.0))
        maximum_angle = float(self.sweep.get("maximum_angle_deg", 20.0))
        invalid_angles = [
            angle for angle in self.angles
            if angle < minimum_angle or angle > maximum_angle
        ]
        if invalid_angles:
            raise ValueError(
                "Robot angles {} exceed the configured [{}, {}] degree range".format(
                    invalid_angles, minimum_angle, maximum_angle
                )
            )

        self.rotation_axis_frame = self.sweep.get(
            "rotation_axis_frame", "tool_local"
        )
        if self.rotation_axis_frame != "tool_local":
            raise ValueError(
                "Only rotation_axis_frame=tool_local is currently supported"
            )
        self.rotation_axis = _rotation_axis_vector(
            self.sweep.get("rotation_axis", "x")
        )

        if self.reference is None:
            self.reference_q = None
        else:
            ori = self.reference["orientation"]
            self.reference_q = _quat_normalize(
                [ori["x"], ori["y"], ori["z"], ori["w"]]
            )
        self.abort_event = threading.Event()
        self.latest_pose = None
        self.latest_wrench = None
        self.latest_wrench_sequence = 0
        self.last_unloaded_wrench_sequence = 0
        self.force_active = False
        self.started_wrench = False
        self.thz_process = None
        self.uuid = rospy.get_param("/run_id")
        self.status_queue = Queue()
        self.processes = {}
        rospack = rospkg.RosPack()
        self.force_launch = os.path.join(
            rospack.get_path("picobot_control"), "launch", "force_controller.launch"
        )
        self.wrench_launch = os.path.join(
            rospack.get_path("picobot_control"), "launch", "get_wrench.launch"
        )
        self.bag_launch = os.path.join(
            rospack.get_path("picobot_experiments"),
            "launch", "record_experiment_bag.launch",
        )

        self.goal_pub = rospy.Publisher(
            "/cartesian_trajectory_generator/new_goal", PoseStamped, queue_size=1
        )
        self.anchor_pub = rospy.Publisher(
            "/recording_start", RosTimeMsg, queue_size=1, latch=True
        )
        self.metadata_pub = rospy.Publisher(
            "/experiment/trial_metadata", String, queue_size=1, latch=True
        )
        self.status_pub = rospy.Publisher(
            "/experiment/thz_scan_status", String, queue_size=1, latch=True
        )
        # A dedicated latched contact edge cannot be overwritten by the next
        # textual status event.  The bag recorder uses it to enforce its
        # post-contact size limit reliably.
        self.contact_pub = rospy.Publisher(
            "/experiment/contact_confirmed", Bool, queue_size=1, latch=True
        )
        self.stage_pub = rospy.Publisher(
            "/experiment/thz_stage_pose", PointStamped, queue_size=10
        )
        self.sample_pub = rospy.Publisher(
            "/experiment/thz_sample_index", UInt32, queue_size=10
        )
        rospy.Subscriber("/tool_link_ee_pose", TransformStamped, self._pose_cb)
        rospy.Subscriber(
            "/cartesian_wrench_tool_biased", WrenchStamped, self._wrench_cb
        )

    def _pose_cb(self, msg):
        self.latest_pose = msg

    def _wrench_cb(self, msg):
        self.latest_wrench = msg
        self.latest_wrench_sequence += 1
        release_threshold = float(
            self.force.get(
                "contact_release_threshold_N",
                min(0.3, 0.5 * float(self.force["contact_threshold_N"])),
            )
        )
        if abs(msg.wrench.force.z) <= release_threshold:
            self.last_unloaded_wrench_sequence = self.latest_wrench_sequence
        force = msg.wrench.force
        magnitude = math.sqrt(force.x ** 2 + force.y ** 2 + force.z ** 2)
        if magnitude > float(self.force["maximum_force_N"]):
            rospy.logerr("Force safety limit exceeded: %.3f N", magnitude)
            self.abort_event.set()

    def _target_pose(self, angle_deg):
        half = math.radians(float(angle_deg)) / 2.0
        local_rotation = np.concatenate((
            self.rotation_axis * math.sin(half),
            [math.cos(half)],
        ))
        target_q = _quat_normalize(
            _quat_multiply(self.reference_q, local_rotation)
        )
        pos = self.reference["position"]
        msg = PoseStamped()
        msg.header.frame_id = self.reference.get("frame_id", "iiwa_link_0")
        msg.pose.position.x = float(pos["x"])
        msg.pose.position.y = float(pos["y"])
        msg.pose.position.z = float(pos["z"]) + float(self.sweep["clearance_m"])
        msg.pose.orientation.x = target_q[0]
        msg.pose.orientation.y = target_q[1]
        msg.pose.orientation.z = target_q[2]
        msg.pose.orientation.w = target_q[3]
        return msg

    def _publish_goal_and_wait(self, target):
        target.header.stamp = rospy.Time.now()
        self.goal_pub.publish(target)
        # deadline = time.monotonic() + float(self.sweep["pose_timeout_s"])
        # stable_since = None
        # while time.monotonic() < deadline and not rospy.is_shutdown():
        #     if self.abort_event.is_set():
        #         raise RuntimeError("Experiment safety abort")
        #     # current = self.latest_pose
        #     # if current is not None:
        #     #     p = current.transform.translation
        #     #     tp = target.pose.position
        #     #     position_error = math.sqrt(
        #     #         (p.x - tp.x) ** 2 + (p.y - tp.y) ** 2 + (p.z - tp.z) ** 2
        #     #     )
        #     #     q = current.transform.rotation
        #     #     angle_error = _angle_between_quaternions(
        #     #         [q.x, q.y, q.z, q.w],
        #     #         [target.pose.orientation.x, target.pose.orientation.y,
        #     #          target.pose.orientation.z, target.pose.orientation.w],
        #     #     )
        #     #     reached = (
        #     #         position_error <= float(self.sweep["pose_position_tolerance_m"])
        #     #         and math.degrees(angle_error)
        #     #         <= float(self.sweep["pose_angle_tolerance_deg"])
        #     #     )
        #     #     if reached:
        #     #         stable_since = stable_since or time.monotonic()
        #     #         if time.monotonic() - stable_since >= float(self.sweep["settle_time_s"]):
        #     #             return
        #     #     else:
        #     #         stable_since = None
        rospy.sleep(float(self.sweep["pose_timeout_s"]))
        # raise RuntimeError("Timed out waiting for the commanded pose")

    def _toggle_process(self, state, name, launch_file):
        print("Toggle")
        if state:
            print("Launch process %s", self.uuid)
            if name in self.processes and self.processes[name].is_alive():
                raise RuntimeError("{} is already running".format(name))
            process = RosLaunchProcess(
                self.uuid, "picobot_control", launch_file, self.status_queue
            )
            process.start()
            self.processes[name] = process
            time.sleep(0.5)
            if not process.is_alive():
                raise RuntimeError("{} failed to start".format(name))
        elif name in self.processes:
            # Match picobot_gui.toggle_process and toggle_force_controller.
            print("Stopping process %s", self.uuid)
            self.processes[name].terminate()
            self.processes[name].join()
            del self.processes[name]

    def _force_configuration(self):
        target = float(self.force["desired_force_N"])
        return {
            "desired_force": target,
            "auto_ramp_force": bool(self.force["auto_ramp"]),
            "ramp_start_force": 0.0,
            "ramp_max_force": target,
            "force_ramp_rate": float(self.force["ramp_rate_N_s"]),
            # picobot_gui slider value is speed_mm_s * 10, then / 1,000,000.
            "max_dZ": float(self.force["maximum_speed_mm_s"]) / 100000.0,
            # 0 disables the travel guard; validation defaults to a still-safe
            # 12 cm bound instead of the old hard-coded 6 cm.
            "max_travel_m": float(self.force.get("maximum_travel_m", 0.12)),
            "orientation_mode": 0,
            "enable_thz_orientation": False,
        }

    def _bias_force(self):
        rospy.wait_for_service(
            "/set_sensor_bias",
            timeout=float(self.force.get("wrench_start_timeout_s", 12.0)),
        )
        proxy = rospy.ServiceProxy("/set_sensor_bias", SensorBias)
        response = proxy(SensorBiasRequest(ft_sensor_bias=True))
        if not response.success:
            raise RuntimeError("The picobot_gui force-bias service rejected the request")
        # The service acknowledges the request immediately. The biased topic
        # starts only after sensor_grav_comp has collected its configured bias
        # samples, so do not launch force control until that message exists.
        self.latest_wrench = rospy.wait_for_message(
            "/cartesian_wrench_tool_biased",
            WrenchStamped,
            timeout=float(self.force.get("bias_result_timeout_s", 5.0)),
        )
        rospy.loginfo("Force bias complete; fresh biased wrench received")

    def _ensure_wrench_ready(self):
        try:
            rospy.wait_for_service("/set_sensor_bias", timeout=1.0)
            rospy.loginfo("Reusing the running picobot_gui Get Force pipeline")
        except rospy.ROSException:
            if not self.force.get("auto_start_wrench", True):
                raise RuntimeError(
                    "Get Force is OFF and force/auto_start_wrench is false"
                )
            rospy.loginfo(
                "Get Force service is absent; launching the GUI's get_wrench.launch"
            )
            self._toggle_process(
                True, "wrench", [self.wrench_launch]
            )
            self.started_wrench = True
            rospy.wait_for_service(
                "/set_sensor_bias",
                timeout=float(self.force.get("wrench_start_timeout_s", 12.0)),
            )

        # sensor_grav_comp needs to fill its filter buffer before producing a
        # usable gravity-compensated wrench.
        rospy.wait_for_message(
            "/cartesian_wrench_tool",
            WrenchStamped,
            timeout=float(self.force.get("wrench_start_timeout_s", 12.0)),
        )
        rospy.loginfo("Get Force pipeline is ready")

    def _start_force(self):
        config = self._force_configuration()
        launch_file = [self.force_launch]
        launch_file.extend([
            "desired_force:={}".format(config["desired_force"]),
            "auto_ramp_force:={}".format(
                "true" if config["auto_ramp_force"] else "false"
            ),
            "ramp_start_force:={}".format(config["ramp_start_force"]),
            "ramp_max_force:={}".format(config["ramp_max_force"]),
            "force_ramp_rate:={}".format(config["force_ramp_rate"]),
            "max_dZ:={}".format(config["max_dZ"]),
            "max_travel_m:={}".format(config["max_travel_m"]),
            "orientation_mode:={}".format(config["orientation_mode"]),
            "enable_thz_orientation:=false",
        ])
        self._toggle_process(True, "force_controller", launch_file)
        self.force_active = True
        client = DynamicReconfigureClient("/force_controller", timeout=5)
        descriptions = client.get_parameter_descriptions(timeout=2) or []
        supported = {item["name"] for item in descriptions}
        update = {k: v for k, v in config.items() if not supported or k in supported}
        client.update_configuration(update)

    def _stop_force(self):
        if self.force_active:
            try:
                self._toggle_process(False, "force_controller", None)
            finally:
                self.force_active = False

    def _wait_for_contact(self, after_sequence=None, require_release=True):
        deadline = time.monotonic() + float(self.force["contact_timeout_s"])
        threshold = float(self.force["contact_threshold_N"])
        release_threshold = float(
            self.force.get(
                "contact_release_threshold_N",
                min(0.3, 0.5 * threshold),
            )
        )
        confirm_duration = float(
            self.force.get("contact_confirm_duration_s", 0.1)
        )
        stable_since = None
        if after_sequence is None:
            after_sequence = self.latest_wrench_sequence
        last_sequence = int(after_sequence)
        released = (
            not require_release
            or self.last_unloaded_wrench_sequence > int(after_sequence)
        )
        rospy.loginfo(
            "Waiting for a new contact: first abs(biased Fz) <= %.3f N, "
            "then >= %.3f N for %.3f s",
            release_threshold,
            threshold,
            confirm_duration,
        )
        while time.monotonic() < deadline and not rospy.is_shutdown():
            if self.abort_event.is_set():
                raise RuntimeError("Experiment safety abort")
            current_sequence = self.latest_wrench_sequence
            current_wrench = self.latest_wrench
            if current_wrench is not None and current_sequence > last_sequence:
                last_sequence = current_sequence
                force_z = abs(current_wrench.wrench.force.z)
                if force_z <= release_threshold:
                    released = True
                    stable_since = None
                elif released and force_z >= threshold:
                    stable_since = stable_since or time.monotonic()
                    if time.monotonic() - stable_since >= confirm_duration:
                        return {
                            "wrench_sequence": current_sequence,
                            "abs_biased_fz_N": force_z,
                            "release_observed": True,
                        }
                else:
                    stable_since = None
            rospy.sleep(0.02)
        raise RuntimeError(
            "Timed out waiting for a fresh force contact "
            "(release observed: {})".format(released)
        )

    def _wait_before_server_start(self):
        delay = float(self.thz.get("server_start_delay_s", 6.0))
        if delay <= 0:
            return
        rospy.loginfo(
            "Force contact reached; keeping the stage server disconnected for %.1f s",
            delay,
        )
        deadline = time.monotonic() + delay
        while time.monotonic() < deadline and not rospy.is_shutdown():
            if self.abort_event.is_set():
                raise RuntimeError("Experiment safety abort")
            rospy.sleep(min(0.1, max(0.0, deadline - time.monotonic())))

    def _start_bag(self, path):
        launch_file = [
            self.bag_launch,
            "file:={}".format(path),
            "record_pointcloud:={}".format(
                "true" if self.recording.get("record_pointcloud", False) else "false"
            ),
            "record_realsense_images:={}".format(
                "true"
                if self.recording.get("record_realsense_images", False)
                else "false"
            ),
            "stop_after_contact_s:={}".format(
                float(self.recording.get("stop_after_contact_s", 10.0))
            ),
            "max_duration_s:={}".format(
                float(self.recording.get("maximum_duration_s", 45.0))
            ),
        ]
        self._toggle_process(True, "record_bag", launch_file)

    def _stop_bag(self):
        self._toggle_process(False, "record_bag", None)

    def _publish_metadata(self, trial_name, angle, target, phase):
        data = {
            "trial_name": trial_name,
            "angle_deg": float(angle),
            "phase": phase,
            "stamp": rospy.Time.now().to_sec(),
            "reference_pose": self.reference,
            "target_pose": {
                "position": {
                    "x": target.pose.position.x,
                    "y": target.pose.position.y,
                    "z": target.pose.position.z,
                },
                "orientation": {
                    "x": target.pose.orientation.x,
                    "y": target.pose.orientation.y,
                    "z": target.pose.orientation.z,
                    "w": target.pose.orientation.w,
                },
            },
            "force": self.force,
            "thz": self.thz,
            "rotation_axis_xyz": self.rotation_axis.tolist(),
            "rotation_axis_frame": self.rotation_axis_frame,
        }
        if self.latest_pose is not None:
            translation = self.latest_pose.transform.translation
            rotation = self.latest_pose.transform.rotation
            data["measured_tool_pose"] = {
                "stamp": self.latest_pose.header.stamp.to_sec(),
                "position": {
                    "x": translation.x,
                    "y": translation.y,
                    "z": translation.z,
                },
                "orientation": {
                    "x": rotation.x,
                    "y": rotation.y,
                    "z": rotation.z,
                    "w": rotation.w,
                },
            }
        if self.latest_wrench is not None:
            force = self.latest_wrench.wrench.force
            torque = self.latest_wrench.wrench.torque
            data["measured_biased_wrench"] = {
                "stamp": self.latest_wrench.header.stamp.to_sec(),
                "force": {"x": force.x, "y": force.y, "z": force.z},
                "torque": {"x": torque.x, "y": torque.y, "z": torque.z},
            }
        self.metadata_pub.publish(String(data=json.dumps(data, sort_keys=True)))

    def _scan(
        self,
        output_path,
        reference_npz=None,
        stop_force_on_complete=True,
        load_result=True,
    ):
        runner = os.path.join(
            os.path.dirname(os.path.abspath(__file__)),
            "air_gap_image_measurement.py",
        )
        command = [
            sys.executable, runner,
            "--server-url", self.thz["server_url"],
            "--output", output_path,
            "--terasmart-ip", self.thz["terasmart_ip_on_server"],
            "--terasmart-port", str(self.thz["terasmart_port"]),
            "--point-seconds", str(self.thz["point_duration_s"]),
            "--xmin", str(self.thz["xmin_mm"]),
            "--xmax", str(self.thz["xmax_mm"]),
            "--ymin", str(self.thz["ymin_mm"]),
            "--ymax", str(self.thz["ymax_mm"]),
            "--dy", str(self.thz["step_mm"]),
            "--position-tolerance", str(self.thz["position_tolerance_mm"]),
            "--move-timeout", str(self.thz["move_timeout_s"]),
            "--home-timeout", str(self.thz.get("home_timeout_s", 60.0)),
            "--turn-settle", str(self.thz.get("turn_settle_s", 0.25)),
            "--request-retries", str(self.thz.get("request_retries", 5)),
            "--request-retry-delay", str(
                self.thz.get("request_retry_delay_s", 0.5)
            ),
            "--visualization-hold", str(self.thz["visualization_hold_s"]),
            "--probe-radius", str(self.thz["probe_radius_mm"]),
            "--air-gap-processing-source",
            os.path.expanduser(self.thz["air_gap_processing_source"]),
        ]
        if self.thz.get("initialize_devices", True):
            command.append("--initialize")
        if self.thz.get("live_visualization", True):
            command.append("--visualize")
        if reference_npz:
            command.extend(["--reference-npz", str(reference_npz)])
        # This is the first point at which the remote server is contacted. The
        # local force controller is already active and settled before Popen.
        self.status_pub.publish(String(data="server_initializing"))
        self.thz_process = subprocess.Popen(
            command,
            stdin=subprocess.PIPE,
            stdout=subprocess.PIPE,
            stderr=None,
            text=True,
            bufsize=1,
        )
        remote_failure = None
        try:
            for line in self.thz_process.stdout:
                message = json.loads(line)
                event = message.get("event")
                self.status_pub.publish(String(data=event or "unknown"))
                if event == "reference_ready":
                    # Force contact was established before the child/server
                    # started. Release the child to point and image acquisition.
                    self.thz_process.stdin.write("CONTINUE\n")
                    self.thz_process.stdin.flush()
                elif event == "completed":
                    # Acquisition is complete; release robot force immediately
                    # while the result visualization remains on screen.
                    if stop_force_on_complete:
                        self._stop_force()
                    break
                elif event == "image_node":
                    stage = PointStamped()
                    stage.header.stamp = rospy.Time.from_sec(float(message["stamp"]))
                    stage.header.frame_id = "thz_stage"
                    stage.point.x = float(message["x_mm"]) / 1000.0
                    stage.point.y = float(message["y_mm"]) / 1000.0
                    self.stage_pub.publish(stage)
                    self.sample_pub.publish(
                        UInt32(data=int(message["sample_count"]))
                    )
                elif event == "failed":
                    remote_failure = message.get("error", "unknown stage error")
                if self.abort_event.is_set():
                    raise RuntimeError("Experiment safety abort")
            return_code = self.thz_process.wait(
                timeout=max(
                    10.0,
                    float(self.thz.get("visualization_hold_s", 0.0)) + 5.0,
                )
            )
            if return_code != 0 or remote_failure:
                raise StageScanError(
                    "{} (client exit code {})".format(
                        remote_failure or "Air-gap image measurement failed",
                        return_code,
                    )
                )
        finally:
            if self.thz_process is not None and self.thz_process.poll() is None:
                self.thz_process.terminate()
                self.thz_process.wait(timeout=5)
            self.thz_process = None
        if not load_result:
            return {}
        with np.load(output_path, allow_pickle=False) as saved:
            return {name: saved[name] for name in saved.files}

    def _trial_name(self, angle):
        stamp = datetime.now().strftime("%Y%m%d_%H%M%S")
        angle_text = "{:03d}".format(int(round(float(angle))))
        return "{}_{}deg_{}".format(self.recording["prefix"], angle_text, stamp)

    def _run_trial(self, angle):
        lift_target = self._target_pose(0.0)
        target = self._target_pose(angle)
        trial_name = self._trial_name(angle)
        output_dir = os.path.expanduser(self.recording["output_directory"])
        bag_path = os.path.join(output_dir, trial_name + ".bag")
        thz_path = os.path.join(output_dir, trial_name + "_thz.npz")
        os.makedirs(output_dir, exist_ok=True)

        if self.dry_run:
            rospy.loginfo(
                "DRY RUN %s axis=(%.4f, %.4f, %.4f) target=(%.6f, %.6f, %.6f) "
                "q=(%.7f, %.7f, %.7f, %.7f)",
                trial_name,
                self.rotation_axis[0], self.rotation_axis[1], self.rotation_axis[2],
                target.pose.position.x, target.pose.position.y,
                target.pose.position.z, target.pose.orientation.x,
                target.pose.orientation.y, target.pose.orientation.z,
                target.pose.orientation.w,
            )
            # self._publish_goal_and_wait(lift_target)
            self._publish_goal_and_wait(target)
            
            return
        
        rospy.loginfo("Starting trial %s", trial_name)
        # Make clearance first with the reference orientation, then rotate at
        # clearance as two explicit robot motions.
        self._publish_goal_and_wait(lift_target)
        self._publish_goal_and_wait(target)

        # Match picobot_gui: publish a latched anchor before launching the
        # recorder, so it captures the bias process as well as the later force
        # contact and THz measurement.
        anchor = RosTimeMsg(data=rospy.Time.now())
        self.contact_pub.publish(Bool(data=False))
        self.anchor_pub.publish(anchor)
        self._start_bag(bag_path)
        try:
            self.status_pub.publish(String(data="force_bias"))
            self._bias_force()

            # Record a pre-force robot/wrench reference after bias and before
            # the force controller changes the contact state.
            self.status_pub.publish(String(data="pre_force_reference"))
            self._publish_metadata(
                trial_name, angle, target, "pre_force_reference"
            )
            rospy.sleep(float(self.recording.get("pre_force_reference_s", 1.0)))

            # Do not construct the HTTP scan child until local force contact is
            # established. This prevents stage initialization/motion from
            # disturbing the sensor bias or initial force-controller contact.
            self.status_pub.publish(String(data="force_controller_start"))
            force_start_sequence = self.latest_wrench_sequence
            self._start_force()
            self._wait_for_contact(after_sequence=force_start_sequence)
            self.contact_pub.publish(Bool(data=True))
            self.status_pub.publish(String(data="force_contact_settling"))
            self._wait_before_server_start()

            self._publish_metadata(trial_name, angle, target, "reference")
            # The HTTP client writes this same file incrementally: reference,
            # point data, then the completed image data.
            partial_thz_path = thz_path
            result = self._scan(partial_thz_path)
            self._stop_force()
            rospy.sleep(float(self.recording["unload_recording_s"]))
            self._publish_metadata(trial_name, angle, target, "completed")
            np.savez_compressed(
                thz_path,
                trial_name=trial_name,
                angle_deg=float(angle),
                rotation_axis_xyz=self.rotation_axis,
                rotation_axis_frame=self.rotation_axis_frame,
                recording_start_ros_time=anchor.data.to_sec(),
                reference_pose_json=json.dumps(self.reference, sort_keys=True),
                target_pose_json=json.dumps({
                    "position": [target.pose.position.x, target.pose.position.y, target.pose.position.z],
                    "orientation": [target.pose.orientation.x, target.pose.orientation.y,
                                    target.pose.orientation.z, target.pose.orientation.w],
                }, sort_keys=True),
                **result
            )
            rospy.loginfo("Saved %s and %s", bag_path, thz_path)
        finally:
            self._stop_force()
            self._stop_bag()
            # The force controller may have displaced the tool along local Z.
            # Unload immediately on both success and stage failure, before a
            # reconnect wait or the next angle.
            self._publish_goal_and_wait(target)

    def run(self):
        if not self.dry_run:
            self._ensure_wrench_ready()
        retry_limit = int(self.thz.get("stage_retry_limit", -1))
        retry_interval = float(self.thz.get("stage_retry_interval_s", 10.0))
        for angle in self.angles:
            if self.abort_event.is_set() or rospy.is_shutdown():
                break
            retries = 0
            while not rospy.is_shutdown() and not self.abort_event.is_set():
                try:
                    self._run_trial(float(angle))
                    break
                except StageScanError as exc:
                    retries += 1
                    self._stop_force()
                    self._stop_bag()
                    self.status_pub.publish(String(data="stage_reconnect_wait"))
                    rospy.logerr(
                        "Stage scan failed at %.1f deg: %s",
                        float(angle), exc,
                    )
                    if retry_limit >= 0 and retries > retry_limit:
                        raise
                    rospy.logwarn(
                        "Current %.1f deg trial is paused. Reconnect the stage/server; "
                        "the same angle will retry in %.1f s (attempt %d).",
                        float(angle), retry_interval, retries + 1,
                    )
                    rospy.sleep(retry_interval)

    def cleanup(self):
        self.abort_event.set()
        if self.thz_process is not None and self.thz_process.poll() is None:
            self.thz_process.terminate()
        self._stop_force()
        self._stop_bag()
        if self.started_wrench:
            self._toggle_process(False, "wrench", None)
            self.started_wrench = False


def main():
    rospy.init_node("angle_force_thz_sweep", anonymous=False)
    node = AngleForceThzSweep()
    rospy.on_shutdown(node.cleanup)
    try:
        node.run()
    except Exception as exc:
        rospy.logfatal("Angle/force/THz sweep failed: %s", exc)
        node.cleanup()
        raise


if __name__ == "__main__":
    main()
