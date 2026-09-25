#!/usr/bin/env python3
import json
import math

import requests
import rospy
from geometry_msgs.msg import PointStamped, PoseStamped, TransformStamped
from std_msgs.msg import Bool, String


have_data = False
cached_x = 0.0
cached_y = 0.0
cached_stamp = None
cached_payload = {}
do_fetch = False
do_publish = False
do_apply_pose = False
status_pub = None
data_ready_pub = None
point_pub = None
pose_pub = None
correction_target_pub = None
correction_decision_pub = None
fetch_result_pub = None
latest_tool_pose = None
latest_tool_pose_received = None


SMART_PUBLISH_STRATEGY = "smart_bounded_v1"


def _finite_float(value, default=None):
    try:
        output = float(value)
    except (TypeError, ValueError):
        return default
    return output if math.isfinite(output) else default


def _clamp(value, lower, upper):
    return max(lower, min(upper, value))


def _unit_xy(values):
    if not isinstance(values, (list, tuple)) or len(values) != 2:
        return None
    x = _finite_float(values[0])
    y = _finite_float(values[1])
    if x is None or y is None:
        return None
    magnitude = math.hypot(x, y)
    if magnitude <= 1e-12:
        return None
    return (x / magnitude, y / magnitude)


def smart_publish_policy_from_ros(angle_limit_rad):
    """Load the bounded controller policy without changing legacy tuning."""

    configured_max_deg = max(
        0.0,
        float(rospy.get_param("~smart_max_angle_deg", 6.0)),
    )
    pose_limit_deg = max(0.0, math.degrees(angle_limit_rad))
    return {
        "strategy": str(rospy.get_param(
            "~publish_strategy", SMART_PUBLISH_STRATEGY
        )),
        "minimum_gap_area_fraction": max(
            0.0,
            float(rospy.get_param("~smart_min_gap_area_fraction", 0.05)),
        ),
        "minimum_probability_contrast": max(
            0.0,
            float(rospy.get_param("~smart_min_probability_contrast", 0.20)),
        ),
        "minimum_gradient_norm_per_mm": max(
            0.0,
            float(rospy.get_param("~smart_min_gradient_norm_per_mm", 0.05)),
        ),
        "minimum_plane_r_squared": float(rospy.get_param(
            "~smart_min_plane_r_squared", 0.35
        )),
        "minimum_uncertainty_reliability": _clamp(
            float(rospy.get_param(
                "~smart_min_uncertainty_reliability", 0.35
            )),
            0.0,
            1.0,
        ),
        "minimum_covered_cells": max(
            3,
            int(rospy.get_param("~smart_min_covered_cells", 300)),
        ),
        "minimum_angle_deg": max(
            0.0,
            float(rospy.get_param("~smart_min_angle_deg", 1.0)),
        ),
        "maximum_angle_deg": min(configured_max_deg, pose_limit_deg),
        "maximum_centroid_fallback_angle_deg": max(
            0.0,
            float(rospy.get_param(
                "~smart_max_centroid_fallback_angle_deg", 4.0
            )),
        ),
        "minimum_centroid_offset_mm": max(
            0.0,
            float(rospy.get_param("~smart_min_centroid_offset_mm", 1.0)),
        ),
        # This reproduces the hardware-tested legacy THz-to-tool mapping:
        # tool roll = -THz Y, tool pitch = -THz X.
        "roll_from_thz_xy": [
            float(rospy.get_param("~smart_roll_from_thz_x", 0.0)),
            float(rospy.get_param("~smart_roll_from_thz_y", -1.0)),
        ],
        "pitch_from_thz_xy": [
            float(rospy.get_param("~smart_pitch_from_thz_x", -1.0)),
            float(rospy.get_param("~smart_pitch_from_thz_y", 0.0)),
        ],
    }


