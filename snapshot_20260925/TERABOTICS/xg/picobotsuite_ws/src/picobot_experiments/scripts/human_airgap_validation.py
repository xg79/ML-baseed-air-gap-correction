#!/usr/bin/env python3
"""Operator-confirmed Air Gap validation from the vision desired pose."""

import copy
import importlib.util
import json
import math
import os
import re
import sys
import time
from collections import deque
from pathlib import Path

import rospy
from geometry_msgs.msg import PoseArray, PoseStamped, TransformStamped
from std_msgs.msg import String


_VALIDATION_SCRIPT = os.path.join(
    os.path.dirname(os.path.abspath(__file__)),
    "airgap_validation_sweep.py",
)
_SPEC = importlib.util.spec_from_file_location(
    "picobot_airgap_validation_source", _VALIDATION_SCRIPT
)
_MODULE = importlib.util.module_from_spec(_SPEC)
sys.modules[_SPEC.name] = _MODULE
_SPEC.loader.exec_module(_MODULE)
AirGapValidationSweep = _MODULE.AirGapValidationSweep
StageScanError = _MODULE.StageScanError
_pose_dict = _MODULE._pose_dict


class VisualPoseSafetyError(RuntimeError):
    """A vision pose was rejected before it could be operator-confirmed."""


def _quaternion_angle(left, right):
    dot = abs(sum(a * b for a, b in zip(left, right)))
    dot = max(-1.0, min(1.0, dot))
    return 2.0 * math.acos(dot)


def _pose_values(message):
    pose = message.pose
    return (
        (pose.position.x, pose.position.y, pose.position.z),
        (
            pose.orientation.x,
            pose.orientation.y,
            pose.orientation.z,
            pose.orientation.w,
        ),
    )


