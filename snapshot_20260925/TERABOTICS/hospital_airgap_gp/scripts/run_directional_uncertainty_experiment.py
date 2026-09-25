#!/usr/bin/env python3
"""Evaluate amplitude/phase GP decision uncertainty along outer-in scans.

The three non-measured directions are deterministic rotations of held-out
table-scan surfaces. They test route and algorithm orientation sensitivity;
they are not independent physical acquisitions.

No severity field is used. The two GP posterior intervals are passed directly
through the original client's amplitude/phase OR decision rule.
"""

import argparse
import csv
import json
import math
import subprocess
import sys
import time
from dataclasses import replace
from pathlib import Path

import matplotlib

matplotlib.use("Agg")
import matplotlib.pyplot as plt
import numpy as np
from scipy.linalg import solve_triangular


PROJECT_ROOT = Path(__file__).resolve().parents[2]
SCRIPT_DIR = Path(__file__).resolve().parent
if str(SCRIPT_DIR) not in sys.path:
    sys.path.insert(0, str(SCRIPT_DIR))

from compare_original_client_outer_in import (  # noqa: E402
    rectangular_spiral_vertices,
    sample_polyline,
)
from run_table_scan_gp_experiment import (  # noqa: E402
    SurfaceRecord,
    centroid_offsets,
    evenly_subsample,
    field_descriptor,
    gp_config,
    mask_metrics,
    prefix_indices,
    route_budgets,
    sample_surface,
    surface_interpolator,
    write_csv,
)
from gp_common import (  # noqa: E402
    GPFit,
    coordinate_normalization,
    fit_gp_predict,
    gp_kernel,
    normalize_coords,
)


DEFAULT_SOURCE_RESULTS = (
    PROJECT_ROOT
    / "hospital_airgap_gp"
    / "results"
    / "table_scan_gp_outer_in_qc_filtered"
)
DEFAULT_OUTPUT_DIR = (
    PROJECT_ROOT
    / "hospital_airgap_gp"
    / "results"
    / "directional_uncertainty_stop"
)

# np.rot90 rotates array indices counter-clockwise, but the surface arrays use
# row index as increasing physical Y (imshow origin="lower"). Therefore k=1
# is a clockwise rotation in the physical XY plane.
DIRECTION_ROTATIONS = (
    ("-Y", 0),
    ("-X", 1),
    ("+Y", 2),
    ("+X", 3),
)
DEFAULT_UNCERTAINTY_THRESHOLDS = (
    0.0,
    0.01,
    0.025,
    0.05,
    0.075,
    0.10,
    0.15,
    0.20,
    0.30,
    0.40,
    0.50,
    0.60,
    0.70,
    0.80,
    0.90,
)


def read_csv(path):
    with Path(path).open(newline="") as stream:
        return list(csv.DictReader(stream))


def load_surface_records(source_results):
    source_results = Path(source_results)
    excluded = {
        (row["source_group"], row["scan_id"])
        for row in read_csv(source_results / "tables" / "quality_excluded.csv")
    }
    records = []
    for path in sorted((source_results / "preprocessed_surfaces").glob("*.npz")):
        with np.load(path, allow_pickle=False) as data:
            source_file = Path(str(data["source_file"].item()))
            source_group = str(data["source_group"].item())
            scan_id = source_file.stem
            if (source_group, scan_id) in excluded:
                continue
            records.append(
                SurfaceRecord(
                    scan_id=scan_id,
                    source_group=source_group,
                    source_path=source_file,
                    angle_deg=float(data["angle_deg"].item()),
                    x_axis=np.asarray(data["x_axis"], dtype=np.float64),
                    y_axis=np.asarray(data["y_axis"], dtype=np.float64),
                    amplitude_error_log=np.asarray(
                        data["amplitude_error_log"], dtype=np.float64
                    ),
                    phase_error_log=np.asarray(
                        data["phase_error_log"], dtype=np.float64
                    ),
                    severity=np.asarray(data["severity"], dtype=np.float64),
                    air_mask=np.asarray(data["air_mask"], dtype=bool),
                    linear_valid_mask=np.asarray(
                        data["linear_valid_mask"], dtype=bool
                    ),
                    surface_path=path,
                )
            )
    records.sort(key=lambda item: (item.source_group, item.angle_deg, item.scan_id))
    return records


def load_fold_parameters(source_results):
    parameters = {}
    for row in read_csv(
        Path(source_results) / "tables" / "fold_kernel_parameters.csv"
    ):
        key = (row["held_out_source_group"], row["held_out_scan_id"])
        parameters.setdefault(key, {})[row["feature"]] = {
            "feature": row["feature"],
            "lengthscale_x": float(row["lengthscale_x"]),
            "lengthscale_y": float(row["lengthscale_y"]),
            "signal_std": float(row["signal_std"]),
            "noise_std": float(row["noise_std"]),
            "kernel": row["kernel"],
            "optimize_kernel": False,
        }
    return parameters


def attach_fold_target_scaling(parameters, records):
    """Attach held-out-safe physical feature scaling to every LOSO fold."""

    record_lookup = {
        (record.source_group, record.scan_id): record for record in records
    }
    for held_out_key, feature_parameters in parameters.items():
        training_records = [
            record
            for key, record in record_lookup.items()
            if key != held_out_key
        ]
        if not training_records:
            raise RuntimeError(f"no training records for LOSO fold {held_out_key}")
        for feature in ("amplitude_error_log", "phase_error_log"):
            values = np.concatenate(
                [
                    np.asarray(getattr(record, feature), dtype=np.float64).ravel()
                    for record in training_records
                ]
            )
            values = values[np.isfinite(values)]
            if not len(values):
                raise RuntimeError(
                    f"no finite {feature} values for LOSO fold {held_out_key}"
                )
            target_std = float(np.std(values))
            if target_std < 1e-6:
                target_std = 1.0
            feature_parameters[feature]["target_mean"] = float(np.mean(values))
            feature_parameters[feature]["target_std"] = target_std
            feature_parameters[feature]["target_scaling"] = (
                "pooled_training_surfaces_only"
            )
    return parameters


def rotate_surface_record(record, quarter_turns):
    quarter_turns = int(quarter_turns) % 4
    return replace(
        record,
        amplitude_error_log=np.rot90(
            record.amplitude_error_log, k=quarter_turns
        ).copy(),
        phase_error_log=np.rot90(
            record.phase_error_log, k=quarter_turns
        ).copy(),
        severity=np.rot90(record.severity, k=quarter_turns).copy(),
        air_mask=np.rot90(record.air_mask, k=quarter_turns).copy(),
        linear_valid_mask=np.rot90(
            record.linear_valid_mask, k=quarter_turns
        ).copy(),
    )