def build_smart_correction_decision(payload, policy):
    """Convert estimator diagnostics into one conservative tool-frame step.

    This function is deliberately ROS-free so recorded payloads can be replayed
    through the exact deployed policy during offline analysis.
    """

    shadow = payload.get("shadow_correction") or {}
    mode = str(shadow.get("mode", "unknown"))
    estimator_strategy = str(shadow.get("strategy", "unknown"))
    direction = _unit_xy(shadow.get("direction_thz_xy"))
    area = _clamp(
        _finite_float(
            shadow.get("gap_area_fraction"),
            _finite_float(payload.get("gap_area_fraction"), 0.0),
        ),
        0.0,
        1.0,
    )
    contrast = _clamp(
        _finite_float(shadow.get("probability_contrast"), 0.0), 0.0, 1.0
    )
    plane_r_squared = _clamp(
        _finite_float(shadow.get("probability_plane_r_squared"), 0.0),
        0.0,
        1.0,
    )
    gradient_norm = max(
        0.0,
        _finite_float(shadow.get("probability_gradient_norm_per_mm"), 0.0),
    )
    uncertainty_reliability = _clamp(
        _finite_float(shadow.get("mean_uncertainty_reliability"), 0.0),
        0.0,
        1.0,
    )
    probability_confidence = _clamp(
        _finite_float(shadow.get("mean_probability_confidence"), 0.0),
        0.0,
        1.0,
    )
    covered_cells = int(_finite_float(shadow.get("covered_cell_count"), 0))
    soft_offset_mm = max(
        0.0,
        _finite_float(shadow.get("soft_centroid_offset_norm_mm"), 0.0),
    )
    maximum_angle_deg = max(0.0, float(policy["maximum_angle_deg"]))
    minimum_angle_deg = min(
        maximum_angle_deg,
        max(0.0, float(policy["minimum_angle_deg"])),
    )

    gates = {
        "area": area >= float(policy["minimum_gap_area_fraction"]),
        "covered_cells": covered_cells >= int(policy["minimum_covered_cells"]),
        "uncertainty_reliability": uncertainty_reliability
        >= float(policy["minimum_uncertainty_reliability"]),
        "direction": direction is not None,
        "not_saturated_global": not bool(
            shadow.get("saturated_global_gap", False)
        ),
    }
    reason = "bounded_publish_ready"
    accepted_strategy = None
    confidence = 0.0
    strategy_angle_limit_deg = maximum_angle_deg

    if mode == "good_contact" or estimator_strategy == "do_not_correct":
        reason = "good_contact_or_air_gap_below_action_threshold"
    elif maximum_angle_deg <= 0.0:
        reason = "smart_publish_angle_limit_is_zero"
    elif not all(gates.values()):
        failed = sorted(name for name, passed in gates.items() if not passed)
        reason = "publish_gate_failed:" + ",".join(failed)
    elif estimator_strategy == "probability_gradient":
        gradient_gates = {
            "probability_contrast": contrast
            >= float(policy["minimum_probability_contrast"]),
            "gradient_norm": gradient_norm
            >= float(policy["minimum_gradient_norm_per_mm"]),
            "plane_fit": plane_r_squared
            >= float(policy["minimum_plane_r_squared"]),
        }
        gates.update(gradient_gates)
        if all(gradient_gates.values()):
            accepted_strategy = "probability_gradient"
            confidence = (
                contrast * plane_r_squared * uncertainty_reliability
            ) ** (1.0 / 3.0)
        else:
            failed = sorted(
                name for name, passed in gradient_gates.items() if not passed
            )
            reason = "publish_gate_failed:" + ",".join(failed)
    elif estimator_strategy == "confidence_weighted_centroid":
        centroid_gate = soft_offset_mm >= float(
            policy["minimum_centroid_offset_mm"]
        )
        gates["centroid_offset"] = centroid_gate
        if centroid_gate:
            accepted_strategy = "confidence_weighted_centroid"
            confidence = math.sqrt(
                probability_confidence * uncertainty_reliability
            )
            strategy_angle_limit_deg = min(
                maximum_angle_deg,
                float(policy["maximum_centroid_fallback_angle_deg"]),
            )
        else:
            reason = "publish_gate_failed:centroid_offset"
    else:
        reason = "estimator_requires_active_probe_or_has_no_safe_strategy"

    angle_deg = 0.0
    if accepted_strategy is not None and strategy_angle_limit_deg > 0.0:
        severity = math.sqrt(area)
        lower = min(minimum_angle_deg, strategy_angle_limit_deg)
        angle_deg = lower + (
            strategy_angle_limit_deg - lower
        ) * severity * _clamp(confidence, 0.0, 1.0)
        angle_deg = _clamp(angle_deg, 0.0, strategy_angle_limit_deg)

    roll_deg = 0.0
    pitch_deg = 0.0
    if angle_deg > 0.0 and direction is not None:
        roll_map = policy["roll_from_thz_xy"]
        pitch_map = policy["pitch_from_thz_xy"]
        roll_component = roll_map[0] * direction[0] + roll_map[1] * direction[1]
        pitch_component = (
            pitch_map[0] * direction[0] + pitch_map[1] * direction[1]
        )
        component_norm = math.hypot(roll_component, pitch_component)
        if component_norm <= 1e-12:
            reason = "configured_thz_to_tool_mapping_is_zero"
            accepted_strategy = None
            angle_deg = 0.0
        else:
            roll_deg = angle_deg * roll_component / component_norm
            pitch_deg = angle_deg * pitch_component / component_norm

    apply_rotation = bool(accepted_strategy is not None and angle_deg > 0.0)
    return {
        "schema_version": 1,
        "requested_strategy": str(policy.get("strategy", SMART_PUBLISH_STRATEGY)),
        "strategy_used": accepted_strategy
        if apply_rotation
        else "smart_hold",
        "apply_rotation": apply_rotation,
        "reason": reason,
        "estimator_mode": mode,
        "estimator_strategy": estimator_strategy,
        "direction_thz_xy": None if direction is None else list(direction),
        "roll_deg": roll_deg,
        "pitch_deg": pitch_deg,
        "total_angle_deg": math.hypot(roll_deg, pitch_deg),
        "confidence_score": _clamp(confidence, 0.0, 1.0),
        "severity_score": math.sqrt(area),
        "gap_area_fraction": area,
        "probability_contrast": contrast,
        "probability_gradient_norm_per_mm": gradient_norm,
        "probability_plane_r_squared": plane_r_squared,
        "mean_uncertainty_reliability": uncertainty_reliability,
        "mean_probability_confidence": probability_confidence,
        "covered_cell_count": covered_cells,
        "soft_centroid_offset_norm_mm": soft_offset_mm,
        "saturated_global_gap": bool(
            shadow.get("saturated_global_gap", False)
        ),
        "gates": gates,
        "policy": dict(policy),
    }


