#!/usr/bin/env python3
"""Compare legacy and confidence-aware Air Gap correction features offline."""

import argparse
import csv
import importlib.util
import json
import math
from collections import Counter
from pathlib import Path

import numpy as np


DEFAULT_ESTIMATOR = Path("/home/picobothz/Videos/airgap_shadow_estimator.py")


def load_estimator(path):
    path = Path(path).expanduser().resolve()
    specification = importlib.util.spec_from_file_location(
        "airgap_shadow_estimator_analysis", str(path)
    )
    if specification is None or specification.loader is None:
        raise RuntimeError("Cannot load estimator from {}".format(path))
    module = importlib.util.module_from_spec(specification)
    specification.loader.exec_module(module)
    return module


def quaternion_multiply(left, right):
    lx, ly, lz, lw = left
    rx, ry, rz, rw = right
    return np.asarray(
        [
            lw * rx + lx * rw + ly * rz - lz * ry,
            lw * ry - lx * rz + ly * rw + lz * rx,
            lw * rz + lx * ry - ly * rx + lz * rw,
            lw * rw - lx * rx - ly * ry - lz * rz,
        ],
        dtype=np.float64,
    )


def relative_normal_tilt(reference, measured):
    reference = np.asarray(reference, dtype=np.float64)
    measured = np.asarray(measured, dtype=np.float64)
    reference /= np.linalg.norm(reference)
    measured /= np.linalg.norm(measured)
    inverse_reference = np.concatenate((-reference[:3], reference[3:]))
    relative = quaternion_multiply(inverse_reference, measured)
    relative /= np.linalg.norm(relative)
    conjugate = np.concatenate((-relative[:3], relative[3:]))
    normal = quaternion_multiply(
        quaternion_multiply(relative, [0.0, 0.0, 1.0, 0.0]),
        conjugate,
    )[:3]
    normal_z = max(-1.0, min(1.0, float(normal[2])))
    return {
        "tilt_x_deg": math.degrees(math.atan2(-normal[1], normal[2])),
        "tilt_y_deg": math.degrees(
            math.asin(max(-1.0, min(1.0, float(normal[0]))))
        ),
        "tilt_total_deg": math.degrees(math.acos(normal_z)),
        "normal_reference_xyz": normal.tolist(),
    }


def read_json(path, default=None):
    try:
        with Path(path).open() as stream:
            return json.load(stream)
    except (OSError, TypeError, ValueError):
        return {} if default is None else default


def find_manifest(source):
    for parent in [source.parent, *source.parents]:
        candidate = parent / "manifest.json"
        if candidate.is_file():
            return candidate, read_json(candidate)
    return None, {}


def find_session_plan(source):
    for parent in [source.parent, *source.parents]:
        candidate = parent / "angle_plan.json"
        if candidate.is_file():
            return read_json(candidate)
    return {}


def json_array(saved, key, default=None):
    if key not in saved.files:
        return default
    return json.loads(str(saved[key].item()))


def thz_vector_to_output(vector, client_config):
    if vector is None or not client_config:
        return None
    transform = np.asarray(
        client_config.get("stage_to_thz_xy", np.eye(2)), dtype=np.float64
    )
    stage = np.asarray(vector, dtype=np.float64) @ np.linalg.inv(transform).T
    if client_config.get("output_coordinate_transform") == "legacy_x_neg_y":
        stage = np.asarray([stage[0], -stage[1]], dtype=np.float64)
    return stage.tolist()


def phase_pose(manifest, phase):
    phases = manifest.get("phases", {})
    pose = phases.get(phase, {}).get("final_measured_pose")
    if pose is not None:
        return pose
    if phase == "pre_correction":
        return phases.get("correction", {}).get("before_pose")
    return None