def feature_confidence_maps(payload, beta, base_threshold, phase_beta=None):
    """Apply confidence intervals directly to the original-client rule.

    The original rule calls a point air-like when amplitude_error_log <= T OR
    phase_error_log <= T. A point is decision-certain only when the complete
    posterior intervals imply either air or good contact.
    """

    amplitude_beta = float(beta)
    phase_beta = amplitude_beta if phase_beta is None else float(phase_beta)
    amplitude_mean = np.asarray(payload["amplitude_mean"], dtype=np.float64)
    amplitude_std = np.asarray(
        payload.get("amplitude_latent_std", payload["amplitude_std"]),
        dtype=np.float64,
    )
    phase_mean = np.asarray(payload["phase_mean"], dtype=np.float64)
    phase_std = np.asarray(
        payload.get("phase_latent_std", payload["phase_std"]),
        dtype=np.float64,
    )
    amplitude_lower = amplitude_mean - amplitude_beta * amplitude_std
    amplitude_upper = amplitude_mean + amplitude_beta * amplitude_std
    phase_lower = phase_mean - phase_beta * phase_std
    phase_upper = phase_mean + phase_beta * phase_std
    threshold = float(base_threshold)

    amplitude_threshold_ambiguous = (amplitude_lower <= threshold) & (
        amplitude_upper > threshold
    )
    phase_threshold_ambiguous = (phase_lower <= threshold) & (
        phase_upper > threshold
    )
    definite_air = (amplitude_upper <= threshold) | (phase_upper <= threshold)
    definite_good = (amplitude_lower > threshold) & (phase_lower > threshold)
    uncertain = ~(definite_air | definite_good)
    mean_air = (amplitude_mean <= threshold) | (phase_mean <= threshold)
    return {
        "amplitude_lower": amplitude_lower,
        "amplitude_upper": amplitude_upper,
        "phase_lower": phase_lower,
        "phase_upper": phase_upper,
        "amplitude_threshold_ambiguous": amplitude_threshold_ambiguous,
        "phase_threshold_ambiguous": phase_threshold_ambiguous,
        "definite_air": definite_air,
        "definite_good": definite_good,
        "uncertain": uncertain,
        "mean_air": mean_air,
    }


def add_uncertainty_metrics(
    row,
    payload,
    context,
    direction,
    quarter_turns,
    amplitude_beta,
    phase_beta,
    base_threshold,
):
    maps = feature_confidence_maps(
        payload, amplitude_beta, base_threshold, phase_beta
    )
    true_mask = context["true_mask"]
    certain_wrong = (maps["definite_air"] & ~true_mask) | (
        maps["definite_good"] & true_mask
    )
    augmented = {
        **row,
        "synthetic_direction": direction,
        "rotation_quarter_turns": int(quarter_turns),
        "amplitude_uncertainty_beta": float(amplitude_beta),
        "phase_uncertainty_beta": float(phase_beta),
        "uncertainty_fraction": float(np.mean(maps["uncertain"])),
        "definite_air_fraction": float(np.mean(maps["definite_air"])),
        "definite_good_fraction": float(np.mean(maps["definite_good"])),
        "amplitude_threshold_ambiguous_fraction": float(
            np.mean(maps["amplitude_threshold_ambiguous"])
        ),
        "phase_threshold_ambiguous_fraction": float(
            np.mean(maps["phase_threshold_ambiguous"])
        ),
        "mean_amplitude_interval_width": float(
            np.mean(maps["amplitude_upper"] - maps["amplitude_lower"])
        ),
        "mean_phase_interval_width": float(
            np.mean(maps["phase_upper"] - maps["phase_lower"])
        ),
        "certain_wrong_fraction": float(np.mean(certain_wrong)),
        "decision_certainty_accuracy": float(1.0 - np.mean(certain_wrong)),
        "amplitude_latent_coverage": float(
            np.mean(
                np.abs(payload["amplitude_mean"] - context["true_amplitude"])
                <= amplitude_beta * payload["amplitude_latent_std"]
            )
        ),
        "phase_latent_coverage": float(
            np.mean(
                np.abs(payload["phase_mean"] - context["true_phase"])
                <= phase_beta * payload["phase_latent_std"]
            )
        ),
    }
    return augmented, {**payload, **maps}


def prepare_prefix_gp(train_coords, train_values, query_coords, parameters):
    """Precompute exact fixed-kernel GP quantities for every route prefix.

    Route coordinates and query coordinates are known before acquisition. The
    top-left Cholesky factor and forward-solve entries for prefix n do not
    depend on future target values, so this batch implementation reproduces a
    causal one-point-at-a-time update without repeatedly refactorizing K_n.
    """

    train_coords = np.asarray(train_coords, dtype=np.float64)
    train_values = np.asarray(train_values, dtype=np.float64)
    query_coords = np.asarray(query_coords, dtype=np.float64)
    minimum, span = coordinate_normalization(
        np.vstack([train_coords, query_coords])
    )
    train_x = normalize_coords(train_coords, minimum, span)
    query_x = normalize_coords(query_coords, minimum, span)
    if "target_mean" not in parameters or "target_std" not in parameters:
        raise ValueError(
            "causal prefix GP requires target_mean/target_std from training data"
        )
    target_mean = float(parameters["target_mean"])
    target_std = float(parameters["target_std"])
    if target_std < 1e-6:
        raise ValueError("training target_std must be positive")
    normalized_values = (train_values - target_mean) / target_std
    lengthscale_x = float(parameters["lengthscale_x"])
    lengthscale_y = float(parameters["lengthscale_y"])
    signal_std = float(parameters["signal_std"])
    noise_std = float(parameters["noise_std"])
    signal_variance = signal_std**2
    kernel = gp_kernel(
        train_x,
        train_x,
        lengthscale_x,
        lengthscale_y,
        signal_variance,
    )
    kernel.flat[:: len(train_x) + 1] += noise_std**2 + 1e-6
    lower = np.linalg.cholesky(kernel)
    train_query = gp_kernel(
        train_x,
        query_x,
        lengthscale_x,
        lengthscale_y,
        signal_variance,
    )
    projected = solve_triangular(
        lower, train_query, lower=True, check_finite=False
    )
    solved_values = solve_triangular(
        lower, normalized_values, lower=True, check_finite=False
    )
    return {
        "cumulative_projected_targets": np.cumsum(
            projected * solved_values[:, None], axis=0
        ),
        "cumulative_projected_square": np.cumsum(
            projected * projected, axis=0
        ),
        "route_point_count": len(train_values),
        "signal_variance": signal_variance,
        "noise_variance": noise_std**2,
        "target_mean": target_mean,
        "target_std": target_std,
        "parameters": {
            "lengthscale_x": lengthscale_x,
            "lengthscale_y": lengthscale_y,
            "signal_std_normalized": signal_std,
            "noise_std_normalized": noise_std,
            "coordinate_minimum": minimum.tolist(),
            "coordinate_span": span.tolist(),
            "optimized": False,
        },
    }


def predict_prefix_gp(prepared, prefix_count):
    prefix_count = int(prefix_count)
    if prefix_count < 1 or prefix_count > prepared["route_point_count"]:
        raise ValueError("prefix_count lies outside the prepared route")
    index = prefix_count - 1
    target_mean = prepared["target_mean"]
    target_std = prepared["target_std"]
    mean = target_mean + target_std * (
        prepared["cumulative_projected_targets"][index]
    )
    latent_variance = np.maximum(
        prepared["signal_variance"]
        - prepared["cumulative_projected_square"][index],
        0.0,
    )
    latent_std = target_std * np.sqrt(latent_variance)
    predictive_std = target_std * np.sqrt(
        latent_variance + prepared["noise_variance"]
    )
    return GPFit(
        mean=mean,
        std=predictive_std,
        latent_std=latent_std,
        parameters={
            **prepared["parameters"],
            "target_mean": target_mean,
            "target_std": target_std,
        },
    )


