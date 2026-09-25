#!/usr/bin/env python3
"""Create a paper-friendly CSV from Air Gap validation manifests."""

import argparse
import csv
import json
import math
from pathlib import Path


def nested(mapping, *keys, default=None):
    value = mapping
    for key in keys:
        if not isinstance(value, dict) or key not in value:
            return default
        value = value[key]
    return value


def norm_xy(x_value, y_value):
    if x_value is None or y_value is None:
        return None
    return math.hypot(float(x_value), float(y_value))


def phase_columns(manifest, phase_name, prefix):
    phase = nested(manifest, "phases", phase_name, default={}) or {}
    airgap = phase.get("airgap", {}) or {}
    metrics = airgap.get("validation_metrics", {}) or {}
    shadow = airgap.get("shadow_correction", {}) or {}
    first = metrics.get("first_candidate_stop") or {}
    actual_stop = metrics.get("actual_early_stop") or {}
    square = phase.get("legacy_square_scan", {}) or {}
    x_mm = airgap.get("x_mm")
    y_mm = airgap.get("y_mm")
    return {
        prefix + "_air_gap_detected": airgap.get("air_gap_detected"),
        prefix + "_direction": airgap.get("direction"),
        prefix + "_decision_reason": airgap.get("decision_reason"),
        prefix + "_centroid_x_mm": x_mm,
        prefix + "_centroid_y_mm": y_mm,
        prefix + "_centroid_norm_mm": norm_xy(x_mm, y_mm),
        prefix + "_gap_area_fraction": airgap.get("gap_area_fraction"),
        prefix + "_covered_uncertainty_fraction": airgap.get(
            "covered_uncertainty_fraction"
        ),
        prefix + "_global_uncertainty_fraction": airgap.get(
            "global_uncertainty_fraction"
        ),
        prefix + "_covered_query_fraction": airgap.get(
            "covered_query_fraction"
        ),
        prefix + "_force_prior_active": airgap.get("force_prior_active"),
        prefix + "_force_xy_snr": airgap.get("force_xy_snr"),
        prefix + "_shadow_mode": shadow.get("mode"),
        prefix + "_shadow_strategy": shadow.get("strategy"),
        prefix + "_shadow_reason": shadow.get("reason"),
        prefix + "_shadow_saturated_global": shadow.get(
            "saturated_global_gap"
        ),
        prefix + "_shadow_probability_contrast": shadow.get(
            "probability_contrast"
        ),
        prefix + "_shadow_gradient_norm_per_mm": shadow.get(
            "probability_gradient_norm_per_mm"
        ),
        prefix + "_shadow_plane_r_squared": shadow.get(
            "probability_plane_r_squared"
        ),
        prefix + "_shadow_direction_thz_xy": json.dumps(
            shadow.get("direction_thz_xy")
        ),
        prefix + "_shadow_soft_centroid_thz_mm": json.dumps(
            shadow.get("soft_centroid_thz_mm")
        ),
        prefix + "_candidate_stop_ever": metrics.get("candidate_stop_ever"),
        prefix + "_candidate_distance_mm": first.get("distance_mm"),
        prefix + "_candidate_observation_count": first.get(
            "observation_count"
        ),
        prefix + "_candidate_centroid_x_mm": first.get("centroid_x_mm"),
        prefix + "_candidate_centroid_y_mm": first.get("centroid_y_mm"),
        prefix + "_hypothetical_saved_distance_mm": metrics.get(
            "hypothetical_saved_distance_mm"
        ),
        prefix + "_hypothetical_saved_fraction": metrics.get(
            "hypothetical_saved_fraction"
        ),
        prefix + "_early_stop_executed": metrics.get("early_stop_executed"),
        prefix + "_early_stop_wall_time": metrics.get(
            "early_stop_wall_time"
        ),
        prefix + "_early_stop_scan_elapsed_s": metrics.get(
            "early_stop_scan_elapsed_s"
        ),
        prefix + "_early_stop_boundary_distance_mm": metrics.get(
            "early_stop_segment_boundary_distance_mm"
        ),
        prefix + "_early_stop_direction": actual_stop.get("direction"),
        prefix + "_scanned_distance_mm": metrics.get("scanned_distance_mm"),
        prefix + "_actual_saved_distance_mm": metrics.get(
            "actual_saved_distance_mm"
        ),
        prefix + "_actual_saved_fraction": metrics.get(
            "actual_saved_fraction"
        ),
        prefix + "_airgap_npz": airgap.get("data_file"),
        prefix + "_airgap_plot": airgap.get("plot_file"),
        prefix + "_legacy_square_npz": square.get("data_file"),
        prefix + "_legacy_square_air_detected": square.get(
            "legacy_air_gap_detected"
        ),
        prefix + "_legacy_square_air_fraction": square.get(
            "legacy_air_fraction"
        ),
        prefix + "_legacy_square_centroid_mm": json.dumps(
            square.get("legacy_air_gap_centroid_mm")
        ),
        prefix + "_legacy_square_sample_count": square.get("sample_count"),
        prefix + "_legacy_square_duration_s": square.get("scan_duration_s"),
        prefix + "_contact_bag": phase.get("bag"),
    }