def analyze_npz(path, estimator):
    path = Path(path).resolve()
    manifest_path, manifest = find_manifest(path)
    session_plan = find_session_plan(path)
    phase = path.parent.name
    result = read_json(path.parent / "airgap_result.json")
    with np.load(str(path), allow_pickle=False) as saved:
        force_prior = json_array(saved, "force_prior", {}) or {}
        contact = force_prior.get("contact") or {}
        force_direction = (
            contact.get("gap_direction_thz_xy")
            if force_prior.get("active")
            else None
        )
        covered = np.asarray(saved["predicted_covered_mask"], dtype=bool)
        mean_air = np.asarray(saved["predicted_mean_air_mask"], dtype=bool)
        gap_area = float(np.mean(mean_air[covered])) if np.any(covered) else 0.0
        legacy_centroid = None
        if result.get("thz_x_mm") is not None and result.get("thz_y_mm") is not None:
            legacy_centroid = [result["thz_x_mm"], result["thz_y_mm"]]
        shadow = estimator.estimate_airgap_shadow(
            saved["query_coords"],
            saved["predicted_gap_probability"],
            covered,
            amplitude_uncertainty=(
                saved["predicted_amplitude_upper"]
                - saved["predicted_amplitude_mean"]
            ),
            phase_uncertainty=(
                saved["predicted_phase_upper"]
                - saved["predicted_phase_mean"]
            ),
            gap_area_fraction=gap_area,
            legacy_centroid=legacy_centroid,
            legacy_direction=result.get("direction"),
            force_direction=force_direction,
            global_area_threshold=0.35,
        )
        client_config = json_array(saved, "client_config", {}) or {}

    trial = manifest.get("trial", {})
    reference_pose = session_plan.get("reference_pose") or {}
    reference = reference_pose.get("orientation", {})
    reference_quaternion = (
        [reference.get(key) for key in ("x", "y", "z", "w")]
        if isinstance(reference, dict)
        else None
    )
    pose = phase_pose(manifest, phase)
    tilt = {}
    if (
        reference_quaternion is not None
        and all(value is not None for value in reference_quaternion)
        and pose
        and pose.get("orientation")
    ):
        tilt = relative_normal_tilt(
            reference_quaternion, pose["orientation"]
        )

    shadow_direction_output = thz_vector_to_output(
        shadow.get("direction_thz_xy"), client_config
    )
    soft_centroid_output = thz_vector_to_output(
        shadow.get("soft_centroid_thz_mm"), client_config
    )
    square_scan = path.parent / "legacy_square_scan.npz"
    square_summary = read_json(
        path.parent / "legacy_square_scan_summary.json"
    )
    correction_phase = (
        phase.replace("post_", "")
        if phase.startswith("post_correction_")
        else "correction"
    )
    correction = (
        read_json(
            manifest_path.parent / correction_phase / "correction.json"
        )
        if manifest_path is not None
        else {}
    )
    publish_decision = correction.get("correction_decision", {}) or {}
    row = {
        "session_id": manifest.get("session_id") or session_plan.get("session_id"),
        "trial_index": trial.get("index"),
        "attempt": trial.get("attempt", 1),
        "site_label": trial.get("site_label"),
        "phase": phase,
        "final_post_phase": manifest.get(
            "final_post_phase", "post_correction"
        ),
        "commanded_x_deg": trial.get("x_deg"),
        "commanded_y_deg": trial.get("y_deg"),
        "legacy_direction": result.get("direction"),
        "legacy_centroid_x_mm": result.get("x_mm"),
        "legacy_centroid_y_mm": result.get("y_mm"),
        "gap_area_fraction": gap_area,
        "shadow_mode": shadow.get("mode"),
        "shadow_strategy": shadow.get("strategy"),
        "shadow_reason": shadow.get("reason"),
        "shadow_direction_thz_x": None
        if shadow.get("direction_thz_xy") is None
        else shadow["direction_thz_xy"][0],
        "shadow_direction_thz_y": None
        if shadow.get("direction_thz_xy") is None
        else shadow["direction_thz_xy"][1],
        "shadow_direction_output_x": None
        if shadow_direction_output is None
        else shadow_direction_output[0],
        "shadow_direction_output_y": None
        if shadow_direction_output is None
        else shadow_direction_output[1],
        "soft_centroid_output_x_mm": None
        if soft_centroid_output is None
        else soft_centroid_output[0],
        "soft_centroid_output_y_mm": None
        if soft_centroid_output is None
        else soft_centroid_output[1],
        "probability_contrast": shadow.get("probability_contrast"),
        "probability_gradient_norm_per_mm": shadow.get(
            "probability_gradient_norm_per_mm"
        ),
        "probability_plane_r_squared": shadow.get(
            "probability_plane_r_squared"
        ),
        "gradient_reliable": shadow.get("gradient_reliable"),
        "saturated_global_gap": shadow.get("saturated_global_gap"),
        "force_prior_active": force_prior.get("active"),
        "force_xy_snr": contact.get("xy_jump_snr"),
        "legacy_square_available": square_scan.is_file(),
        "legacy_square_air_detected": square_summary.get(
            "legacy_air_gap_detected"
        ),
        "legacy_square_air_fraction": square_summary.get(
            "legacy_air_fraction"
        ),
        "legacy_square_centroid_mm": json.dumps(
            square_summary.get("legacy_air_gap_centroid_mm")
        ),
        "airgap_npz": str(path),
        "legacy_square_npz": str(square_scan)
        if square_scan.is_file() else None,
        "manifest": None if manifest_path is None else str(manifest_path),
        "publish_strategy_used": publish_decision.get("strategy_used"),
        "publish_apply_rotation": publish_decision.get("apply_rotation"),
        "publish_reason": publish_decision.get("reason"),
        "publish_roll_deg": publish_decision.get("roll_deg"),
        "publish_pitch_deg": publish_decision.get("pitch_deg"),
        "publish_total_angle_deg": publish_decision.get("total_angle_deg"),
        "publish_confidence_score": publish_decision.get("confidence_score"),
    }
    row.update(tilt)
    if tilt:
        row["target_delta_roll_deg"] = -tilt["tilt_x_deg"]
        row["target_delta_pitch_deg"] = -tilt["tilt_y_deg"]
    return row, shadow