def feature_checkpoint_prediction(
    record,
    route_points,
    cumulative_distance,
    budget,
    query_coords,
    true_amplitude,
    true_phase,
    true_descriptor,
    amplitude_route,
    phase_route,
    parameters,
    max_observations,
    base_threshold,
    amplitude_fit=None,
    phase_fit=None,
):
    """Fit the two GPs and apply the unmodified original-client OR rule."""

    started = time.perf_counter()
    traversed_indices = prefix_indices(cumulative_distance, budget)
    model_indices = (
        traversed_indices
        if not max_observations
        else evenly_subsample(traversed_indices, max_observations)
    )
    observed_points = route_points[model_indices]
    amplitude_observed = amplitude_route[model_indices]
    phase_observed = phase_route[model_indices]
    if amplitude_fit is None:
        amplitude_fit = fit_gp_predict(
            observed_points,
            amplitude_observed,
            query_coords,
            gp_config(parameters["amplitude_error_log"]),
        )
    if phase_fit is None:
        phase_fit = fit_gp_predict(
            observed_points,
            phase_observed,
            query_coords,
            gp_config(parameters["phase_error_log"]),
        )
    predicted_mask = (amplitude_fit.mean <= base_threshold) | (
        phase_fit.mean <= base_threshold
    )
    predicted_descriptor = field_descriptor(query_coords, predicted_mask)
    true_mask = (true_amplitude <= base_threshold) | (
        true_phase <= base_threshold
    )
    metrics = mask_metrics(true_mask, predicted_mask)
    traversed_air = (amplitude_route[traversed_indices] <= base_threshold) | (
        phase_route[traversed_indices] <= base_threshold
    )
    offset_x, offset_y, offset_distance = centroid_offsets(
        true_descriptor["centroid"], predicted_descriptor["centroid"]
    )
    elapsed_ms = (time.perf_counter() - started) * 1000.0
    row = {
        "scan_id": record.scan_id,
        "source_group": record.source_group,
        "angle_deg": record.angle_deg,
        "method": "two_gp_original_client_mean_rule",
        "checkpoint_index": "",
        "checkpoint": "",
        "distance_mm": float(min(budget, cumulative_distance[-1])),
        "route_length_mm": float(cumulative_distance[-1]),
        "distance_fraction": float(min(budget, cumulative_distance[-1]))
        / float(cumulative_distance[-1]),
        "traversed_route_points": len(traversed_indices),
        "model_observations": len(model_indices),
        "update_compute_ms": elapsed_ms,
        "observed_air_points": int(np.sum(traversed_air)),
        "reference_label": true_descriptor["label"],
        "predicted_label": predicted_descriptor["label"],
        "binary_correct": int(
            (true_descriptor["label"] == "good_contact")
            == (predicted_descriptor["label"] == "good_contact")
        ),
        "exact_label_correct": int(
            true_descriptor["label"] == predicted_descriptor["label"]
        ),
        "reference_air_fraction": true_descriptor["fraction"],
        "predicted_air_fraction": predicted_descriptor["fraction"],
        "amplitude_rmse": float(
            np.sqrt(np.mean((amplitude_fit.mean - true_amplitude) ** 2))
        ),
        "phase_rmse": float(
            np.sqrt(np.mean((phase_fit.mean - true_phase) ** 2))
        ),
        "centroid_offset_x_mm": offset_x,
        "centroid_offset_y_mm": offset_y,
        "centroid_offset_distance_mm": offset_distance,
        "centroid_error_mm": offset_distance,
        "reference_centroid_x_mm": (
            ""
            if true_descriptor["centroid"] is None
            else true_descriptor["centroid"][0]
        ),
        "reference_centroid_y_mm": (
            ""
            if true_descriptor["centroid"] is None
            else true_descriptor["centroid"][1]
        ),
        "predicted_centroid_x_mm": (
            ""
            if predicted_descriptor["centroid"] is None
            else predicted_descriptor["centroid"][0]
        ),
        "predicted_centroid_y_mm": (
            ""
            if predicted_descriptor["centroid"] is None
            else predicted_descriptor["centroid"][1]
        ),
        **metrics,
    }
    payload = {
        "amplitude_mean": amplitude_fit.mean,
        "amplitude_std": amplitude_fit.std,
        "amplitude_latent_std": amplitude_fit.latent_std,
        "phase_mean": phase_fit.mean,
        "phase_std": phase_fit.std,
        "phase_latent_std": phase_fit.latent_std,
        "predicted_mask": predicted_mask,
        "predicted_descriptor": predicted_descriptor,
        "model_points": observed_points,
    }
    return row, payload


def run_rotated_case(
    record,
    parameters,
    direction,
    quarter_turns,
    *,
    pitch_mm,
    route_spacing_mm,
    checkpoint_step_mm,
    max_observations,
    base_threshold,
):
    rotated = rotate_surface_record(record, quarter_turns)
    xx, yy = np.meshgrid(rotated.x_axis, rotated.y_axis)
    query_coords = np.column_stack([xx.ravel(), yy.ravel()])
    true_amplitude = rotated.amplitude_error_log.ravel()
    true_phase = rotated.phase_error_log.ravel()
    true_mask = (true_amplitude <= base_threshold) | (
        true_phase <= base_threshold
    )
    true_descriptor = field_descriptor(query_coords, true_mask)
    bounds = (
        float(rotated.x_axis[0]),
        float(rotated.x_axis[-1]),
        float(rotated.y_axis[0]),
        float(rotated.y_axis[-1]),
    )
    vertices = rectangular_spiral_vertices(bounds, pitch_mm)
    route_points, cumulative_distance = sample_polyline(vertices, route_spacing_mm)
    amplitude_route = sample_surface(
        surface_interpolator(rotated, "amplitude_error_log"), route_points
    )
    phase_route = sample_surface(
        surface_interpolator(rotated, "phase_error_log"), route_points
    )
    context = {
        "query_coords": query_coords,
        "true_amplitude": true_amplitude,
        "true_phase": true_phase,
        "true_mask": true_mask,
        "true_descriptor": true_descriptor,
        "route_points": route_points,
        "cumulative_distance": cumulative_distance,
        "vertices": vertices,
        "shape": rotated.air_mask.shape,
        "x_axis": rotated.x_axis,
        "y_axis": rotated.y_axis,
    }
    rows = []
    payloads = []
    budgets = route_budgets(
        float(cumulative_distance[-1]), checkpoint_step_mm
    )
    use_prefix_acceleration = (
        not max_observations or max_observations >= len(route_points)
    )
    preparation_ms_per_update = 0.0
    if use_prefix_acceleration:
        preparation_started = time.perf_counter()
        amplitude_prepared = prepare_prefix_gp(
            route_points,
            amplitude_route,
            query_coords,
            parameters["amplitude_error_log"],
        )
        phase_prepared = prepare_prefix_gp(
            route_points,
            phase_route,
            query_coords,
            parameters["phase_error_log"],
        )
        preparation_ms_per_update = (
            (time.perf_counter() - preparation_started) * 1000.0 / len(budgets)
        )
    for checkpoint_index, budget in enumerate(budgets, start=1):
        amplitude_fit = None
        phase_fit = None
        prediction_maximum = max_observations
        if use_prefix_acceleration:
            prefix_count = len(prefix_indices(cumulative_distance, budget))
            amplitude_fit = predict_prefix_gp(amplitude_prepared, prefix_count)
            phase_fit = predict_prefix_gp(phase_prepared, prefix_count)
            prediction_maximum = 0
        row, payload = feature_checkpoint_prediction(
            rotated,
            route_points,
            cumulative_distance,
            budget,
            query_coords,
            true_amplitude,
            true_phase,
            true_descriptor,
            amplitude_route,
            phase_route,
            parameters,
            prediction_maximum,
            base_threshold,
            amplitude_fit=amplitude_fit,
            phase_fit=phase_fit,
        )
        row["update_compute_ms"] += preparation_ms_per_update
        row["prefix_accelerated"] = int(use_prefix_acceleration)
        row["checkpoint_index"] = checkpoint_index
        row["checkpoint"] = (
            "full"
            if budget >= cumulative_distance[-1] - 1e-6
            else str(int(round(budget)))
        )
        rows.append(row)
        payloads.append(payload)
    return rows, payloads, context