def report(text, level="info"):
    getattr(rospy, "log" + level)(text)
    if status_pub is not None:
        status_pub.publish(String(data=text))


def fetch_cb(msg):
    global do_fetch
    if msg.data:
        do_fetch = True
        rospy.loginfo("FETCH trigger received")


def publish_cb(msg):
    global do_publish
    if msg.data:
        do_publish = True
        rospy.loginfo("PUBLISH trigger received")


def apply_pose_cb(msg):
    global do_apply_pose
    if msg.data:
        do_apply_pose = True
        rospy.loginfo("DIRECT POSE trigger received")


def tool_pose_cb(msg):
    global latest_tool_pose, latest_tool_pose_received
    latest_tool_pose = msg
    latest_tool_pose_received = rospy.Time.now()


def mapped_gap_point():
    """Return the cached point using the legacy bridge mapping."""

    legacy_reverse = bool(rospy.get_param("~reverse_direction", False))
    reverse_x = bool(rospy.get_param("~reverse_x", legacy_reverse))
    reverse_y = bool(rospy.get_param("~reverse_y", legacy_reverse))
    swap_xy = bool(rospy.get_param("~swap_xy", True))
    raw_x = cached_y if swap_xy else cached_x
    raw_y = cached_x if swap_xy else cached_y
    point_x = -raw_x if reverse_x else raw_x
    point_y = -raw_y if reverse_y else raw_y
    return point_x, point_y, swap_xy, reverse_x, reverse_y


def quaternion_multiply(q_left, q_right):
    """Multiply ROS-order (x, y, z, w) quaternions."""

    lx, ly, lz, lw = q_left
    rx, ry, rz, rw = q_right
    return (
        lw * rx + lx * rw + ly * rz - lz * ry,
        lw * ry - lx * rz + ly * rw + lz * rx,
        lw * rz + lx * ry - ly * rx + lz * rw,
        lw * rw - lx * rx - ly * ry - lz * rz,
    )


def quaternion_from_roll_pitch(roll, pitch):
    """Create a ROS-order quaternion for roll followed by pitch."""

    half_roll = 0.5 * roll
    half_pitch = 0.5 * pitch
    sr = math.sin(half_roll)
    cr = math.cos(half_roll)
    sp = math.sin(half_pitch)
    cp = math.cos(half_pitch)
    return (sr * cp, cr * sp, -sr * sp, cr * cp)


def normalized_quaternion(quaternion):
    norm = math.sqrt(sum(value * value for value in quaternion))
    if norm <= 1e-12:
        raise ValueError("tool pose contains a zero-length quaternion")
    return tuple(value / norm for value in quaternion)


