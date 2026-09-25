#!/usr/bin/env python3
"""Run paired pre/post-correction Air Gap validation trials."""

import copy
import importlib.util
import json
import math
import os
import shutil
import subprocess
import sys
import time
from datetime import datetime
from pathlib import Path

import numpy as np
import requests
import rosnode
import rospy
from dynamic_reconfigure.client import Client as DynamicReconfigureClient
from geometry_msgs.msg import PointStamped, PoseStamped, TransformStamped
from std_msgs.msg import Bool, Float64, String, Time as RosTimeMsg, UInt32
from std_srvs.srv import SetBool

_BASE_SCRIPT = os.path.join(
    os.path.dirname(os.path.abspath(__file__)),
    "angle_force_thz_sweep.py",
)
_BASE_SPEC = importlib.util.spec_from_file_location(
    "picobot_angle_force_thz_sweep_source",
    _BASE_SCRIPT,
)
_BASE_MODULE = importlib.util.module_from_spec(_BASE_SPEC)
sys.modules[_BASE_SPEC.name] = _BASE_MODULE
_BASE_SPEC.loader.exec_module(_BASE_MODULE)
AngleForceThzSweep = _BASE_MODULE.AngleForceThzSweep
StageScanError = _BASE_MODULE.StageScanError
_quat_multiply = _BASE_MODULE._quat_multiply
_quat_normalize = _BASE_MODULE._quat_normalize


def _axis_angle_quaternion(axis, angle_deg):
    half = 0.5 * math.radians(float(angle_deg))
    vector = {
        "x": np.asarray([1.0, 0.0, 0.0]),
        "y": np.asarray([0.0, 1.0, 0.0]),
        "z": np.asarray([0.0, 0.0, 1.0]),
    }[axis]
    return np.concatenate((vector * math.sin(half), [math.cos(half)]))


def _rotate_vector(quaternion, vector):
    q = _quat_normalize(quaternion)
    conjugate = np.asarray([-q[0], -q[1], -q[2], q[3]])
    return _quat_multiply(
        _quat_multiply(q, np.asarray([*vector, 0.0])), conjugate
    )[:3]


def _pose_dict(message):
    if message is None:
        return None
    if isinstance(message, TransformStamped):
        position = message.transform.translation
        orientation = message.transform.rotation
        frame_id = message.header.frame_id
        stamp = message.header.stamp.to_sec()
    else:
        position = message.pose.position
        orientation = message.pose.orientation
        frame_id = message.header.frame_id
        stamp = message.header.stamp.to_sec()
    return {
        "frame_id": frame_id,
        "stamp": stamp,
        "position": [position.x, position.y, position.z],
        "orientation": [
            orientation.x,
            orientation.y,
            orientation.z,
            orientation.w,
        ],
    }