def append_feature_residual_ratios(ratios, payloads, context):
    for feature, truth_key in (
        ("amplitude", "true_amplitude"),
        ("phase", "true_phase"),
    ):
        std = np.stack(
            [
                np.asarray(payload[f"{feature}_latent_std"], dtype=np.float64)
                for payload in payloads
            ]
        )
        mean = np.stack(
            [
                np.asarray(payload[f"{feature}_mean"], dtype=np.float64)
                for payload in payloads
            ]
        )
        error = np.abs(mean - np.asarray(context[truth_key], dtype=np.float64))
        valid = np.isfinite(error) & np.isfinite(std) & (std > 1e-9)
        ratios[feature].append(error[valid] / std[valid])


def betas_from_residual_ratios(ratios, target_coverage=0.95):
    if not 0.5 < target_coverage < 1.0:
        raise ValueError("target latent coverage must lie between 0.5 and 1")
    calibrated = {}
    for feature, parts in ratios.items():
        if not parts:
            raise RuntimeError(f"no residuals available to calibrate {feature}")
        values = np.concatenate(parts)
        calibrated[feature] = float(np.quantile(values, target_coverage))
    return calibrated


def calibrate_feature_betas(case_results, target_coverage=0.95):
    """Calibrate latent multipliers on physically measured -Y LOSO residuals."""

    ratios = {"amplitude": [], "phase": []}
    for case in case_results:
        if case["direction"] == "-Y":
            append_feature_residual_ratios(
                ratios, case["payloads"], case["context"]
            )
    return betas_from_residual_ratios(ratios, target_coverage)


def augment_case_with_uncertainty(
    case, amplitude_beta, phase_beta, base_threshold
):
    rows = []
    payloads = []
    for row, payload in zip(case["rows"], case["payloads"]):
        augmented_row, augmented_payload = add_uncertainty_metrics(
            row,
            payload,
            case["context"],
            case["direction"],
            case["quarter_turns"],
            amplitude_beta,
            phase_beta,
            base_threshold,
        )
        rows.append(augmented_row)
        payloads.append(augmented_payload)
    return rows, payloads


def select_uncertainty_stop(rows, threshold):
    ordered = sorted(rows, key=lambda row: int(row["checkpoint_index"]))
    selected = next(
        (
            row
            for row in ordered
            if float(row["uncertainty_fraction"]) <= float(threshold)
        ),
        ordered[-1],
    )
    result = dict(selected)
    result["uncertainty_stop_threshold"] = float(threshold)
    result["early_stopped"] = int(
        float(selected["distance_mm"])
        < float(selected["route_length_mm"]) - 1e-6
    )
    result["saved_distance_fraction"] = 1.0 - float(
        selected["distance_fraction"]
    )
    return result


def _numeric(rows, field):
    return [
        float(row[field])
        for row in rows
        if row.get(field, "") not in {"", None}
        and np.isfinite(float(row[field]))
    ]


def summarize_selected(rows, threshold, direction="all"):
    offsets = _numeric(rows, "centroid_offset_distance_mm")
    return {
        "uncertainty_stop_threshold": float(threshold),
        "synthetic_direction": direction,
        "case_count": len(rows),
        "early_stop_count": int(sum(int(row["early_stopped"]) for row in rows)),
        "early_stop_rate": float(np.mean([int(row["early_stopped"]) for row in rows])),
        "mean_selected_distance_mm": float(
            np.mean([float(row["distance_mm"]) for row in rows])
        ),
        "mean_saved_distance_fraction": float(
            np.mean([float(row["saved_distance_fraction"]) for row in rows])
        ),
        "binary_accuracy": float(
            np.mean([int(row["binary_correct"]) for row in rows])
        ),
        "centroid_pair_count": len(offsets),
        "median_centroid_offset_mm": (
            "" if not offsets else float(np.median(offsets))
        ),
        "p90_centroid_offset_mm": (
            "" if not offsets else float(np.percentile(offsets, 90))
        ),
        "mean_uncertainty_fraction_at_stop": float(
            np.mean([float(row["uncertainty_fraction"]) for row in rows])
        ),
        "mean_certain_wrong_fraction": float(
            np.mean([float(row["certain_wrong_fraction"]) for row in rows])
        ),
        "mean_decision_certainty_accuracy": float(
            np.mean([float(row["decision_certainty_accuracy"]) for row in rows])
        ),
        "mean_amplitude_latent_coverage": float(
            np.mean([float(row["amplitude_latent_coverage"]) for row in rows])
        ),
        "mean_phase_latent_coverage": float(
            np.mean([float(row["phase_latent_coverage"]) for row in rows])
        ),
        "mean_update_compute_ms": float(
            np.mean([float(row["update_compute_ms"]) for row in rows])
        ),
        "p95_update_compute_ms": float(
            np.percentile([float(row["update_compute_ms"]) for row in rows], 95)
        ),
    }


def threshold_sweep(checkpoint_rows, thresholds):
    grouped = {}
    for row in checkpoint_rows:
        key = (
            row["source_group"],
            row["scan_id"],
            row["synthetic_direction"],
        )
        grouped.setdefault(key, []).append(row)
    selected_rows = []
    summary_rows = []
    for threshold in thresholds:
        selected = [
            select_uncertainty_stop(rows, threshold)
            for rows in grouped.values()
        ]
        selected_rows.extend(selected)
        summary_rows.append(summarize_selected(selected, threshold))
        for direction, _ in DIRECTION_ROTATIONS:
            direction_rows = [
                row
                for row in selected
                if row["synthetic_direction"] == direction
            ]
            summary_rows.append(
                summarize_selected(direction_rows, threshold, direction)
            )
    return selected_rows, summary_rows


def recommend_threshold(summary_rows, target_p90_mm=1.5):
    overall = [row for row in summary_rows if row["synthetic_direction"] == "all"]
    by_threshold = {}
    for row in summary_rows:
        by_threshold.setdefault(
            float(row["uncertainty_stop_threshold"]), []
        ).append(row)

    def eligible_at_limit(row, limit):
        peers = by_threshold[float(row["uncertainty_stop_threshold"])]
        directions = [
            item for item in peers if item["synthetic_direction"] != "all"
        ]
        return (
            float(row["binary_accuracy"]) >= 0.999
            and row["p90_centroid_offset_mm"] != ""
            and float(row["p90_centroid_offset_mm"]) <= limit
            and len(directions) == len(DIRECTION_ROTATIONS)
            and all(
                float(item["binary_accuracy"]) >= 0.999
                and item["p90_centroid_offset_mm"] != ""
                and float(item["p90_centroid_offset_mm"]) <= limit
                for item in directions
            )
        )

    eligible = [row for row in overall if eligible_at_limit(row, target_p90_mm)]
    target_used = target_p90_mm
    if not eligible:
        target_used = 3.0
        eligible = [row for row in overall if eligible_at_limit(row, target_used)]
    if not eligible:
        eligible = overall
        target_used = math.nan
    selected = max(
        eligible,
        key=lambda row: (
            float(row["mean_saved_distance_fraction"]),
            float(row["binary_accuracy"]),
            -float(row["p90_centroid_offset_mm"] or math.inf),
        ),
    )
    return selected, target_used