class HumanAirGapValidation(AirGapValidationSweep):
    def __init__(self):
        # The human workflow is driven exclusively by the vision pose.  No
        # reference pose is loaded or used by target generation/control.
        super().__init__(use_reference_pose=False, generate_angle_trials=False)
        self.human = rospy.get_param("~human")
        self.pose_history = deque(maxlen=500)
        self.pose_candidate_sequence = 0
        self.confirmation = None
        self.active_candidate_id = None
        self.last_candidate_published = None

        desired_topic = self.human.get(
            "desired_pose_topic", "/tf_array_out_dZ"
        )
        rospy.Subscriber(desired_topic, PoseArray, self._desired_pose_cb)
        rospy.Subscriber(
            "/human_airgap_validation/confirmation",
            String,
            self._confirmation_cb,
        )
        self.candidate_pub = rospy.Publisher(
            "/human_airgap_validation/pose_candidate",
            PoseStamped,
            queue_size=1,
            latch=True,
        )
        self.human_status_pub = rospy.Publisher(
            "/human_airgap_validation/status",
            String,
            queue_size=1,
            latch=True,
        )

        self.session_metadata_path = self.session_dir / "human_session.json"
        self._write_json(self.session_metadata_path, {
            "schema_version": 1,
            "session_id": self.session_id,
            "created_wall_time": time.time(),
            "pose_source": desired_topic,
            "reference_pose_used": False,
            "human_config": self.human,
            "validation_config": self.validation,
            "force_config": self.force,
            "recording_config": self.recording,
        })

    def _human_status(self, state, text, **details):
        payload = {
            "state": state,
            "text": text,
            "stamp": rospy.Time.now().to_sec(),
            "candidate_id": self.active_candidate_id,
        }
        payload.update(details)
        self.human_status_pub.publish(String(data=json.dumps(
            payload, sort_keys=True
        )))
        rospy.loginfo("Human validation [%s]: %s", state, text)

    def _desired_pose_cb(self, message):
        if not message.poses:
            return
        candidate = PoseStamped()
        candidate.header = copy.deepcopy(message.header)
        candidate.pose = copy.deepcopy(message.poses[0])
        received = time.monotonic()
        self.pose_history.append((received, candidate))

    def _confirmation_cb(self, message):
        try:
            payload = json.loads(message.data)
        except (TypeError, ValueError):
            return
        decision = str(payload.get("decision", "")).lower()
        if decision == "abort":
            self.confirmation = {
                "decision": decision,
                "site_label": str(payload.get("site_label", "")).strip(),
                "stamp": rospy.Time.now().to_sec(),
            }
            self.abort_event.set()
            return
        if int(payload.get("candidate_id", -1)) != self.active_candidate_id:
            return
        if decision in {"confirm", "reject", "abort"}:
            self.confirmation = {
                "decision": decision,
                "site_label": str(payload.get("site_label", "")).strip(),
                "stamp": rospy.Time.now().to_sec(),
            }

    def _stable_visual_pose(self):
        now = time.monotonic()
        maximum_age = float(self.human.get("maximum_pose_age_s", 1.0))
        stable_duration = float(self.human.get("pose_stable_duration_s", 1.0))
        history = list(self.pose_history)
        if not history:
            return None
        latest_received, latest = history[-1]
        if now - latest_received > maximum_age:
            return None
        window_start = now - stable_duration
        samples = [
            (received, pose)
            for received, pose in history
            if received >= window_start
        ]
        if len(samples) < 2 or samples[0][0] > window_start + 0.15:
            return None
        latest_position, latest_orientation = _pose_values(latest)
        if any(pose.header.frame_id != latest.header.frame_id for _, pose in samples):
            return None
        maximum_position_change = max(
            math.sqrt(sum(
                (value - latest_position[index]) ** 2
                for index, value in enumerate(_pose_values(pose)[0])
            ))
            for _, pose in samples
        )
        maximum_angle_change = max(
            _quaternion_angle(_pose_values(pose)[1], latest_orientation)
            for _, pose in samples
        )
        if maximum_position_change > float(
            self.human.get("pose_stable_position_tolerance_m", 0.003)
        ):
            return None
        if math.degrees(maximum_angle_change) > float(
            self.human.get("pose_stable_angle_tolerance_deg", 2.0)
        ):
            return None
        return copy.deepcopy(latest)

    def _validate_visual_pose(self, candidate):
        position, orientation = _pose_values(candidate)
        if candidate.header.frame_id != self.human.get(
            "required_pose_frame", "iiwa_link_0"
        ):
            raise VisualPoseSafetyError(
                "Vision pose frame {!r} is not the required {!r}".format(
                    candidate.header.frame_id,
                    self.human.get("required_pose_frame", "iiwa_link_0"),
                )
            )
        values = [*position, *orientation]
        if not all(math.isfinite(value) for value in values):
            raise VisualPoseSafetyError(
                "Vision pose contains a non-finite value"
            )
        norm = math.sqrt(sum(value * value for value in orientation))
        if abs(norm - 1.0) > float(
            self.human.get("quaternion_norm_tolerance", 0.02)
        ):
            raise VisualPoseSafetyError(
                "Vision pose quaternion norm {:.4f} is invalid".format(norm)
            )
        workspace = self.human["workspace"]
        for axis, value in zip(("x", "y", "z"), position):
            lower = float(workspace[axis + "_min_m"])
            upper = float(workspace[axis + "_max_m"])
            if not lower <= value <= upper:
                raise VisualPoseSafetyError(
                    "Vision pose {}={:.4f} m is outside [{:.4f}, {:.4f}]"
                    .format(axis, value, lower, upper)
                )
        current = rospy.wait_for_message(
            "/tool_link_ee_pose", TransformStamped, timeout=2.0
        )
        translation = current.transform.translation
        distance = math.sqrt(
            (position[0] - translation.x) ** 2
            + (position[1] - translation.y) ** 2
            + (position[2] - translation.z) ** 2
        )
        # The operator-confirmed visual target is intentionally not limited by
        # distance from the robot's current pose.  The absolute study workspace
        # bounds below/above remain authoritative.
        current_rotation = current.transform.rotation
        current_q = (
            current_rotation.x,
            current_rotation.y,
            current_rotation.z,
            current_rotation.w,
        )
        angle = math.degrees(_quaternion_angle(current_q, orientation))
        maximum_angle = float(
            self.human.get("maximum_target_angle_from_current_deg", 45.0)
        )
        if angle > maximum_angle:
            raise VisualPoseSafetyError(
                "Vision target changes orientation by {:.1f} deg; limit is "
                "{:.1f} deg".format(angle, maximum_angle)
            )
        return {
            "distance_from_current_m": distance,
            "angle_from_current_deg": angle,
            "current_pose": _pose_dict(current),
        }

    def _wait_for_candidate(self):
        self._human_status(
            "waiting_for_visual_pose",
            "Enable Detection in picobot_GUI; keep Send Pose OFF",
        )
        while not rospy.is_shutdown() and not self.abort_event.is_set():
            candidate = self._stable_visual_pose()
            if candidate is not None:
                return candidate
            rospy.sleep(0.05)
        raise rospy.ROSInterruptException("Stopped while waiting for vision pose")

    def _confirm_candidate(self, candidate):
        validation = self._validate_visual_pose(candidate)
        self.pose_candidate_sequence += 1
        self.active_candidate_id = self.pose_candidate_sequence
        candidate.header.seq = self.active_candidate_id
        self.confirmation = None
        self.last_candidate_published = copy.deepcopy(candidate)
        self.candidate_pub.publish(candidate)
        self._human_status(
            "awaiting_confirmation",
            "Review the pose and press Confirm & Run; no robot goal has been sent",
            pose=_pose_dict(candidate),
            safety_validation=validation,
        )
        deadline = time.monotonic() + float(
            self.human.get("confirmation_timeout_s", 120.0)
        )
        while time.monotonic() < deadline and not rospy.is_shutdown():
            result = self.confirmation
            if result is not None:
                if result["decision"] == "confirm":
                    if (
                        self.human.get("require_site_label", True)
                        and not result.get("site_label")
                    ):
                        raise RuntimeError(
                            "A body-site label is required before confirmation"
                        )
                    return validation, result
                if result["decision"] == "reject":
                    self._human_status(
                        "pose_rejected",
                        "Candidate rejected; waiting for another stable pose",
                    )
                    return None, result
                raise RuntimeError("Operator aborted the current human trial")
            rospy.sleep(0.05)
        raise RuntimeError("Operator confirmation timed out; pose was not sent")

    def _trial_directory(self, trial):
        label = re.sub(
            r"[^A-Za-z0-9_-]+",
            "_",
            str(trial.get("site_label", "visual_pose")).strip(),
        ).strip("_") or "visual_pose"
        return self.session_dir / "trial_{:03d}_{}".format(
            int(trial["index"]), label[:48]
        )

    def _run_human_trial(self, trial, candidate, safety_validation, confirmation):
        trial_dir = self._trial_directory(trial)
        trial_dir.mkdir(parents=True, exist_ok=True)
        command_target = copy.deepcopy(candidate)
        # Match picobot_control/send_target_pose.cpp exactly: the converted
        # PoseArray values are sent with a "world" PoseStamped header.
        command_target.header.frame_id = self.human.get(
            "command_pose_frame", "world"
        )
        self.current_manifest_path = trial_dir / "manifest.json"
        self.current_manifest = {
            "schema_version": 2,
            "experiment_type": "operator_confirmed_human_airgap_validation",
            "session_id": self.session_id,
            "trial": trial,
            "status": "running",
            "reference_pose_used": False,
            "vision_pose_topic": self.human.get(
                "desired_pose_topic", "/tf_array_out_dZ"
            ),
            "vision_pose": _pose_dict(candidate),
            "operator_confirmation": confirmation,
            "pre_motion_safety_validation": safety_validation,
            "commanded_target_pose": _pose_dict(command_target),
            "phases": {},
            "events": [],
        }
        self._save_manifest()
        try:
            # Always force the GUI-owned controller OFF before the confirmed
            # Cartesian goal.  This uses exactly the picobot_GUI lifecycle.
            self._force_service(False)
            self.force_active = False
            self._event("setup", "operator_confirmed_visual_pose")
            self._human_status(
                "moving_to_confirmed_pose",
                "Confirmed; sending the locked vision pose",
            )
            self._publish_goal_and_wait(command_target)
            self._event(
                "setup",
                "confirmed_visual_pose_motion_wait_complete",
                measured_pose=_pose_dict(self.latest_pose),
            )
            health = self._wait_for_airgap_system(
                "human trial {} after confirmed vision pose".format(
                    trial["index"]
                )
            )
            self._event("setup", "airgap_system_ready", health=health)

            pre_measurement = self._run_measurement_phase(
                "pre_correction",
                trial_dir / "pre_correction",
                trial,
                command_target,
                run_square_scan=bool(
                    self.validation.get("run_legacy_square_scan", True)
                ),
            )
            self.current_manifest["phases"]["pre_correction"] = pre_measurement
            self._save_manifest()
            self._run_correction_rounds(
                trial_dir, trial, pre_measurement
            )
            self.current_manifest["status"] = "completed"
            self.current_manifest["completed_wall_time"] = time.time()
            self._save_manifest()
            self._human_status(
                "trial_completed",
                "Pre/correction/post acquisition completed",
                trial_index=trial["index"],
                manifest=str(self.current_manifest_path.resolve()),
            )
        except Exception as exc:
            self.current_manifest["status"] = "failed"
            self.current_manifest["error"] = "{}: {}".format(
                type(exc).__name__, exc
            )
            self._save_manifest()
            self._human_status("trial_failed", str(exc))
            raise
        finally:
            self._stop_force()
            try:
                self._lift_from_current_pose()
            except Exception as exc:
                rospy.logerr("Human-trial final retract failed: %s", exc)

    def run(self):
        if self.dry_run:
            raise RuntimeError(
                "Human validation does not support dry_run; no pose is sent "
                "until the operator confirms in the panel"
            )
        self._ensure_wrench_ready()
        maximum_trials = int(self.human.get("maximum_trials", 1))
        completed = 0
        while (
            not rospy.is_shutdown()
            and not self.abort_event.is_set()
            and (maximum_trials <= 0 or completed < maximum_trials)
        ):
            candidate = self._wait_for_candidate()
            try:
                safety, confirmation = self._confirm_candidate(candidate)
            except VisualPoseSafetyError as exc:
                self._human_status(
                    "invalid_visual_pose",
                    "Pose blocked before confirmation: {}".format(exc),
                )
                self.pose_history.clear()
                rospy.sleep(0.5)
                continue
            if safety is None:
                self.pose_history.clear()
                continue
            trial = {
                "index": completed + 1,
                "candidate_id": self.active_candidate_id,
                "source": "vision_detection",
                "site_label": confirmation.get("site_label"),
            }
            try:
                self._run_human_trial(
                    trial, candidate, safety, confirmation
                )
            except StageScanError:
                # A stage reconnect/retry on a person must never replay motion
                # without a fresh operator confirmation.
                self.pose_history.clear()
                raise
            completed += 1
            self.pose_history.clear()
        if completed:
            self._generate_session_analysis()
            self._human_status(
                "session_completed",
                "Configured human-validation trials completed",
                completed_trials=completed,
                session_directory=str(self.session_dir.resolve()),
            )


def main():
    rospy.init_node("human_airgap_validation", anonymous=False)
    node = None
    try:
        node = HumanAirGapValidation()
        rospy.on_shutdown(node.cleanup)
        node.run()
    except rospy.ROSInterruptException:
        pass
    finally:
        if node is not None:
            node.cleanup()


if __name__ == "__main__":
    main()