class AirGapValidationSweep(AngleForceThzSweep):
    def __init__(self, use_reference_pose=True, generate_angle_trials=True):
        super().__init__(require_reference_pose=use_reference_pose)
        self.validation = rospy.get_param("~validation")
        self.angle_trials = (
            self._generate_angle_trials() if generate_angle_trials else []
        )
        self.airgap_result = None
        self.airgap_data_ready = False
        self.panel_publish_status = None
        self.latest_correction_target = None
        self.latest_correction_decision = None
        self.panel_gain_status = None

        self.airgap_fetch_pub = rospy.Publisher(
            "/thz_fetch", Bool, queue_size=1
        )
        self.panel_start_pub = rospy.Publisher(
            "/air_gap_control_panel/start_request", Bool, queue_size=1
        )
        self.panel_fetch_pub = rospy.Publisher(
            "/air_gap_control_panel/fetch_request", Bool, queue_size=1
        )
        self.panel_publish_pub = rospy.Publisher(
            "/air_gap_control_panel/publish_request", Bool, queue_size=1
        )
        self.panel_publish_retract_only_pub = rospy.Publisher(
            "/air_gap_control_panel/publish_retract_only_request",
            Bool,
            queue_size=1,
        )
        self.panel_gain_request_pub = rospy.Publisher(
            "/air_gap_control_panel/thz_gain_request",
            Float64,
            queue_size=1,
        )
        rospy.Subscriber(
            "/thz_bridge/fetch_result", String, self._airgap_result_cb
        )
        rospy.Subscriber(
            "/thz_bridge/data_ready", Bool, self._airgap_ready_cb
        )
        rospy.Subscriber(
            "/air_gap_control_panel/publish_status",
            String,
            self._panel_publish_status_cb,
        )
        rospy.Subscriber(
            "/thz_bridge/correction_target",
            PoseStamped,
            self._correction_target_cb,
        )
        self.correction_decision_sub = rospy.Subscriber(
            "/thz_bridge/correction_decision",
            String,
            self._correction_decision_cb,
        )
        rospy.Subscriber(
            "/air_gap_control_panel/thz_gain_status",
            Float64,
            self._panel_gain_status_cb,
        )

        stamp = datetime.now().strftime("%Y%m%d_%H%M%S")
        prefix = self.validation.get("session_prefix", "airgap_validation")
        self.session_id = "{}_{}".format(prefix, stamp)
        self.session_dir = Path(
            os.path.expanduser(self.recording["output_directory"])
        ) / self.session_id
        self.session_dir.mkdir(parents=True, exist_ok=True)
        self.current_manifest = None
        self.current_manifest_path = None
        self._write_session_plan()

    def _generate_angle_trials(self):
        explicit = self.validation.get("angle_pairs_deg", [])
        if explicit:
            pairs = [
                (float(item["x"]), float(item["y"]))
                if isinstance(item, dict)
                else (float(item[0]), float(item[1]))
                for item in explicit
            ]
        else:
            random_config = self.validation["random_angles"]
            count = int(random_config.get("count", 6))
            seed = int(random_config.get("seed", 20260807))
            minimum = float(random_config.get("minimum_abs_deg", 5.0))
            maximum = float(random_config.get("maximum_abs_deg", 14.0))
            resolution = float(random_config.get("resolution_deg", 1.0))
            if count <= 0 or resolution <= 0 or maximum < minimum:
                raise ValueError("Invalid validation/random_angles settings")
            magnitudes = np.arange(
                minimum,
                maximum + 0.5 * resolution,
                resolution,
                dtype=float,
            )
            if len(magnitudes) == 0:
                raise ValueError("The random angle grid is empty")
            rng = np.random.default_rng(seed)
            quadrants = [(1, 1), (1, -1), (-1, 1), (-1, -1)]
            pairs = []
            used = set()
            while len(pairs) < count:
                order = rng.permutation(len(quadrants))
                for quadrant_index in order:
                    sx, sy = quadrants[int(quadrant_index)]
                    for _ in range(100):
                        x = float(sx * rng.choice(magnitudes))
                        y = float(sy * rng.choice(magnitudes))
                        key = (round(x, 9), round(y, 9))
                        if key not in used:
                            used.add(key)
                            pairs.append((x, y))
                            break
                    if len(pairs) >= count:
                        break
        lower = float(self.validation.get("minimum_abs_angle_deg", 5.0))
        upper = float(self.validation.get("maximum_abs_angle_deg", 14.0))
        for x_angle, y_angle in pairs:
            if not lower <= abs(x_angle) <= upper:
                raise ValueError("X angle {} is outside [{}, {}]".format(
                    x_angle, lower, upper
                ))
            if not lower <= abs(y_angle) <= upper:
                raise ValueError("Y angle {} is outside [{}, {}]".format(
                    y_angle, lower, upper
                ))
        return [
            {"index": index + 1, "x_deg": pair[0], "y_deg": pair[1]}
            for index, pair in enumerate(pairs)
        ]

    def _relative_quaternion(self, x_deg, y_deg):
        angles = {"x": float(x_deg), "y": float(y_deg)}
        result = np.asarray([0.0, 0.0, 0.0, 1.0])
        order = str(self.validation.get("rotation_order", "xy")).lower()
        if sorted(order) != ["x", "y"]:
            raise ValueError("validation/rotation_order must be xy or yx")
        for axis in order:
            result = _quat_multiply(
                result,
                _axis_angle_quaternion(axis, angles[axis]),
            )
        return _quat_normalize(result)

    def _target_pose_pair(self, x_deg, y_deg):
        relative = self._relative_quaternion(x_deg, y_deg)
        target_q = _quat_normalize(_quat_multiply(self.reference_q, relative))
        position = self.reference["position"]
        target = PoseStamped()
        target.header.frame_id = self.reference.get("frame_id", "iiwa_link_0")
        target.pose.position.x = float(position["x"])
        target.pose.position.y = float(position["y"])
        target.pose.position.z = (
            float(position["z"]) + float(self.sweep["clearance_m"])
        )
        target.pose.orientation.x = target_q[0]
        target.pose.orientation.y = target_q[1]
        target.pose.orientation.z = target_q[2]
        target.pose.orientation.w = target_q[3]
        return target

    def _plane_truth(self, trial):
        relative = self._relative_quaternion(
            trial["x_deg"], trial["y_deg"]
        )
        normal = _rotate_vector(relative, [0.0, 0.0, 1.0])
        slopes = [float("nan"), float("nan")]
        if abs(normal[2]) > 1e-9:
            slopes = [-float(normal[0] / normal[2]), -float(normal[1] / normal[2])]
        return {
            "relative_quaternion_xyzw": relative.tolist(),
            "normal_in_reference_tool_frame": normal.tolist(),
            "plane_dz_dx": slopes[0],
            "plane_dz_dy": slopes[1],
            "rotation_order": self.validation.get("rotation_order", "xy"),
        }

    def _write_json(self, path, payload):
        path = Path(path)
        path.parent.mkdir(parents=True, exist_ok=True)
        temporary = path.with_suffix(path.suffix + ".tmp")
        with temporary.open("w") as stream:
            json.dump(payload, stream, indent=2, sort_keys=True)
            stream.write("\n")
        os.replace(str(temporary), str(path))

    def _write_session_plan(self):
        self._write_json(self.session_dir / "angle_plan.json", {
            "schema_version": 2,
            "session_id": self.session_id,
            "created_wall_time": time.time(),
            "random_seed": self.validation.get("random_angles", {}).get("seed"),
            "angle_trials": self.angle_trials,
            "validation_config": self.validation,
            "reference_pose": self.reference,
            "force_config": self.force,
            "thz_config": self.thz,
        })

    def _save_manifest(self):
        if self.current_manifest is not None:
            self._write_json(self.current_manifest_path, self.current_manifest)

    def _event(self, phase, state, **details):
        event = {
            "phase": phase,
            "state": state,
            "ros_time": rospy.Time.now().to_sec(),
            "wall_time": time.time(),
        }
        event.update(details)
        self.current_manifest["events"].append(event)
        trial = self.current_manifest.get("trial", {})
        self.metadata_pub.publish(String(data=json.dumps({
            "schema_version": 1,
            "session_id": self.session_id,
            "trial_index": trial.get("index"),
            "attempt": trial.get("attempt", 1),
            "commanded_x_deg": trial.get("x_deg"),
            "commanded_y_deg": trial.get("y_deg"),
            "phase": phase,
            "state": state,
            "ros_time": event["ros_time"],
            "wall_time": event["wall_time"],
        }, sort_keys=True)))
        self.status_pub.publish(String(data="{}:{}".format(phase, state)))
        self._save_manifest()

    def _airgap_result_cb(self, message):
        try:
            self.airgap_result = json.loads(message.data)
        except (TypeError, ValueError):
            self.airgap_result = {"state": "failed", "error": message.data}

    def _airgap_ready_cb(self, message):
        self.airgap_data_ready = bool(message.data)

    def _panel_publish_status_cb(self, message):
        try:
            self.panel_publish_status = json.loads(message.data)
        except (TypeError, ValueError):
            self.panel_publish_status = {
                "text": message.data,
                "stamp": rospy.Time.now().to_sec(),
            }

    def _correction_target_cb(self, message):
        self.latest_correction_target = message

    def _correction_decision_cb(self, message):
        try:
            self.latest_correction_decision = json.loads(message.data)
        except (TypeError, ValueError):
            self.latest_correction_decision = {
                "stamp": rospy.Time.now().to_sec(),
                "strategy_used": "invalid_decision_payload",
                "reason": message.data,
            }

    def _panel_gain_status_cb(self, message):
        self.panel_gain_status = float(message.data)

    def _http_json(self, url, timeout=3.0):
        try:
            session = requests.Session()
            session.trust_env = False
            response = session.get(url, timeout=timeout)
            response.raise_for_status()
            payload = response.json()
            if not isinstance(payload, dict):
                raise ValueError("expected a JSON object")
            return payload
        except (requests.RequestException, ValueError) as exc:
            raise StageScanError(
                "Air Gap client endpoint {} is unavailable: {}".format(
                    url, exc
                )
            ) from exc

    def _check_airgap_system(self):
        health = self._http_json(self.validation["airgap_health_url"])
        if not health.get("hardware_enabled", False):
            raise StageScanError(
                "Air Gap client is running with stage disabled"
            )
        if (
            bool(self.validation.get("require_early_stop", True))
            and not health.get("early_stop_enabled", False)
        ):
            raise StageScanError(
                "Air Gap client is running without the required safe "
                "segment-boundary early stop; restart it from the updated panel"
            )
        deadline = time.monotonic() + float(
            self.validation.get("interface_timeout_s", 10.0)
        )
        while time.monotonic() < deadline:
            if self.abort_event.is_set() or rospy.is_shutdown():
                raise RuntimeError("Experiment safety abort")
            if (
                self.airgap_fetch_pub.get_num_connections() > 0
                and self.panel_fetch_pub.get_num_connections() > 0
                and self.panel_publish_retract_only_pub.get_num_connections() > 0
                and self.panel_gain_request_pub.get_num_connections() > 0
                and self.correction_decision_sub.get_num_connections() > 0
            ):
                return health
            rospy.sleep(0.1)
        raise StageScanError(
            "Air Gap Panel/bridge automation or smart correction-decision "
            "topic is unavailable; restart and keep the updated Air Gap Panel "
            "open"
        )

    def _configure_panel_correction_gain(self, phase="correction"):
        gain = float(
            self.validation.get("correction_gain_rad_per_m", 52.0)
        )
        if not 0.0 <= gain <= 200.0:
            raise ValueError(
                "validation/correction_gain_rad_per_m must be in [0, 200]"
            )
        self.panel_gain_status = None
        deadline = time.monotonic() + float(
            self.validation.get("interface_timeout_s", 10.0)
        )
        while time.monotonic() < deadline and not rospy.is_shutdown():
            if self.abort_event.is_set():
                raise RuntimeError("Experiment safety abort")
            self.panel_gain_request_pub.publish(Float64(data=gain))
            acknowledged = self.panel_gain_status
            if acknowledged is not None and abs(acknowledged - gain) <= 1e-6:
                self._event(
                    phase,
                    "gain_configured",
                    gain_rad_per_m=gain,
                )
                return gain
            rospy.sleep(0.1)
        raise StageScanError(
            "Air Gap Panel did not acknowledge THz correction gain "
            "{:.1f} rad/m; restart the updated panel".format(gain)
        )

    def _configure_bridge_publish_policy(
        self,
        maximum_angle_cap_deg=None,
        phase="correction",
    ):
        strategy = str(
            self.validation.get("publish_strategy", "smart_bounded_v1")
        ).strip()
        if strategy not in {"smart_bounded_v1", "legacy_centroid_gain"}:
            raise ValueError(
                "validation/publish_strategy must be smart_bounded_v1 or "
                "legacy_centroid_gain"
            )
        smart = self.validation.get("smart_publish", {}) or {}
        configured_max_angle = float(
            smart.get("maximum_angle_deg", 6.0)
        )
        if maximum_angle_cap_deg is not None:
            configured_max_angle = min(
                configured_max_angle,
                max(0.0, float(maximum_angle_cap_deg)),
            )
        configured = {
            "publish_strategy": strategy,
            "smart_min_gap_area_fraction": float(
                smart.get("minimum_gap_area_fraction", 0.05)
            ),
            "smart_min_probability_contrast": float(
                smart.get("minimum_probability_contrast", 0.20)
            ),
            "smart_min_gradient_norm_per_mm": float(
                smart.get("minimum_gradient_norm_per_mm", 0.05)
            ),
            "smart_min_plane_r_squared": float(
                smart.get("minimum_plane_r_squared", 0.35)
            ),
            "smart_min_uncertainty_reliability": float(
                smart.get("minimum_uncertainty_reliability", 0.35)
            ),
            "smart_min_covered_cells": int(
                smart.get("minimum_covered_cells", 300)
            ),
            "smart_min_angle_deg": float(
                smart.get("minimum_angle_deg", 1.0)
            ),
            "smart_max_angle_deg": configured_max_angle,
            "smart_max_centroid_fallback_angle_deg": float(
                smart.get("maximum_centroid_fallback_angle_deg", 4.0)
            ),
            "smart_min_centroid_offset_mm": float(
                smart.get("minimum_centroid_offset_mm", 1.0)
            ),
        }
        if not 0.0 <= configured["smart_min_gap_area_fraction"] <= 1.0:
            raise ValueError("smart minimum_gap_area_fraction must be in [0, 1]")
        if configured["smart_min_angle_deg"] < 0.0:
            raise ValueError("smart minimum_angle_deg cannot be negative")
        if configured["smart_max_angle_deg"] < configured["smart_min_angle_deg"]:
            raise ValueError(
                "smart maximum_angle_deg must be at least minimum_angle_deg"
            )
        for name, value in configured.items():
            rospy.set_param("/thz_flask_bridge/" + name, value)
        self._event(
            phase,
            "publish_policy_configured",
            policy=configured,
        )
        return configured

    def _wait_for_airgap_system(self, context="startup"):
        """Wait indefinitely for a reconnectable client/bridge dependency."""
        retry_interval = max(
            0.1,
            float(self.validation.get("system_retry_interval_s", 5.0)),
        )
        warned = False
        while not rospy.is_shutdown() and not self.abort_event.is_set():
            if self.validation.get("auto_start_local_system", True):
                self.panel_start_pub.publish(Bool(data=True))
            try:
                health = self._check_airgap_system()
            except StageScanError as exc:
                warned = True
                self.status_pub.publish(
                    String(data="waiting_for_airgap_system")
                )
                rospy.logwarn_throttle(
                    15.0,
                    "%s: %s; validation remains alive and will retry every "
                    "%.1f s. Keep the Air Gap Panel open; local Start is "
                    "requested automatically.",
                    context,
                    exc,
                    retry_interval,
                )
                rospy.sleep(retry_interval)
                continue
            if warned:
                rospy.loginfo(
                    "%s: Air Gap client/bridge reconnected; resuming", context
                )
            return health
        raise rospy.ROSInterruptException(
            "Shutdown while waiting for Air Gap client/bridge"
        )

    def _force_service(self, enabled):
        service_name = self.validation.get(
            "force_controller_service", "/picobot_gui/set_force_controller"
        )
        rospy.wait_for_service(service_name, timeout=5.0)
        response = rospy.ServiceProxy(service_name, SetBool)(bool(enabled))
        if not response.success:
            raise RuntimeError(response.message)

    def _start_force(self):
        self._force_service(True)
        self.force_active = True
        deadline = time.monotonic() + 10.0
        while time.monotonic() < deadline:
            if any(
                name == "/force_controller" or name.endswith("/force_controller")
                for name in rosnode.get_node_names()
            ):
                break
            rospy.sleep(0.1)
        config = self._force_configuration()
        client = DynamicReconfigureClient("/force_controller", timeout=5.0)
        descriptions = client.get_parameter_descriptions(timeout=2.0) or []
        supported = {item["name"] for item in descriptions}
        update = {
            key: value for key, value in config.items()
            if not supported or key in supported
        }
        client.update_configuration(update)

    def _stop_force(self):
        if not self.force_active:
            return
        try:
            self._force_service(False)
        finally:
            self.force_active = False

    def _lift_from_current_pose(self):
        current = rospy.wait_for_message(
            "/tool_link_ee_pose", TransformStamped, timeout=2.0
        )
        position = current.transform.translation
        orientation = current.transform.rotation
        quaternion = [
            orientation.x,
            orientation.y,
            orientation.z,
            orientation.w,
        ]
        distance = abs(float(self.validation.get("retract_distance_m", 0.02)))
        offset = _rotate_vector(quaternion, [0.0, 0.0, -distance])
        target = PoseStamped()
        target.header.frame_id = current.header.frame_id or "iiwa_link_0"
        target.header.stamp = rospy.Time.now()
        target.pose.position.x = position.x + offset[0]
        target.pose.position.y = position.y + offset[1]
        target.pose.position.z = position.z + offset[2]
        target.pose.orientation = orientation
        self.goal_pub.publish(target)
        rospy.sleep(float(self.validation.get("retract_wait_s", 6.0)))
        return target

    def _begin_airgap_detection(self):
        previous = self._http_json(
            self.validation["airgap_scan_status_url"]
        )
        previous_scan_id = int(previous.get("scan_id", 0))
        self.airgap_result = None
        self.airgap_data_ready = False
        # Invoke the exact same GUI method as the visible Fetch button. That
        # method performs its bridge-connection guard and then publishes
        # /thz_fetch.
        self.panel_fetch_pub.publish(Bool(data=True))
        deadline = time.monotonic() + float(
            self.validation.get("air_reference_timeout_s", 45.0)
        )
        while time.monotonic() < deadline and not rospy.is_shutdown():
            if self.abort_event.is_set():
                raise RuntimeError("Experiment safety abort")
            status = self._http_json(
                self.validation["airgap_scan_status_url"]
            )
            if int(status.get("scan_id", 0)) > previous_scan_id:
                state = status.get("state")
                if state == "waiting_for_contact":
                    return status
                if state == "failed":
                    raise StageScanError(status.get("error", "Air Gap scan failed"))
            rospy.sleep(0.2)
        raise StageScanError("Timed out waiting for the in-air THz reference")

    def _wait_airgap_result(self):
        deadline = time.monotonic() + float(
            self.validation.get("airgap_scan_timeout_s", 600.0)
        )
        next_status_poll = 0.0
        completed_without_bridge_result_at = None
        while time.monotonic() < deadline and not rospy.is_shutdown():
            if self.abort_event.is_set():
                raise RuntimeError("Experiment safety abort")
            result = self.airgap_result
            if result is not None:
                if result.get("state") == "completed":
                    return copy.deepcopy(result)
                if result.get("state") == "failed":
                    raise StageScanError(result.get("error", "Air Gap fetch failed"))
            now = time.monotonic()
            if now >= next_status_poll:
                next_status_poll = now + 0.5
                status = self._http_json(
                    self.validation["airgap_scan_status_url"]
                )
                state = status.get("state")
                if state == "failed":
                    raise StageScanError(
                        status.get("error", "Air Gap scan failed")
                    )
                if state == "completed":
                    if completed_without_bridge_result_at is None:
                        completed_without_bridge_result_at = now
                    elif now - completed_without_bridge_result_at >= 5.0:
                        raise StageScanError(
                            "Air Gap client completed, but the THz bridge did "
                            "not return its result"
                        )
                if self.airgap_fetch_pub.get_num_connections() == 0:
                    raise StageScanError(
                        "THz bridge disconnected during Air Gap detection"
                    )
            rospy.sleep(0.1)
        raise StageScanError("Timed out waiting for Air Gap detection result")

    def _wait_for_airgap_contact(self, reference_status):
        """Wait for the client that owns the scan to confirm a new contact.

        The old local threshold check could accept a biased-wrench value left
        over from the preceding contact.  The Air Gap client already enforces
        "air reference first, then a new force contact"; use that same state
        transition as the only permission to proceed with this phase.
        """
        scan_id = int(reference_status["scan_id"])
        deadline = time.monotonic() + float(self.force["contact_timeout_s"])
        accepted_states = {"contact_settling", "scanning", "completed"}
        rospy.loginfo(
            "Waiting for Air Gap client scan %d to confirm a new contact",
            scan_id,
        )
        while time.monotonic() < deadline and not rospy.is_shutdown():
            if self.abort_event.is_set():
                raise RuntimeError("Experiment safety abort")
            status = self._http_json(
                self.validation["airgap_scan_status_url"]
            )
            if int(status.get("scan_id", -1)) != scan_id:
                raise StageScanError(
                    "Air Gap scan changed while waiting for contact "
                    "(expected {}, received {})".format(
                        scan_id, status.get("scan_id")
                    )
                )
            state = status.get("state")
            if state in accepted_states:
                return status
            if state == "failed":
                raise StageScanError(
                    status.get("error", "Air Gap contact detection failed")
                )
            rospy.sleep(0.1)
        raise StageScanError(
            "Timed out waiting for Air Gap client scan {} to confirm a new "
            "post-reference contact".format(scan_id)
        )

    def _claim_airgap_artifacts(self, payload, phase_dir):
        phase_dir = Path(phase_dir)
        phase_dir.mkdir(parents=True, exist_ok=True)
        for source_key, filename in (
            ("data_file", "airgap_detection.npz"),
            ("plot_file", "airgap_uncertainty.png"),
        ):
            source_value = payload.get(source_key)
            if not source_value:
                continue
            source = Path(source_value).expanduser()
            destination = phase_dir / filename
            if source.resolve() != destination.resolve():
                shutil.move(str(source), str(destination))
            payload["original_" + source_key] = source_value
            payload[source_key] = str(destination.resolve())
        metrics = self._airgap_metrics(payload.get("data_file"))
        payload["validation_metrics"] = metrics
        self._write_json(phase_dir / "airgap_result.json", payload)
        return payload

    @staticmethod
    def _airgap_metrics(data_file):
        if not data_file:
            return {}
        with np.load(str(data_file), allow_pickle=False) as saved:
            history = json.loads(str(saved["monitor_predictions"].item()))
            first = next(
                (entry for entry in history if entry.get("candidate_stop")),
                None,
            )
            executed = next(
                (
                    entry for entry in history
                    if entry.get("early_stop_executed")
                ),
                None,
            )
            full_distance = float(saved["full_route_distance_mm"])
            scanned_distance = (
                float(saved["scanned_distance_mm"])
                if "scanned_distance_mm" in saved.files
                else full_distance
            )
            early_stop_executed = bool(int(saved["early_stop_executed"]))
            return {
                "monitor_update_count": len(history),
                "candidate_stop_ever": first is not None,
                "first_candidate_stop": first,
                "actual_early_stop": executed,
                "hypothetical_saved_distance_mm": 0.0
                if first is None
                else max(0.0, full_distance - float(first["distance_mm"])),
                "hypothetical_saved_fraction": 0.0
                if first is None or full_distance <= 0.0
                else max(0.0, 1.0 - float(first["distance_mm"]) / full_distance),
                "early_stop_executed": early_stop_executed,
                "early_stop_wall_time": None
                if executed is None
                else float(executed["wall_time"]),
                "early_stop_scan_elapsed_s": None
                if executed is None
                else float(executed["scan_elapsed_s"]),
                "early_stop_segment_boundary_distance_mm": None
                if executed is None
                else float(
                    executed.get(
                        "early_stop_segment_boundary_distance_mm",
                        scanned_distance,
                    )
                ),
                "scanned_distance_mm": scanned_distance,
                "actual_saved_distance_mm": max(
                    0.0, full_distance - scanned_distance
                ),
                "actual_saved_fraction": 0.0
                if full_distance <= 0.0
                else max(0.0, 1.0 - scanned_distance / full_distance),
                "snapshot_count": int(saved["monitor_decision_state"].shape[0]),
            }

    def _run_legacy_square_scan(self, output_path, reference_npz):
        """Run client_original's no-GP square route after a GP scan."""

        runner = os.path.join(
            os.path.dirname(os.path.abspath(__file__)),
            "legacy_square_scan.py",
        )
        square_python = os.path.expanduser(
            self.validation.get(
                "legacy_square_python",
                os.environ.get(
                    "AIRGAP_PYTHON",
                    "/home/picobothz/Videos/venv/bin/python3",
                ),
            )
        )
        if not os.path.isfile(square_python):
            raise StageScanError(
                "Legacy square Python environment is missing: {}".format(
                    square_python
                )
            )
        command = [
            square_python,
            runner,
            "--server-url", self.thz["server_url"],
            "--output", str(output_path),
            "--reference-npz", str(reference_npz),
            "--square-radius", str(
                self.validation.get("legacy_square_radius_mm", 7.0)
            ),
            "--position-tolerance", str(self.thz["position_tolerance_mm"]),
            "--move-timeout", str(self.thz["move_timeout_s"]),
            "--home-timeout", str(self.thz.get("home_timeout_s", 60.0)),
            "--turn-settle", str(self.thz.get("turn_settle_s", 0.25)),
            "--request-retries", str(self.thz.get("request_retries", 5)),
            "--request-retry-delay", str(
                self.thz.get("request_retry_delay_s", 0.5)
            ),
            "--air-gap-processing-source",
            os.path.expanduser(self.thz["air_gap_processing_source"]),
            "--probe-radius", str(self.thz["probe_radius_mm"]),
            "--visualization-hold", str(self.thz["visualization_hold_s"]),
        ]
        if self.thz.get("live_visualization", True):
            command.append("--visualize")

        # The GP client already initialized the remote devices.  This process
        # deliberately does not call /init and does not start another local
        # Flask server; it exclusively owns the stage for this square scan.
        self.status_pub.publish(String(data="legacy_square_starting"))
        self.thz_process = subprocess.Popen(
            command,
            stdin=subprocess.PIPE,
            stdout=subprocess.PIPE,
            stderr=None,
            text=True,
            bufsize=1,
        )
        remote_failure = None
        completed = None
        try:
            for line in self.thz_process.stdout:
                try:
                    message = json.loads(line)
                except ValueError as exc:
                    remote_failure = "Invalid legacy-square event: {} ({})".format(
                        line.strip(), exc
                    )
                    continue
                event = message.get("event")
                self.status_pub.publish(String(data=event or "unknown"))
                if event == "reference_ready":
                    self.thz_process.stdin.write("CONTINUE\n")
                    self.thz_process.stdin.flush()
                elif event == "square_node":
                    stage = PointStamped()
                    stage.header.stamp = rospy.Time.from_sec(
                        float(message["stamp"])
                    )
                    stage.header.frame_id = "thz_stage"
                    stage.point.x = float(message["x_mm"]) / 1000.0
                    stage.point.y = float(message["y_mm"]) / 1000.0
                    self.stage_pub.publish(stage)
                    self.sample_pub.publish(
                        UInt32(data=int(message["sample_count"]))
                    )
                elif event == "completed":
                    completed = copy.deepcopy(message)
                    break
                elif event == "failed":
                    remote_failure = message.get(
                        "error", "unknown legacy square error"
                    )
                if self.abort_event.is_set():
                    raise RuntimeError("Experiment safety abort")
            return_code = self.thz_process.wait(
                timeout=max(
                    10.0,
                    float(self.thz.get("visualization_hold_s", 0.0)) + 5.0,
                )
            )
            if return_code != 0 or remote_failure or completed is None:
                raise StageScanError(
                    "{} (legacy square client exit code {})".format(
                        remote_failure
                        or "Legacy square measurement did not complete",
                        return_code,
                    )
                )
        finally:
            if self.thz_process is not None and self.thz_process.poll() is None:
                self.thz_process.terminate()
                self.thz_process.wait(timeout=5)
            self.thz_process = None

        summary_path = Path(str(output_path)).with_name(
            Path(str(output_path)).stem + "_summary.json"
        )
        with summary_path.open() as stream:
            summary = json.load(stream)
        summary["visualization"] = completed.get("visualization") or None
        return summary

    def _run_measurement_phase(
        self,
        phase,
        phase_dir,
        trial,
        target,
        run_square_scan=None,
    ):
        phase_dir = Path(phase_dir)
        phase_dir.mkdir(parents=True, exist_ok=True)
        bag_path = phase_dir / "force_pose_contact.bag"
        self._event(phase, "air_reference_requested")
        reference_status = self._begin_airgap_detection()
        self._event(phase, "air_reference_ready", status=reference_status)

        # Start only after the potentially slow stage initialization/reference,
        # but still before bias as required. This keeps the bag centred on the
        # bias/contact interval instead of recording the entire THz wait.
        self.contact_pub.publish(Bool(data=False))
        anchor = RosTimeMsg(data=rospy.Time.now())
        self.anchor_pub.publish(anchor)
        self._start_bag(str(bag_path))
        try:
            self.status_pub.publish(String(data="force_bias"))
            self._bias_force()
            self._event(phase, "force_bias_complete", pose=_pose_dict(self.latest_pose))
            self._start_force()
            contact_status = self._wait_for_airgap_contact(reference_status)
            self.contact_pub.publish(Bool(data=True))
            # Keep the exact legacy marker so the short bag closes ten seconds
            # after each phase's confirmed contact.
            self.status_pub.publish(String(data="force_contact_settling"))
            self._event(
                phase,
                "force_contact_confirmed",
                source="airgap_client_scan_status",
                status=contact_status,
                measured_pose=_pose_dict(self.latest_pose),
            )

            airgap = self._wait_airgap_result()
            airgap = self._claim_airgap_artifacts(airgap, phase_dir)
            self._event(
                phase,
                "airgap_detection_complete",
                result=airgap,
                measured_pose=_pose_dict(self.latest_pose),
            )

            square_scan_path = None
            square_scan = None
            should_run_square_scan = (
                bool(self.validation.get("run_legacy_square_scan", True))
                if run_square_scan is None
                else bool(run_square_scan)
            )
            if should_run_square_scan:
                square_scan_path = phase_dir / "legacy_square_scan.npz"
                self._event(
                    phase,
                    "legacy_square_scan_start",
                    route="client_original.generate_grid_coords_check",
                    gp_enabled=False,
                )
                square_scan = self._run_legacy_square_scan(
                    square_scan_path,
                    airgap.get("data_file"),
                )
                self._event(
                    phase,
                    "legacy_square_scan_complete",
                    result=square_scan,
                )
            else:
                self._event(
                    phase,
                    "legacy_square_scan_skipped",
                    reason="validation/run_legacy_square_scan is false",
                )
            return {
                "airgap": airgap,
                "legacy_square_scan": square_scan,
                "bag": str(bag_path.resolve()),
                "recording_start_ros_time": anchor.data.to_sec(),
                "target_pose": _pose_dict(target),
                "final_measured_pose": _pose_dict(self.latest_pose),
            }
        finally:
            self._stop_bag()

    def _run_panel_publish(
        self,
        phase_dir,
        correction_phase="correction",
        maximum_angle_cap_deg=None,
    ):
        phase_dir = Path(phase_dir)
        publish_policy = self._configure_bridge_publish_policy(
            maximum_angle_cap_deg=maximum_angle_cap_deg,
            phase=correction_phase,
        )
        correction_gain = self._configure_panel_correction_gain(
            phase=correction_phase
        )
        before_pose = copy.deepcopy(self.latest_pose)
        request_time = rospy.Time.now().to_sec()
        self.panel_publish_status = None
        self.latest_correction_target = None
        self.latest_correction_decision = None
        # Use the Panel's normal safe Publish path through stop, retract and
        # direct rotation, but deliberately defer its final force restart.  The
        # lifted corrected pose is reused as the post-correction air reference,
        # avoiding a redundant contact followed by a second 20 mm retract.
        self.panel_publish_retract_only_pub.publish(Bool(data=True))
        self._event(
            correction_phase,
            "publish_requested",
            mode="retract_only",
        )
        deadline = time.monotonic() + float(
            self.validation.get("publish_timeout_s", 90.0)
        )
        while time.monotonic() < deadline and not rospy.is_shutdown():
            if self.abort_event.is_set():
                raise RuntimeError("Experiment safety abort")
            status = self.panel_publish_status
            if status is not None and float(status.get("stamp", 0.0)) >= request_time:
                text = str(status.get("text", ""))
                if text.startswith("FAILED:"):
                    raise RuntimeError("Air Gap Panel publish failed: " + text)
                if text.startswith("complete;"):
                    decision = self.latest_correction_decision
                    if (
                        decision is None
                        or float(decision.get("stamp", 0.0)) < request_time
                    ):
                        rospy.sleep(0.05)
                        continue
                    self.force_active = False
                    payload = {
                        "request_ros_time": request_time,
                        "mode": "retract_only",
                        "publish_policy": publish_policy,
                        "correction_decision": copy.deepcopy(decision),
                        "gain_rad_per_m": correction_gain,
                        "panel_status": status,
                        "before_pose": _pose_dict(before_pose),
                        "correction_target": _pose_dict(
                            self.latest_correction_target
                        ),
                        "corrected_air_pose": _pose_dict(self.latest_pose),
                    }
                    self._write_json(phase_dir / "correction.json", payload)
                    self._event(
                        correction_phase,
                        "publish_complete",
                        result=payload,
                    )
                    return payload
            rospy.sleep(0.1)
        raise RuntimeError("Timed out waiting for Air Gap Panel Publish")

    @staticmethod
    def _airgap_area(measurement):
        try:
            return float(measurement["airgap"]["gap_area_fraction"])
        except (KeyError, TypeError, ValueError):
            return None

    @staticmethod
    def _airgap_is_good_contact(measurement):
        airgap = measurement.get("airgap", {}) or {}
        return bool(
            not airgap.get("air_gap_detected", False)
            or airgap.get("direction") == "good_contact"
        )

    def _correction_improved(self, before, after):
        before_area = self._airgap_area(before)
        after_area = self._airgap_area(after)
        if before_area is None or after_area is None:
            return False, {"reason": "missing_gap_area_fraction"}
        absolute = before_area - after_area
        relative = 0.0 if before_area <= 1e-9 else absolute / before_area
        minimum_absolute = float(self.validation.get(
            "minimum_repeat_improvement_area", 0.01
        ))
        minimum_relative = float(self.validation.get(
            "minimum_repeat_improvement_fraction", 0.05
        ))
        improved = bool(
            absolute >= minimum_absolute or relative >= minimum_relative
        )
        return improved, {
            "before_gap_area_fraction": before_area,
            "after_gap_area_fraction": after_area,
            "absolute_reduction": absolute,
            "relative_reduction": relative,
            "minimum_absolute_reduction": minimum_absolute,
            "minimum_relative_reduction": minimum_relative,
        }

    def _run_correction_rounds(self, trial_dir, trial, pre_measurement):
        """Run the fixed, bounded Air Gap correction policy for one trial."""

        trial_dir = Path(trial_dir)
        maximum_rounds = max(
            1,
            min(2, int(self.validation.get("maximum_correction_rounds", 2))),
        )
        maximum_cumulative_angle = max(
            0.0,
            float(self.validation.get(
                "maximum_cumulative_correction_deg", 10.0
            )),
        )
        minimum_step = float(
            (self.validation.get("smart_publish", {}) or {}).get(
                "minimum_angle_deg", 1.0
            )
        )
        cumulative_angle = 0.0
        current_measurement = pre_measurement
        current_phase = "pre_correction"
        correction_rounds = []
        final_post_phase = None

        if self._airgap_is_good_contact(current_measurement):
            self.current_manifest["correction_stop_reason"] = (
                "initial_good_contact"
            )
            self.current_manifest["correction_rounds"] = []
            self.current_manifest["final_post_phase"] = current_phase
            self._event(
                "correction",
                "correction_not_required",
                reason="initial_good_contact",
            )
            self._save_manifest()
            return current_phase, correction_rounds

        for round_index in range(1, maximum_rounds + 1):
            remaining_angle = max(
                0.0, maximum_cumulative_angle - cumulative_angle
            )
            if round_index > 1 and remaining_angle < minimum_step:
                correction_rounds[-1]["repeat_stop_reason"] = (
                    "cumulative_angle_budget_exhausted"
                )
                break

            correction_phase = (
                "correction" if round_index == 1
                else "correction_{:02d}".format(round_index)
            )
            post_phase = (
                "post_correction" if round_index == 1
                else "post_correction_{:02d}".format(round_index)
            )
            correction = self._run_panel_publish(
                trial_dir / correction_phase,
                correction_phase=correction_phase,
                maximum_angle_cap_deg=remaining_angle,
            )
            self.current_manifest["phases"][correction_phase] = correction
            decision = correction.get("correction_decision", {}) or {}
            applied_angle = (
                float(decision.get("total_angle_deg", 0.0))
                if decision.get("apply_rotation", False)
                else 0.0
            )
            cumulative_angle += applied_angle
            self._save_manifest()

            # Publish already stopped force control, lifted once and applied
            # the correction. Reuse that air pose; never retract twice.
            corrected_air_pose = copy.deepcopy(self.latest_pose)
            self._event(
                post_phase,
                "reusing_publish_lift_for_new_reference",
                target_pose=_pose_dict(corrected_air_pose),
                correction_round=round_index,
            )
            post_measurement = self._run_measurement_phase(
                post_phase,
                trial_dir / post_phase,
                trial,
                corrected_air_pose,
                run_square_scan=bool(
                    self.validation.get("run_legacy_square_scan", True)
                ),
            )
            self.current_manifest["phases"][post_phase] = post_measurement
            final_post_phase = post_phase
            improved, improvement = self._correction_improved(
                current_measurement, post_measurement
            )
            round_summary = {
                "round": round_index,
                "correction_phase": correction_phase,
                "post_phase": post_phase,
                "apply_rotation": bool(decision.get("apply_rotation", False)),
                "strategy_used": decision.get("strategy_used"),
                "applied_angle_deg": applied_angle,
                "cumulative_angle_deg": cumulative_angle,
                "improvement": improvement,
            }
            correction_rounds.append(round_summary)
            self.current_manifest["correction_rounds"] = correction_rounds
            self.current_manifest["final_post_phase"] = final_post_phase
            self._save_manifest()

            if self._airgap_is_good_contact(post_measurement):
                round_summary["repeat_stop_reason"] = "good_contact"
                break
            if not decision.get("apply_rotation", False):
                round_summary["repeat_stop_reason"] = "smart_policy_held_position"
                break
            if not improved:
                round_summary["repeat_stop_reason"] = (
                    "insufficient_airgap_improvement"
                )
                break
            if round_index >= maximum_rounds:
                round_summary["repeat_stop_reason"] = (
                    "maximum_correction_rounds_reached"
                )
                break
            current_measurement = post_measurement
            current_phase = post_phase

        if final_post_phase is None:
            raise RuntimeError("No post-correction validation was collected")
        self.current_manifest["correction_rounds"] = correction_rounds
        self.current_manifest["final_post_phase"] = final_post_phase
        self._save_manifest()
        return final_post_phase, correction_rounds

    @staticmethod
    def _angle_label(value):
        return ("p" if value >= 0 else "m") + ("{:04.1f}".format(abs(value))).replace(".", "p")

    def _trial_directory(self, trial):
        name = "trial_{:03d}_x{}_y{}_attempt_{:02d}".format(
            trial["index"],
            self._angle_label(trial["x_deg"]),
            self._angle_label(trial["y_deg"]),
            int(trial.get("attempt", 1)),
        )
        return self.session_dir / name

    def _run_validation_trial(self, trial):
        trial_dir = self._trial_directory(trial)
        trial_dir.mkdir(parents=True, exist_ok=True)
        target = self._target_pose_pair(trial["x_deg"], trial["y_deg"])
        lift_target = self._target_pose_pair(0.0, 0.0)
        self.current_manifest_path = trial_dir / "manifest.json"
        self.current_manifest = {
            "schema_version": 2,
            "session_id": self.session_id,
            "trial": trial,
            "status": "running",
            "theoretical_plane": self._plane_truth(trial),
            "commanded_target_pose": _pose_dict(target),
            "phases": {},
            "events": [],
        }
        self._save_manifest()
        try:
            self._event("setup", "reference_clearance_motion")
            self._publish_goal_and_wait(lift_target)
            self._event("setup", "random_angle_motion")
            self._publish_goal_and_wait(target)
            self._event("setup", "waiting_for_airgap_system")
            health = self._wait_for_airgap_system(
                "trial {} attempt {} after target pose".format(
                    trial["index"], trial.get("attempt", 1)
                )
            )
            self._event("setup", "airgap_system_ready", health=health)

            pre_measurement = (
                self._run_measurement_phase(
                    "pre_correction",
                    trial_dir / "pre_correction",
                    trial,
                    target,
                    run_square_scan=bool(
                        self.validation.get("run_legacy_square_scan", True)
                    ),
                )
            )
            self.current_manifest["phases"]["pre_correction"] = pre_measurement
            self._save_manifest()

            self._run_correction_rounds(
                trial_dir, trial, pre_measurement
            )
            self.current_manifest["status"] = "completed"
            self.current_manifest["completed_wall_time"] = time.time()
            self._save_manifest()
        except Exception as exc:
            self.current_manifest["status"] = "failed"
            self.current_manifest["error"] = "{}: {}".format(
                type(exc).__name__, exc
            )
            self._save_manifest()
            raise
        finally:
            self._stop_force()
            try:
                self._lift_from_current_pose()
            except Exception as exc:
                rospy.logwarn("Final validation retract failed: %s", exc)

    def run(self):
        if self.dry_run:
            for trial in self.angle_trials:
                target = self._target_pose_pair(trial["x_deg"], trial["y_deg"])
                rospy.loginfo(
                    "DRY RUN trial=%d x=%+.1f deg y=%+.1f deg q=(%.7f, %.7f, %.7f, %.7f)",
                    trial["index"], trial["x_deg"], trial["y_deg"],
                    target.pose.orientation.x, target.pose.orientation.y,
                    target.pose.orientation.z, target.pose.orientation.w,
                )
            return
        self._ensure_wrench_ready()
        retry_limit = int(self.thz.get("stage_retry_limit", -1))
        retry_interval = float(self.thz.get("stage_retry_interval_s", 10.0))
        for trial in self.angle_trials:
            retries = 0
            while not rospy.is_shutdown() and not self.abort_event.is_set():
                try:
                    attempt_trial = dict(trial)
                    attempt_trial["attempt"] = retries + 1
                    self._run_validation_trial(attempt_trial)
                    break
                except StageScanError as exc:
                    retries += 1
                    self._stop_force()
                    self._stop_bag()
                    if retry_limit >= 0 and retries > retry_limit:
                        raise
                    rospy.logwarn(
                        "Trial %d stage/Air Gap scan failed: %s; reconnect and retry in %.1f s",
                        trial["index"], exc, retry_interval,
                    )
                    rospy.sleep(retry_interval)
        if not rospy.is_shutdown() and not self.abort_event.is_set():
            self._generate_session_analysis()

    def _generate_session_analysis(self):
        script_directory = Path(__file__).resolve().parent
        commands = (
            [
                sys.executable,
                str(script_directory / "summarize_airgap_validation.py"),
                str(self.session_dir),
            ],
            [
                sys.executable,
                str(script_directory / "analyze_airgap_correction.py"),
                str(self.session_dir),
            ],
        )
        for command in commands:
            try:
                completed = subprocess.run(
                    command,
                    stdout=subprocess.PIPE,
                    stderr=subprocess.PIPE,
                    universal_newlines=True,
                    timeout=120.0,
                    check=False,
                )
                if completed.returncode != 0:
                    rospy.logwarn(
                        "Session analysis failed (%s): %s",
                        Path(command[1]).name,
                        completed.stderr.strip() or completed.stdout.strip(),
                    )
                elif completed.stdout.strip():
                    rospy.loginfo("Analysis written: %s", completed.stdout.strip())
            except (OSError, subprocess.SubprocessError) as exc:
                rospy.logwarn("Could not create session analysis: %s", exc)


def main():
    rospy.init_node("airgap_validation_sweep", anonymous=False)
    node = AirGapValidationSweep()
    rospy.on_shutdown(node.cleanup)
    try:
        node.run()
    except Exception as exc:
        rospy.logfatal("Air Gap validation sweep failed: %s", exc)
        node.cleanup()
        raise


if __name__ == "__main__":
    main()