def plot_threshold_tradeoff(summary_rows, recommended_threshold, output_path):
    rows = sorted(
        (row for row in summary_rows if row["synthetic_direction"] == "all"),
        key=lambda row: float(row["uncertainty_stop_threshold"]),
    )
    thresholds = np.asarray(
        [float(row["uncertainty_stop_threshold"]) for row in rows]
    )
    figure, axes = plt.subplots(1, 3, figsize=(15, 4.6), constrained_layout=True)
    axes[0].plot(
        thresholds,
        [float(row["mean_saved_distance_fraction"]) for row in rows],
        marker="o",
    )
    axes[0].set_ylabel("Mean route fraction saved")
    axes[1].plot(
        thresholds,
        [float(row["binary_accuracy"]) for row in rows],
        marker="o",
    )
    axes[1].set_ylabel("Gap / no-gap accuracy")
    axes[1].set_ylim(0.0, 1.02)
    axes[2].plot(
        thresholds,
        [
            np.nan
            if row["p90_centroid_offset_mm"] == ""
            else float(row["p90_centroid_offset_mm"])
            for row in rows
        ],
        marker="o",
    )
    axes[2].set_ylabel("P90 centroid offset (mm)")
    for axis in axes:
        axis.axvline(recommended_threshold, color="tab:red", linestyle="--")
        axis.set_xlabel("Uncertain grid-fraction stop threshold")
        axis.grid(alpha=0.25)
    figure.suptitle("Pure confidence-bound stopping threshold sweep")
    output_path = Path(output_path)
    output_path.parent.mkdir(parents=True, exist_ok=True)
    figure.savefig(output_path, dpi=160, bbox_inches="tight")
    plt.close(figure)


def plot_direction_summary(direction_rows, output_path):
    lookup = {row["synthetic_direction"]: row for row in direction_rows}
    labels = [direction for direction, _ in DIRECTION_ROTATIONS]
    x = np.arange(len(labels))
    figure, axes = plt.subplots(1, 3, figsize=(14, 4.6), constrained_layout=True)
    axes[0].bar(
        x,
        [float(lookup[label]["mean_saved_distance_fraction"]) for label in labels],
    )
    axes[0].set_ylabel("Mean route fraction saved")
    axes[1].bar(
        x,
        [
            np.nan
            if lookup[label]["median_centroid_offset_mm"] == ""
            else float(lookup[label]["median_centroid_offset_mm"])
            for label in labels
        ],
    )
    axes[1].set_ylabel("Median centroid offset (mm)")
    axes[2].bar(
        x,
        [
            np.nan
            if lookup[label]["p90_centroid_offset_mm"] == ""
            else float(lookup[label]["p90_centroid_offset_mm"])
            for label in labels
        ],
    )
    axes[2].set_ylabel("P90 centroid offset (mm)")
    for axis in axes:
        axis.set_xticks(x, labels)
        axis.grid(axis="y", alpha=0.25)
    figure.suptitle("Synthetic direction stress test at selected threshold")
    output_path = Path(output_path)
    output_path.parent.mkdir(parents=True, exist_ok=True)
    figure.savefig(output_path, dpi=160, bbox_inches="tight")
    plt.close(figure)


def plot_uncertainty_curves(
    checkpoint_rows, recommended_threshold, update_step_mm, output_path
):
    grouped = {}
    for row in checkpoint_rows:
        key = (
            row["synthetic_direction"],
            row["source_group"],
            row["scan_id"],
        )
        grouped.setdefault(key, []).append(row)
    figure, axes = plt.subplots(2, 2, figsize=(12, 9), constrained_layout=True)
    for axis, (direction, _) in zip(axes.ravel(), DIRECTION_ROTATIONS):
        direction_groups = [
            (key, sorted(rows, key=lambda item: int(item["checkpoint_index"])))
            for key, rows in grouped.items()
            if key[0] == direction
        ]
        direction_groups.sort(
            key=lambda item: (
                float(item[1][0]["angle_deg"]),
                item[0][1],
                item[0][2],
            )
        )
        for (_, source_group, _), rows in direction_groups:
            angle = float(rows[0]["angle_deg"])
            axis.plot(
                [float(row["distance_mm"]) for row in rows],
                [float(row["uncertainty_fraction"]) for row in rows],
                linewidth=1.2,
                alpha=0.75,
                label=f"{source_group} {angle:g} deg",
            )
        axis.axhline(
            recommended_threshold,
            color="black",
            linestyle="--",
            linewidth=1.1,
            label=f"candidate={recommended_threshold:g}",
        )
        axis.set_title(f"Synthetic {direction}")
        axis.set_xlabel("Scanned route distance (mm)")
        axis.set_ylabel("Uncertain grid fraction")
        axis.set_ylim(0.0, 1.02)
        axis.grid(alpha=0.25)
        axis.legend(fontsize=7, ncol=2)
    figure.suptitle(
        "Amplitude/phase GP decision uncertainty at every "
        f"{update_step_mm:g} mm update"
    )
    output_path = Path(output_path)
    output_path.parent.mkdir(parents=True, exist_ok=True)
    figure.savefig(output_path, dpi=160, bbox_inches="tight")
    plt.close(figure)


def create_checkpoint_video(
    payloads,
    context,
    output_path,
    fps=20,
):
    shape = context["shape"]
    output_path = Path(output_path)
    output_path.parent.mkdir(parents=True, exist_ok=True)
    scale = 12
    width = int(shape[1] * scale)
    height = int(shape[0] * scale)
    command = [
        "ffmpeg",
        "-y",
        "-loglevel",
        "error",
        "-f",
        "rawvideo",
        "-pix_fmt",
        "rgb24",
        "-s",
        f"{width}x{height}",
        "-r",
        f"{fps:g}",
        "-i",
        "-",
        "-an",
        "-c:v",
        "libx264",
        "-preset",
        "veryfast",
        "-crf",
        "20",
        "-pix_fmt",
        "yuv420p",
        str(output_path),
    ]
    process = subprocess.Popen(command, stdin=subprocess.PIPE)
    try:
        for payload in payloads:
            uncertain = np.asarray(payload["uncertain"], dtype=bool).reshape(
                shape
            )
            # origin="lower" equivalent: physical +Y is displayed upward.
            pixels = np.where(np.flipud(uncertain), 0, 255).astype(np.uint8)
            pixels = np.repeat(np.repeat(pixels, scale, axis=0), scale, axis=1)
            rgb = np.repeat(pixels[:, :, None], 3, axis=2)
            process.stdin.write(rgb.tobytes())
    finally:
        if process.stdin is not None:
            process.stdin.close()
    return_code = process.wait()
    if return_code:
        raise RuntimeError(f"ffmpeg failed with exit code {return_code}")


def save_uncertainty_trace(path, rows, payloads, context):
    maps = np.stack(
        [
            np.asarray(payload["uncertain"], dtype=np.uint8).reshape(
                context["shape"]
            )
            for payload in payloads
        ]
    )
    np.savez_compressed(
        path,
        distance_mm=np.asarray([row["distance_mm"] for row in rows]),
        distance_fraction=np.asarray([row["distance_fraction"] for row in rows]),
        uncertainty_fraction=np.asarray(
            [row["uncertainty_fraction"] for row in rows]
        ),
        uncertainty_maps=maps,
        x_axis=np.asarray(context["x_axis"]),
        y_axis=np.asarray(context["y_axis"]),
    )