def publish_gap_point(point_x, point_y):
    msg = PointStamped()
    msg.header.frame_id = rospy.get_param("~frame_id", "tool_link_ee")
    msg.header.stamp = rospy.Time.now()
    msg.point.x = point_x
    msg.point.y = point_y
    msg.point.z = 0.0
    point_pub.publish(msg)
    return msg


def apply_cached_point_as_pose():
    """Publish a retracted-pose orientation correction without force control."""

    global have_data

    if not have_data:
        raise RuntimeError("no valid THz data is cached")
    if latest_tool_pose is None or latest_tool_pose_received is None:
        raise RuntimeError("no /tool_link_ee_pose has been received")

    pose_max_age = max(
        0.05,
        float(rospy.get_param("~direct_pose_max_age", 1.0)),
    )
    pose_age = (rospy.Time.now() - latest_tool_pose_received).to_sec()
    if pose_age > pose_max_age:
        raise RuntimeError(
            "latest /tool_link_ee_pose is {:.2f}s old".format(pose_age)
        )

    point_x, point_y, _, _, _ = mapped_gap_point()
    gain = max(0.0, float(rospy.get_param("~direct_pose_gain", 60.0)))
    deadband = max(
        0.0,
        float(rospy.get_param("~direct_pose_deadband_m", 0.0002)),
    )
    angle_limit = max(
        0.0,
        float(rospy.get_param("~direct_pose_angle_limit_rad", 0.25)),
    )

    strategy = str(rospy.get_param(
        "~publish_strategy", SMART_PUBLISH_STRATEGY
    )).strip()
    if strategy == "legacy_centroid_gain":
        roll_target = 0.0
        pitch_target = 0.0
        if math.hypot(point_x, point_y) > deadband:
            roll_target = _clamp(-gain * point_y, -angle_limit, angle_limit)
            pitch_target = _clamp(gain * point_x, -angle_limit, angle_limit)
        decision = {
            "schema_version": 1,
            "requested_strategy": strategy,
            "strategy_used": strategy,
            "apply_rotation": bool(
                abs(roll_target) > 0.0 or abs(pitch_target) > 0.0
            ),
            "reason": "legacy_centroid_gain",
            "roll_deg": math.degrees(roll_target),
            "pitch_deg": math.degrees(pitch_target),
            "total_angle_deg": math.degrees(
                math.hypot(roll_target, pitch_target)
            ),
            "legacy_mapped_point_m": [point_x, point_y],
            "legacy_gain_rad_per_m": gain,
        }
    elif strategy == SMART_PUBLISH_STRATEGY:
        policy = smart_publish_policy_from_ros(angle_limit)
        decision = build_smart_correction_decision(cached_payload, policy)
        roll_target = math.radians(float(decision["roll_deg"]))
        pitch_target = math.radians(float(decision["pitch_deg"]))
    else:
        raise RuntimeError(
            "unsupported publish strategy {!r}; use {} or legacy_centroid_gain"
            .format(strategy, SMART_PUBLISH_STRATEGY)
        )

    rotation = latest_tool_pose.transform.rotation
    q_world_tool = normalized_quaternion(
        (rotation.x, rotation.y, rotation.z, rotation.w)
    )
    base_orientation_source = "latest_tool_pose"
    configured_base = rospy.get_param(
        "~direct_pose_base_orientation_xyzw", None
    )
    configured_base_stamp = _finite_float(rospy.get_param(
        "~direct_pose_base_orientation_stamp", None
    ))
    configured_base_max_age = max(
        0.1,
        float(rospy.get_param("~direct_pose_base_orientation_max_age", 10.0)),
    )
    if (
        isinstance(configured_base, (list, tuple))
        and len(configured_base) == 4
        and configured_base_stamp is not None
        and abs(rospy.Time.now().to_sec() - configured_base_stamp)
        <= configured_base_max_age
    ):
        q_world_tool = normalized_quaternion(tuple(
            float(value) for value in configured_base
        ))
        base_orientation_source = "safe_publish_lift_target"
    q_tool_delta = quaternion_from_roll_pitch(roll_target, pitch_target)
    # The old controller composes T_base_tool * T_tool_delta.  Multiplying on
    # the right reproduces that exact tool-frame roll/pitch convention.
    q_target = normalized_quaternion(
        quaternion_multiply(q_world_tool, q_tool_delta)
    )

    # Snapshot the measured lifted position once. The correction is a pure
    # orientation change: no XYZ component is recalculated or offset here.
    preserved_position = (
        latest_tool_pose.transform.translation.x,
        latest_tool_pose.transform.translation.y,
        latest_tool_pose.transform.translation.z,
    )
    target = PoseStamped()
    target.header.stamp = rospy.Time.now()
    pose_frame_id = latest_tool_pose.header.frame_id or "iiwa_link_0"
    target.header.frame_id = rospy.get_param(
        "~direct_pose_frame_id",
        pose_frame_id,
    )
    target.pose.position.x = preserved_position[0]
    target.pose.position.y = preserved_position[1]
    target.pose.position.z = preserved_position[2]
    target.pose.orientation.x = q_target[0]
    target.pose.orientation.y = q_target[1]
    target.pose.orientation.z = q_target[2]
    target.pose.orientation.w = q_target[3]

    publish_gap_point(point_x, point_y)
    pose_pub.publish(target)
    correction_target_pub.publish(target)
    decision.update({
        "stamp": rospy.Time.now().to_sec(),
        "cached_scan_stamp": None
        if cached_stamp is None
        else cached_stamp.to_sec(),
        "target_frame_id": target.header.frame_id,
        "target_position": [
            target.pose.position.x,
            target.pose.position.y,
            target.pose.position.z,
        ],
        "position_source": "latest_lifted_tool_pose_unchanged",
        "translation_preserved": True,
        "translation_delta_m": [0.0, 0.0, 0.0],
        "target_orientation_xyzw": [
            target.pose.orientation.x,
            target.pose.orientation.y,
            target.pose.orientation.z,
            target.pose.orientation.w,
        ],
        "base_orientation_source": base_orientation_source,
        "base_orientation_xyzw": list(q_world_tool),
    })
    correction_decision_pub.publish(String(data=json.dumps(
        decision, sort_keys=True
    )))
    # A correction result is one-shot.  Requiring another scan prevents an
    # accidental second click from stacking the same rotation twice.
    have_data = False
    data_ready_pub.publish(Bool(data=False))
    report(
        "Direct correction target published while force control is off: "
        "strategy={}, apply={}, roll={:.3f} deg, pitch={:.3f} deg, reason={}"
        .format(
            decision["strategy_used"],
            decision["apply_rotation"],
            math.degrees(roll_target),
            math.degrees(pitch_target),
            decision["reason"],
        )
    )