def discover_npz(inputs):
    discovered = []
    for value in inputs:
        path = Path(value).expanduser()
        if path.is_file():
            discovered.append(path.resolve())
        elif path.is_dir():
            discovered.extend(path.rglob("airgap_detection.npz"))
        else:
            raise RuntimeError("Input does not exist: {}".format(path))
    return sorted(set(path.resolve() for path in discovered))


def write_csv(path, rows):
    fields = []
    for row in rows:
        for key in row:
            if key not in fields and key != "normal_reference_xyz":
                fields.append(key)
    with Path(path).open("w", newline="") as stream:
        writer = csv.DictWriter(stream, fieldnames=fields)
        writer.writeheader()
        for row in rows:
            writer.writerow({key: row.get(key) for key in fields})


def paired_improvements(rows):
    trials = {}
    for row in rows:
        key = (row.get("session_id"), row.get("trial_index"), row.get("attempt"))
        trials.setdefault(key, {})[row.get("phase")] = row
    output = []
    for key, phases in sorted(trials.items(), key=lambda item: str(item[0])):
        before = phases.get("pre_correction")
        final_phase = (
            before.get("final_post_phase", "post_correction")
            if before is not None
            else "post_correction"
        )
        after = phases.get(final_phase)
        if before is None or after is None:
            continue
        output.append(
            {
                "session_id": key[0],
                "trial_index": key[1],
                "attempt": key[2],
                "pre_tilt_total_deg": before.get("tilt_total_deg"),
                "post_tilt_total_deg": after.get("tilt_total_deg"),
                "tilt_reduction_deg": None
                if before.get("tilt_total_deg") is None
                or after.get("tilt_total_deg") is None
                else before["tilt_total_deg"] - after["tilt_total_deg"],
                "pre_gap_area_fraction": before.get("gap_area_fraction"),
                "post_gap_area_fraction": after.get("gap_area_fraction"),
                "gap_area_reduction": before.get("gap_area_fraction", 0.0)
                - after.get("gap_area_fraction", 0.0),
                "pre_shadow_strategy": before.get("shadow_strategy"),
                "post_shadow_strategy": after.get("shadow_strategy"),
                "publish_strategy_used": before.get("publish_strategy_used"),
                "publish_apply_rotation": before.get("publish_apply_rotation"),
                "publish_reason": before.get("publish_reason"),
                "publish_roll_deg": before.get("publish_roll_deg"),
                "publish_pitch_deg": before.get("publish_pitch_deg"),
                "publish_total_angle_deg": before.get(
                    "publish_total_angle_deg"
                ),
                "publish_confidence_score": before.get(
                    "publish_confidence_score"
                ),
            }
        )
    return output


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("inputs", nargs="+", help="Session directory or NPZ")
    parser.add_argument(
        "--estimator", default=str(DEFAULT_ESTIMATOR),
        help="Path to airgap_shadow_estimator.py",
    )
    parser.add_argument(
        "--output-directory",
        help="Defaults to <first input>/correction_analysis for a directory",
    )
    args = parser.parse_args()

    estimator = load_estimator(args.estimator)
    sources = discover_npz(args.inputs)
    if not sources:
        raise RuntimeError("No airgap_detection.npz files found")
    rows = []
    shadows = {}
    for source in sources:
        row, shadow = analyze_npz(source, estimator)
        rows.append(row)
        shadows[str(source)] = shadow

    first = Path(args.inputs[0]).expanduser()
    default_root = first if first.is_dir() else first.parent
    output = (
        Path(args.output_directory).expanduser()
        if args.output_directory
        else default_root / "correction_analysis"
    )
    output.mkdir(parents=True, exist_ok=True)
    write_csv(output / "shadow_features.csv", rows)
    paired = paired_improvements(rows)
    if paired:
        write_csv(output / "paired_improvements.csv", paired)
    summary = {
        "schema_version": 1,
        "shadow_estimator_version": getattr(
            estimator, "SHADOW_ESTIMATOR_VERSION", None
        ),
        "input_count": len(rows),
        "strategy_counts": dict(Counter(row["shadow_strategy"] for row in rows)),
        "mode_counts": dict(Counter(row["shadow_mode"] for row in rows)),
        "rows": rows,
        "paired_improvements": paired,
        "shadow_details_by_npz": shadows,
        "important": (
            "Estimator features remain replayable diagnostics. For sessions "
            "using smart_bounded_v1, correction.json records the exact bounded "
            "roll/pitch command that was sent to the robot."
        ),
    }
    with (output / "analysis.json").open("w") as stream:
        json.dump(summary, stream, indent=2, sort_keys=True)
        stream.write("\n")
    print(str(output.resolve()))


if __name__ == "__main__":
    main()