def write_full_training_deployment_artifact(
    source_results,
    output_dir,
    records,
    calibrated_betas,
    uncertainty_threshold,
    base_threshold,
):
    """Export all-10 kernel parameters without treating in-sample replay as test."""

    source_path = Path(source_results) / "trained_table_gp_kernel.json"
    source = json.loads(source_path.read_text())
    kernels = {}
    for feature in ("amplitude_error_log", "phase_error_log"):
        values = np.concatenate(
            [
                np.asarray(getattr(record, feature), dtype=np.float64).ravel()
                for record in records
            ]
        )
        values = values[np.isfinite(values)]
        kernels[feature] = {
            **source["kernels"][feature],
            "target_mean": float(np.mean(values)),
            "target_std": float(np.std(values)),
            "target_scaling": "pooled_all_10_training_surfaces",
            "optimize_kernel_online": False,
        }
    artifact = {
        "artifact_version": 1,
        "artifact_name": "final_all10_amplitude_phase_uncertainty_gp",
        "artifact_type": "deployment_gp_hyperparameters_and_fixed_target_scaling",
        "contains_fitted_posterior_weights": False,
        "source_kernel_artifact": str(source_path.resolve()),
        "training_scan_count": len(records),
        "training_scan_ids": [
            f"{record.source_group}/{record.scan_id}" for record in records
        ],
        "kernels": kernels,
        "original_client_rule": {
            "base_threshold": float(base_threshold),
            "air_gap": (
                "amplitude_error_log <= base_threshold OR "
                "phase_error_log <= base_threshold"
            ),
        },
        "uncertainty": {
            "standard_deviation": "latent_function_std_excluding_noise",
            "beta_amplitude": float(calibrated_betas["amplitude"]),
            "beta_phase": float(calibrated_betas["phase"]),
            "candidate_uncertain_grid_fraction_threshold": float(
                uncertainty_threshold
            ),
            "beta_validation": "LOSO physical -Y residual calibration",
        },
        "validation": {
            "method": "LOSO results in this output directory",
            "important": (
                "This all-10 artifact is for prediction on a new scan. "
                "Replaying any of its 10 training scans is in-sample and is "
                "not an independent accuracy estimate."
            ),
        },
        "research_status": "candidate_not_robot_safety_validated",
    }
    path = Path(output_dir) / "final_deployment_gp_parameters.json"
    path.write_text(json.dumps(artifact, indent=2) + "\n")
    return path


def write_reports(
    output_dir,
    records,
    checkpoint_rows,
    direction_rows,
    recommended,
    target_used,
    amplitude_beta,
    phase_beta,
    beta_calibration_target,
    base_threshold,
    update_step_mm,
    video_count,
):
    output_dir = Path(output_dir)
    threshold = float(recommended["uncertainty_stop_threshold"])
    p90 = (
        math.nan
        if recommended["p90_centroid_offset_mm"] == ""
        else float(recommended["p90_centroid_offset_mm"])
    )
    median = (
        math.nan
        if recommended["median_centroid_offset_mm"] == ""
        else float(recommended["median_centroid_offset_mm"])
    )
    saved = float(recommended["mean_saved_distance_fraction"])
    accuracy = float(recommended["binary_accuracy"])
    compute_ms = np.asarray(
        [float(row["update_compute_ms"]) for row in checkpoint_rows]
    )
    updates_per_case = len(checkpoint_rows) // (
        len(records) * len(DIRECTION_ROTATIONS)
    )
    direction_lines = []
    for direction, _ in DIRECTION_ROTATIONS:
        row = next(
            item
            for item in direction_rows
            if item["synthetic_direction"] == direction
        )
        direction_lines.append(
            f"| {direction} | {float(row['mean_saved_distance_fraction']):.1%} | "
            f"{float(row['binary_accuracy']):.3f} | "
            f"{float(row['median_centroid_offset_mm'] or math.nan):.2f} | "
            f"{float(row['p90_centroid_offset_mm'] or math.nan):.2f} |"
        )
    direction_table = "\n".join(direction_lines)

    english = f"""# Amplitude/Phase GP Uncertainty Replay

## Conclusion First

This corrected experiment uses **two GPs only**: one for
`amplitude_error_log` and one for `phase_error_log`. It does not build or fit a
severity field. The posterior means are classified with the unchanged original
client rule:

```text
air_gap = (amplitude_error_log <= {base_threshold:g}) OR
          (phase_error_log <= {base_threshold:g})
```

All `{len(records)}` retained scans were replayed in `-Y/-X/+Y/+X`, for
`{len(records) * 4}` correlated cases. Only `-Y` was physically measured; the
other directions are deterministic surface rotations and are not independent
physical data. Each case is updated every `{update_step_mm:g} mm`, producing
about `{updates_per_case}` posterior updates and one full-route uncertainty-map
video. The videos do not execute early stopping.

The feature-specific latent bounds are:

```text
A_L = mean_A - beta_A * latent_std_A
A_U = mean_A + beta_A * latent_std_A
P_L = mean_P - beta_P * latent_std_P
P_U = mean_P + beta_P * latent_std_P
```

with `beta_A={amplitude_beta:.3f}` and `beta_P={phase_beta:.3f}`, calibrated to
`{beta_calibration_target:.1%}` pointwise held-out coverage using only physical
`-Y` LOSO residuals. Each fold also fixes the feature mean and scale from its
nine training surfaces. It never estimates uncertainty scale from the current
prefix, which would be falsely narrow before signal variation is observed.
Decision states are computed directly from the original OR rule:

```text
definitely air  = (A_U <= T) OR (P_U <= T)
definitely good = (A_L >  T) AND (P_L >  T)
uncertain       = NOT(definitely air OR definitely good)
```

The stopping score is the fraction of the 2D grid marked `uncertain`. A
retrospective candidate threshold is `{threshold:g}`. At its first crossing,
the replay saves `{saved:.1%}` of route on average, gives gap/no-gap agreement
`{accuracy:.3f}`, median centroid offset `{median:.2f} mm`, and pooled P90
offset `{p90:.2f} mm` relative to the original-client result on the complete
surface. The threshold was selected only when every synthetic direction met
the binary and P90 target (`{target_used:g} mm`). It is a candidate for a
prospective test, not a robot-safety threshold.

| Synthetic direction | Mean route saved | Binary agreement | Median offset (mm) | P90 offset (mm) |
|---|---:|---:|---:|---:|
{direction_table}

## Runtime

Across all posterior updates, mean compute time was
`{float(np.mean(compute_ms)):.1f} ms/update` and P95 was
`{float(np.percentile(compute_ms, 95)):.1f} ms/update` on this workstation,
excluding video encoding. This supports per-sample offline replay; deployment
latency must be measured again on the robot computer.

## Interpretation and Limits

The black pixels in each video are decision-uncertain; white pixels are already
certain as either air or good contact. `uncertainty_fraction` is therefore a
direct observable curve for selecting a time/accuracy operating point. The
reference here is the original client applied to the complete interpolated
amplitude/phase surface. It is not physical correction success or manually
verified robot-action ground truth.

`final_deployment_gp_parameters.json` separately contains kernels and fixed
feature scaling trained on all 10 retained scans. It is intended for a new
11th scan. Replaying one of the same 10 scans with that artifact would be an
in-sample reconstruction, not an independent accuracy measurement.

## Outputs

- `videos/*.mp4`: `{video_count}` full-route uncertainty-only replays
- `uncertainty_traces/*.npz`: every binary uncertainty map and distance
- `tables/checkpoint_uncertainty.csv`: every `{update_step_mm:g} mm` update
- `tables/threshold_sweep.csv`: candidate threshold trade-off
- `figures/uncertainty_curves.png`: all 40 uncertainty trajectories
- `figures/threshold_tradeoff.png`: route saving, binary agreement, and offset
- `final_deployment_gp_parameters.json`: all-10 parameters for a future new scan
"""

    chinese = f"""# Amplitude/Phase GP 不确定性动态重放

## 一眼结论

这次修正后的实验只使用两个 GP：一个预测 `amplitude_error_log`，另一个预测
`phase_error_log`。没有建立或训练 severity field。两个 GP 的 posterior mean
直接送入没有修改的 original client 判定：

```text
air_gap = (amplitude_error_log <= {base_threshold:g}) OR
          (phase_error_log <= {base_threshold:g})
```

全部 `{len(records)}` 个保留数据都按 `-Y/-X/+Y/+X` 重放，共
`{len(records) * 4}` 个相关案例。只有 `-Y` 是物理实测，另外三个方向是确定性旋转
surface，不能视为独立物理数据。每个案例每 `{update_step_mm:g} mm` 更新一次，约
`{updates_per_case}` 次 posterior update，并生成一个走完整条路线、不会真正提前停止的
uncertainty-only 视频。

两个特征分别计算 latent confidence bounds：

```text
A_L = mean_A - beta_A * latent_std_A
A_U = mean_A + beta_A * latent_std_A
P_L = mean_P - beta_P * latent_std_P
P_U = mean_P + beta_P * latent_std_P
```

其中 `beta_A={amplitude_beta:.3f}`、`beta_P={phase_beta:.3f}`，只用真实 `-Y`
的 LOSO held-out residual 标定到 `{beta_calibration_target:.1%}` pointwise
coverage。每个 fold 的特征 mean 和 scale 也只由另外九个训练 surface 固定提供，绝不从
当前 prefix 估计 uncertainty scale，否则在尚未看到信号变化时会产生虚假的窄区间。
随后直接按照 original client 的 OR 逻辑确定状态：

```text
确定是 air  = (A_U <= T) OR (P_U <= T)
确定是 good = (A_L >  T) AND (P_L >  T)
不确定       = NOT(确定是 air OR 确定是 good)
```

停止分数就是整个二维平面中黑色不确定像素的比例。回顾性分析给出的候选 threshold
为 `{threshold:g}`：在第一次低于该值时，平均节省 `{saved:.1%}` 路径，gap/no-gap
一致率为 `{accuracy:.3f}`，相对完整 surface 上 original-client centroid 的 median
offset 为 `{median:.2f} mm`、总体 P90 为 `{p90:.2f} mm`。选择时要求每个 synthetic
direction 都满足 binary 和 P90 目标（`{target_used:g} mm`）。它只能作为下一轮前瞻实验
的候选值，不能直接作为机器人安全阈值。

| Synthetic direction | 平均节省路径 | Binary 一致率 | Median offset (mm) | P90 offset (mm) |
|---|---:|---:|---:|---:|
{direction_table}

## 计算速度

在本工作站上，全部 posterior update 平均耗时
`{float(np.mean(compute_ms)):.1f} ms/update`，P95 为
`{float(np.percentile(compute_ms, 95)):.1f} ms/update`，不包括视频编码。这说明按采样点
离线更新可行；部署到机器人电脑后仍需重新实测 latency。

## 如何理解

视频中黑色表示 original-client 决策仍不确定，白色表示已经可以确定为 air 或 good。
因此 `uncertainty_fraction` 曲线可以直接用于选择时间与定位误差的折中。这里的 reference
是把 original client 应用于完整插值 amplitude/phase surface 的结果，不是机器人修正
成功率，也不是人工确认的 robot-action ground truth。

`final_deployment_gp_parameters.json` 另外保存了使用全部 10 个保留扫描训练的 kernel
和固定特征尺度，用于未来第 11 个新扫描。如果用它重放这 10 个训练扫描中的任意一个，
只能算 in-sample reconstruction，不能算独立准确率测试。

## 输出

- `videos/*.mp4`：全部 `{video_count}` 个 uncertainty-only 完整路线视频
- `uncertainty_traces/*.npz`：每一步 binary uncertainty map 和距离
- `tables/checkpoint_uncertainty.csv`：每 `{update_step_mm:g} mm` 一次更新
- `tables/threshold_sweep.csv`：候选 threshold 的时间/误差折中
- `figures/uncertainty_curves.png`：全部 40 条 uncertainty 变化曲线
- `figures/threshold_tradeoff.png`：路径节省、binary 一致率和 centroid offset
- `final_deployment_gp_parameters.json`：供未来新扫描使用的 all-10 参数
"""
    (output_dir / "README.md").write_text(english)
    (output_dir / "README_ZH.md").write_text(chinese)