def main():
    global do_fetch, do_publish, do_apply_pose, have_data
    global cached_x, cached_y, status_pub, data_ready_pub, cached_payload
    global point_pub, pose_pub, correction_target_pub, correction_decision_pub
    global fetch_result_pub, cached_stamp

    rospy.init_node("thz_flask_bridge")

    point_pub = rospy.Publisher("/thz_gap_point", PointStamped, queue_size=1)
    pose_pub = rospy.Publisher(
        rospy.get_param(
            "~direct_pose_goal_topic",
            "/cartesian_trajectory_generator/new_goal",
        ),
        PoseStamped,
        queue_size=1,
    )
    correction_target_pub = rospy.Publisher(
        "/thz_bridge/correction_target",
        PoseStamped,
        queue_size=1,
        latch=True,
    )
    correction_decision_pub = rospy.Publisher(
        "/thz_bridge/correction_decision",
        String,
        queue_size=1,
        latch=True,
    )
    fetch_result_pub = rospy.Publisher(
        "/thz_bridge/fetch_result",
        String,
        queue_size=1,
        latch=True,
    )
    status_pub = rospy.Publisher(
        "/thz_bridge/status",
        String,
        queue_size=1,
        latch=True,
    )
    data_ready_pub = rospy.Publisher(
        "/thz_bridge/data_ready",
        Bool,
        queue_size=1,
        latch=True,
    )
    rospy.Subscriber("/thz_fetch", Bool, fetch_cb)
    rospy.Subscriber("/thz_publish", Bool, publish_cb)
    rospy.Subscriber("/thz_apply_pose", Bool, apply_pose_cb)
    rospy.Subscriber(
        rospy.get_param("~tool_pose_topic", "/tool_link_ee_pose"),
        TransformStamped,
        tool_pose_cb,
    )

    flask_url = rospy.get_param(
        "~flask_url",
        "http://127.0.0.1:5000/main1",
    )
    fetch_timeout = float(rospy.get_param("~fetch_timeout", 600.0))
    frame_id = rospy.get_param("~frame_id", "tool_link_ee")

    rate = rospy.Rate(10)
    data_ready_pub.publish(Bool(data=False))
    report("THz bridge ready; fetch data next")

    while not rospy.is_shutdown():
        if do_fetch:
            do_fetch = False
            have_data = False
            cached_payload = {}
            data_ready_pub.publish(Bool(data=False))
            fetch_result_pub.publish(String(data=json.dumps({
                "state": "started",
                "stamp": rospy.Time.now().to_sec(),
            }, sort_keys=True)))
            report("Fetching THz data from the air-gap client...")

            try:
                timeout = None if fetch_timeout <= 0.0 else fetch_timeout
                response = requests.get(flask_url, timeout=timeout)
                if response.status_code != 200:
                    try:
                        error_text = response.json().get("error", response.text)
                    except Exception:
                        error_text = response.text
                    raise RuntimeError(
                        "HTTP {} from /main1: {}".format(
                            response.status_code,
                            error_text,
                        )
                    )
                data = response.json()
                cached_payload = dict(data)
                cached_x = float(data["x"] or 0.0)
                cached_y = float(data["y"] or 0.0)
                cached_stamp = rospy.Time.now()
                have_data = True
                data_ready_pub.publish(Bool(data=True))
                result_payload = dict(data)
                result_payload.update({
                    "state": "completed",
                    "bridge_stamp": cached_stamp.to_sec(),
                    "cached_x_m": cached_x,
                    "cached_y_m": cached_y,
                })
                fetch_result_pub.publish(String(data=json.dumps(
                    result_payload,
                    sort_keys=True,
                )))
                report(
                    "THz data ready: x={:.6f}, y={:.6f}, direction={}".format(
                        cached_x,
                        cached_y,
                        data.get("direction", "unknown"),
                    )
                )
            except Exception as exc:
                data_ready_pub.publish(Bool(data=False))
                fetch_result_pub.publish(String(data=json.dumps({
                    "state": "failed",
                    "stamp": rospy.Time.now().to_sec(),
                    "error": str(exc),
                }, sort_keys=True)))
                report("THz fetch failed: {}".format(exc), level="warn")

        if do_publish:
            do_publish = False

            if not have_data:
                report("Cannot publish: no valid THz data is cached", level="warn")
            elif point_pub.get_num_connections() == 0:
                report(
                    "Cannot publish: no subscriber on /thz_gap_point",
                    level="warn",
                )
            else:
                point_x, point_y, swap_xy, reverse_x, reverse_y = (
                    mapped_gap_point()
                )
                publish_repeats = max(
                    1,
                    int(rospy.get_param("~publish_repeats", 3)),
                )
                publish_repeat_dt = max(
                    0.0,
                    float(rospy.get_param("~publish_repeat_dt", 0.05)),
                )

                msg = PointStamped()
                msg.header.frame_id = frame_id
                msg.point.x = point_x
                msg.point.y = point_y
                msg.point.z = 0.0
                msg.header.stamp = rospy.Time.now()

                cache_age = None
                if cached_stamp is not None:
                    cache_age = (msg.header.stamp - cached_stamp).to_sec()

                for repeat_idx in range(publish_repeats):
                    point_pub.publish(msg)
                    if (
                            repeat_idx + 1 < publish_repeats
                            and publish_repeat_dt > 0.0
                            and not rospy.is_shutdown()):
                        rospy.sleep(publish_repeat_dt)

                report(
                    "Published to robot: raw_x={:.6f}, raw_y={:.6f}, "
                    "mapped_x={:.6f}, mapped_y={:.6f}, swap_xy={}, "
                    "reverse_x={}, reverse_y={}, repeats={}, cache_age={}".format(
                        cached_x,
                        cached_y,
                        point_x,
                        point_y,
                        "on" if swap_xy else "off",
                        "on" if reverse_x else "off",
                        "on" if reverse_y else "off",
                        publish_repeats,
                        "unknown" if cache_age is None
                        else "{:.1f}s".format(cache_age),
                    )
                )

        if do_apply_pose:
            do_apply_pose = False
            try:
                apply_cached_point_as_pose()
            except Exception as exc:
                report(
                    "Direct correction pose failed: {}".format(exc),
                    level="warn",
                )

        rate.sleep()


if __name__ == "__main__":
    main()