def row_from_manifest(path):
    with path.open() as stream:
        manifest = json.load(stream)
    trial = manifest.get("trial", {})
    truth = manifest.get("theoretical_plane", {})
    normal = truth.get("normal_in_reference_tool_frame") or []
    normal = list(normal[:3]) + [None] * max(0, 3 - len(normal))
    row = {
        "session_id": manifest.get("session_id"),
        "trial_index": trial.get("index"),
        "attempt": trial.get("attempt", 1),
        "site_label": trial.get("site_label"),
        "status": manifest.get("status"),
        "commanded_x_deg": trial.get("x_deg"),
        "commanded_y_deg": trial.get("y_deg"),
        "rotation_order": truth.get("rotation_order"),
        "plane_normal_x": normal[0],
        "plane_normal_y": normal[1],
        "plane_normal_z": normal[2],
        "plane_dz_dx": truth.get("plane_dz_dx"),
        "plane_dz_dy": truth.get("plane_dz_dy"),
        "manifest": str(path.resolve()),
        "error": manifest.get("error"),
        "correction_stop_reason": manifest.get("correction_stop_reason"),
    }
    row.update(phase_columns(manifest, "pre_correction", "pre"))
    final_post_phase = manifest.get("final_post_phase", "post_correction")
    row["final_post_phase"] = final_post_phase
    row.update(phase_columns(manifest, final_post_phase, "post"))
    rounds = manifest.get("correction_rounds", []) or []
    final_correction_phase = (
        rounds[-1].get("correction_phase", "correction")
        if rounds
        else "correction"
    )
    correction_path = path.parent / final_correction_phase / "correction.json"
    correction = {}
    if correction_path.is_file():
        try:
            with correction_path.open() as stream:
                correction = json.load(stream)
        except (OSError, TypeError, ValueError):
            correction = {}
    decision = correction.get("correction_decision", {}) or {}
    row.update({
        "publish_strategy_requested": decision.get("requested_strategy"),
        "publish_strategy_used": decision.get("strategy_used"),
        "publish_apply_rotation": decision.get("apply_rotation"),
        "publish_reason": decision.get("reason"),
        "publish_roll_deg": decision.get("roll_deg"),
        "publish_pitch_deg": decision.get("pitch_deg"),
        "publish_total_angle_deg": decision.get("total_angle_deg"),
        "publish_confidence_score": decision.get("confidence_score"),
        "publish_severity_score": decision.get("severity_score"),
        "publish_gates": json.dumps(decision.get("gates"), sort_keys=True),
        "correction_round_count": len(rounds),
        "correction_rounds": json.dumps(rounds, sort_keys=True),
    })
    pre_norm = row.get("pre_centroid_norm_mm")
    post_norm = row.get("post_centroid_norm_mm")
    row["centroid_norm_reduction_mm"] = (
        None if pre_norm is None or post_norm is None else pre_norm - post_norm
    )
    row["centroid_norm_reduction_fraction"] = (
        None
        if pre_norm in (None, 0.0) or post_norm is None
        else 1.0 - post_norm / pre_norm
    )
    row["gap_area_fraction_reduction"] = (
        None
        if row.get("pre_gap_area_fraction") is None
        or row.get("post_gap_area_fraction") is None
        else float(row["pre_gap_area_fraction"])
        - float(row["post_gap_area_fraction"])
    )
    row["correction_json"] = str(correction_path.resolve())
    return row


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("session_directory")
    parser.add_argument("--output")
    args = parser.parse_args()

    session = Path(args.session_directory).expanduser()
    manifests = sorted(session.glob("trial_*/manifest.json"))
    if not manifests:
        raise RuntimeError("No trial manifests found under {}".format(session))
    rows = [row_from_manifest(path) for path in manifests]
    destination = (
        Path(args.output).expanduser()
        if args.output
        else session / "validation_summary.csv"
    )
    destination.parent.mkdir(parents=True, exist_ok=True)
    fields = []
    for row in rows:
        for key in row:
            if key not in fields:
                fields.append(key)
    with destination.open("w", newline="") as stream:
        writer = csv.DictWriter(stream, fieldnames=fields)
        writer.writeheader()
        writer.writerows(rows)
    print(str(destination.resolve()))


if __name__ == "__main__":
    main()