def parse_thresholds(value):
    return tuple(float(item.strip()) for item in value.split(",") if item.strip())


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--source-results", default=str(DEFAULT_SOURCE_RESULTS))
    parser.add_argument("--output-dir", default=str(DEFAULT_OUTPUT_DIR))
    parser.add_argument("--pitch-mm", type=float, default=4.0)
    parser.add_argument("--route-spacing-mm", type=float, default=0.5)
    parser.add_argument(
        "--update-step-mm",
        "--checkpoint-step-mm",
        dest="update_step_mm",
        type=float,
        default=0.5,
        help="Posterior update interval; 0.5 mm matches every route sample",
    )
    parser.add_argument(
        "--max-observations",
        type=int,
        default=0,
        help="0 keeps every observed route point and enables prefix acceleration",
    )
    parser.add_argument("--base-threshold", type=float, default=-1.5)
    parser.add_argument("--beta", type=float, default=1.96)
    parser.add_argument("--beta-calibration-target", type=float, default=0.95)
    parser.add_argument(
        "--no-calibrate-beta",
        action="store_true",
        help="Use --beta for both features instead of held-out -Y calibration",
    )
    parser.add_argument(
        "--uncertainty-thresholds",
        default=",".join(str(value) for value in DEFAULT_UNCERTAINTY_THRESHOLDS),
    )
    parser.add_argument("--target-p90-mm", type=float, default=1.5)
    parser.add_argument("--video-fps", type=float, default=20.0)
    parser.add_argument("--no-videos", action="store_true")
    args = parser.parse_args()
    if args.beta <= 0.0:
        raise ValueError("beta must be positive")
    if not 0.5 < args.beta_calibration_target < 1.0:
        raise ValueError("beta calibration target must lie between 0.5 and 1")
    if args.update_step_mm <= 0.0:
        raise ValueError("update step must be positive")
    if args.video_fps <= 0.0:
        raise ValueError("video fps must be positive")
    thresholds = parse_thresholds(args.uncertainty_thresholds)
    if not thresholds or any(value < 0.0 or value > 1.0 for value in thresholds):
        raise ValueError("uncertainty thresholds must lie in [0, 1]")

    source_results = Path(args.source_results).resolve()
    output_dir = Path(args.output_dir).resolve()
    table_dir = output_dir / "tables"
    figure_dir = output_dir / "figures"
    video_dir = output_dir / "videos"
    trace_dir = output_dir / "uncertainty_traces"
    for directory in (output_dir, table_dir, figure_dir, video_dir, trace_dir):
        directory.mkdir(parents=True, exist_ok=True)
    for stale in video_dir.glob("*.mp4"):
        stale.unlink()
    for stale in trace_dir.glob("*.npz"):
        stale.unlink()

    records = load_surface_records(source_results)
    fold_parameters = load_fold_parameters(source_results)
    attach_fold_target_scaling(fold_parameters, records)
    total = len(records) * len(DIRECTION_ROTATIONS)
    for record in records:
        key = (record.source_group, record.scan_id)
        if key not in fold_parameters:
            raise KeyError(f"missing LOSO parameters for {key}")

    if args.no_calibrate_beta:
        calibrated_betas = {
            "amplitude": float(args.beta),
            "phase": float(args.beta),
        }
        beta_calibration_source = "disabled_fixed_cli_value"
    else:
        ratios = {"amplitude": [], "phase": []}
        for index, record in enumerate(records, start=1):
            key = (record.source_group, record.scan_id)
            rows, payloads, context = run_rotated_case(
                record,
                fold_parameters[key],
                "-Y",
                0,
                pitch_mm=args.pitch_mm,
                route_spacing_mm=args.route_spacing_mm,
                checkpoint_step_mm=args.update_step_mm,
                max_observations=args.max_observations,
                base_threshold=args.base_threshold,
            )
            append_feature_residual_ratios(ratios, payloads, context)
            print(
                f"[beta {index}/{len(records)}] "
                f"{record.source_group}/{record.scan_id} physical -Y"
            )
            del rows, payloads, context
        calibrated_betas = betas_from_residual_ratios(
            ratios, args.beta_calibration_target
        )
        beta_calibration_source = "physical_-Y_LOSO_every_route_sample"
    print(
        "Calibrated latent beta: "
        f"amplitude={calibrated_betas['amplitude']:.6f}, "
        f"phase={calibrated_betas['phase']:.6f}"
    )

    checkpoint_rows = []
    artifact_rows = []
    completed = 0
    video_count = 0
    for record in records:
        key = (record.source_group, record.scan_id)
        for direction, quarter_turns in DIRECTION_ROTATIONS:
            raw_rows, raw_payloads, context = run_rotated_case(
                record,
                fold_parameters[key],
                direction,
                quarter_turns,
                pitch_mm=args.pitch_mm,
                route_spacing_mm=args.route_spacing_mm,
                checkpoint_step_mm=args.update_step_mm,
                max_observations=args.max_observations,
                base_threshold=args.base_threshold,
            )
            case = {
                "record": record,
                "direction": direction,
                "quarter_turns": quarter_turns,
                "rows": raw_rows,
                "payloads": raw_payloads,
                "context": context,
            }
            rows, payloads = augment_case_with_uncertainty(
                case,
                calibrated_betas["amplitude"],
                calibrated_betas["phase"],
                args.base_threshold,
            )
            checkpoint_rows.extend(rows)
            safe_group = record.source_group.replace("/", "_").replace(" ", "_")
            safe_direction = direction.replace("+", "plus").replace("-", "minus")
            stem = f"{safe_group}__{record.scan_id}__{safe_direction}"
            trace_path = trace_dir / f"{stem}.npz"
            save_uncertainty_trace(trace_path, rows, payloads, context)
            video_path = video_dir / f"{stem}.mp4"
            if not args.no_videos:
                create_checkpoint_video(
                    payloads,
                    context,
                    video_path,
                    fps=args.video_fps,
                )
                video_count += 1
            artifact_rows.append(
                {
                    "source_group": record.source_group,
                    "scan_id": record.scan_id,
                    "angle_deg": record.angle_deg,
                    "synthetic_direction": direction,
                    "rotation_quarter_turns": quarter_turns,
                    "update_count": len(rows),
                    "trace_file": str(trace_path.relative_to(output_dir)),
                    "video_file": (
                        ""
                        if args.no_videos
                        else str(video_path.relative_to(output_dir))
                    ),
                }
            )
            completed += 1
            print(
                f"[{completed}/{total}] {record.source_group}/{record.scan_id} "
                f"synthetic {direction}: {len(rows)} updates"
            )

    selected_rows, summary_rows = threshold_sweep(checkpoint_rows, thresholds)
    recommended, target_used = recommend_threshold(
        summary_rows, args.target_p90_mm
    )
    recommended_threshold = float(
        recommended["uncertainty_stop_threshold"]
    )
    direction_rows = [
        row
        for row in summary_rows
        if row["synthetic_direction"] != "all"
        and abs(
            float(row["uncertainty_stop_threshold"]) - recommended_threshold
        )
        < 1e-12
    ]

    write_csv(table_dir / "checkpoint_uncertainty.csv", checkpoint_rows)
    write_csv(table_dir / "selected_stops.csv", selected_rows)
    write_csv(table_dir / "threshold_sweep.csv", summary_rows)
    write_csv(table_dir / "direction_summary.csv", direction_rows)
    write_csv(table_dir / "artifact_manifest.csv", artifact_rows)
    plot_threshold_tradeoff(
        summary_rows,
        recommended_threshold,
        figure_dir / "threshold_tradeoff.png",
    )
    plot_direction_summary(
        direction_rows, figure_dir / "direction_comparison.png"
    )
    plot_uncertainty_curves(
        checkpoint_rows,
        recommended_threshold,
        args.update_step_mm,
        figure_dir / "uncertainty_curves.png",
    )
    write_full_training_deployment_artifact(
        source_results,
        output_dir,
        records,
        calibrated_betas,
        recommended_threshold,
        args.base_threshold,
    )

    write_reports(
        output_dir,
        records,
        checkpoint_rows,
        direction_rows,
        recommended,
        target_used,
        calibrated_betas["amplitude"],
        calibrated_betas["phase"],
        args.beta_calibration_target,
        args.base_threshold,
        args.update_step_mm,
        video_count,
    )
    compute_ms = np.asarray(
        [float(row["update_compute_ms"]) for row in checkpoint_rows]
    )
    metadata = {
        "source_results": str(source_results),
        "physical_measured_direction": "-Y only",
        "synthetic_direction_rotations": {
            direction: quarter_turns
            for direction, quarter_turns in DIRECTION_ROTATIONS
        },
        "source_scan_count": len(records),
        "correlated_rotated_case_count": len(records) * 4,
        "validation": "LOSO fold-specific tuned kernels",
        "gp_targets": ["amplitude_error_log", "phase_error_log"],
        "gp_target_scaling": "pooled LOSO training surfaces; fixed before replay",
        "intermediate_severity_field_used": False,
        "prediction_rule": (
            "amplitude_mean <= threshold OR phase_mean <= threshold"
        ),
        "pitch_mm": args.pitch_mm,
        "route_spacing_mm": args.route_spacing_mm,
        "update_step_mm": args.update_step_mm,
        "max_observations": args.max_observations,
        "base_feature_threshold": args.base_threshold,
        "confidence_beta": calibrated_betas,
        "beta_calibration_target": args.beta_calibration_target,
        "beta_calibration_source": beta_calibration_source,
        "stopping_standard_deviation": "latent_function_std_excluding_noise",
        "uncertainty_definition": (
            "neither definitely_air nor definitely_good under the original "
            "amplitude/phase OR rule"
        ),
        "stopping_metric": "fraction of original-client decision-uncertain grid",
        "uncertainty_thresholds": list(thresholds),
        "recommended_uncertainty_threshold": recommended_threshold,
        "target_p90_mm_used": target_used,
        "updates_total": len(checkpoint_rows),
        "mean_update_compute_ms": float(np.mean(compute_ms)),
        "p95_update_compute_ms": float(np.percentile(compute_ms, 95)),
        "video_count": video_count,
        "video_mode": "full route; uncertainty map only; no early stop executed",
        "research_status": "retrospective synthetic-rotation stress test",
    }
    (output_dir / "run_metadata.json").write_text(
        json.dumps(metadata, indent=2) + "\n"
    )
    print(f"Results written to {output_dir}")


if __name__ == "__main__":
    main()
