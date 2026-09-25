#!/usr/bin/env python3
"""Tune route-conditioned amplitude/phase GPs with dense predictive loss.

The GP context is always the sparse, continuous outer-in route. Dense full-scan
surfaces are used only as offline predictive targets. Points inside one THz
spot radius of the route are excluded from the tuning objective so that the
optimizer is rewarded for interpolation/extrapolation rather than reproducing
its inputs.

This is a seen-scan hyperparameter fit. It is not an independent generalization
test and it never installs the resulting artifact into the live client.
"""

from __future__ import annotations

import argparse
import copy
import csv
from dataclasses import dataclass
import json
import math
from pathlib import Path
import sys

import matplotlib

matplotlib.use("Agg")
import matplotlib.pyplot as plt
import numpy as np
from scipy.interpolate import RegularGridInterpolator
from scipy.linalg import solve_triangular
from scipy.optimize import minimize
from scipy.spatial import cKDTree


PROJECT_ROOT = Path(__file__).resolve().parents[2]
SCRIPT_DIR = Path(__file__).resolve().parent
LIVE_DIR = (
    PROJECT_ROOT
    / "hospital_airgap_gp"
    / "force_prior_replay_table_scan2"
    / "live_client"
)
for import_dir in (SCRIPT_DIR, LIVE_DIR):
    if str(import_dir) not in sys.path:
        sys.path.insert(0, str(import_dir))

import train_four_direction_force_gp as route_training  # noqa: E402
from amplitude_phase_model import AmplitudePhaseModelConfig  # noqa: E402


FEATURES = route_training.FEATURES
FEATURE_LABELS = route_training.FEATURE_LABELS
JITTER = route_training.JITTER
DEFAULT_CONFIG = (
    PROJECT_ROOT
    / "hospital_airgap_gp"
    / "configs"
    / "four_direction_force_gp_v2.json"
)
DEFAULT_SOURCE_ROOT = (
    PROJECT_ROOT
    / "hospital_airgap_gp"
    / "results"
    / "four_direction_force_gp_v2"
)
DEFAULT_OUTPUT = (
    PROJECT_ROOT
    / "hospital_airgap_gp"
    / "results"
    / "four_direction_predictive_loss_gp_v3"
)
DEFAULT_BASELINE_ARTIFACT = LIVE_DIR / "amplitude_phase_force_prior_v2.json"
DEFAULT_FOOTPRINT_RADIUS_MM = 1.5
DEFAULT_DISTANCE_EDGES_MM = (2.5, 4.0)
LENGTHSCALE_BOUNDS = (0.03, 1.0)
NUGGET_RATIO_BOUNDS = (0.002, 1.0)
SIGNAL_STD_BOUNDS = (0.10, 3.0)
NOISE_STD_BOUNDS = (0.005, 0.80)


@dataclass
class FeatureTrainingData:
    feature: str
    route_normalized: np.ndarray
    query_normalized: np.ndarray
    route_targets: np.ndarray
    full_targets: np.ndarray
    full_values: np.ndarray
    full_prior: np.ndarray
    valid_masks: np.ndarray
    supervision_weights: np.ndarray
    distance_to_route_mm: np.ndarray
    distance_bin: np.ndarray
    target_std: float


def write_csv(path: Path, rows: list[dict]) -> None:
    if not rows:
        raise ValueError("cannot write an empty CSV: %s" % path)
    path.parent.mkdir(parents=True, exist_ok=True)
    with path.open("w", newline="") as stream:
        writer = csv.DictWriter(stream, fieldnames=list(rows[0]))
        writer.writeheader()
        writer.writerows(rows)


def load_baseline_artifact(path: Path) -> dict:
    with Path(path).open() as stream:
        artifact = json.load(stream)
    AmplitudePhaseModelConfig.load(path)
    return artifact


def pooled_force_slope(records, feature: str) -> float:
    numerator = 0.0
    denominator = 0.0
    for record in records:
        if not record.force_quality_eligible:
            continue
        profile = record.force_profile - np.mean(record.force_profile)
        values = record.route_values(feature)
        values = values - np.mean(values)
        numerator += float(profile @ values)
        denominator += float(profile @ profile)
    if denominator <= 1e-12:
        raise RuntimeError("force profiles have no usable directional variation")
    return numerator / denominator


def fit_mean_parameters(
    records,
    feature: str,
    prior_strength: float,
    force_slope: float | None = None,
) -> dict:
    """Fit fixed scaling using route observations and the deployable force mean."""

    slope = pooled_force_slope(records, feature) if force_slope is None else force_slope
    adjusted = []
    for record in records:
        contribution = np.zeros_like(record.force_profile)
        if record.force_quality_eligible:
            contribution = prior_strength * slope * (record.force_profile - 0.5)
        adjusted.append(record.route_values(feature) - contribution)
    target_mean = float(np.mean(np.concatenate(adjusted)))

    residuals = []
    for record in records:
        mean = np.full(len(record.route_coords), target_mean, dtype=np.float64)
        if record.force_quality_eligible:
            mean += prior_strength * slope * (record.force_profile - 0.5)
        residuals.append(record.route_values(feature) - mean)
    target_std = float(np.std(np.column_stack(residuals)))
    if not np.isfinite(target_std) or target_std < 1e-8:
        raise RuntimeError("invalid target scale for %s" % feature)
    return {
        "feature": feature,
        "target_mean": target_mean,
        "target_std": target_std,
        "force_directional_slope": float(slope),
        "prior_strength": float(prior_strength),
        "eligible_scan_count": int(
            sum(record.force_quality_eligible for record in records)
        ),
    }


def interpolate_valid_mask(record, query: np.ndarray) -> np.ndarray:
    with np.load(record.surface_path, allow_pickle=False) as surface:
        valid = np.asarray(surface["linear_valid_mask"], dtype=np.float64)
    interpolator = RegularGridInterpolator(
        (record.y_axis, record.x_axis),
        valid,
        method="nearest",
        bounds_error=False,
        fill_value=0.0,
    )
    return np.asarray(interpolator(query[:, [1, 0]]) >= 0.5, dtype=bool)


def route_distances(query: np.ndarray, route: np.ndarray) -> np.ndarray:
    distances, _ = cKDTree(np.asarray(route, dtype=np.float64)).query(
        np.asarray(query, dtype=np.float64), k=1
    )
    return np.asarray(distances, dtype=np.float64)


def distance_bins(
    distances: np.ndarray,
    footprint_radius_mm: float,
    edges_mm: tuple[float, float],
) -> np.ndarray:
    near_edge, middle_edge = edges_mm
    if not footprint_radius_mm < near_edge < middle_edge:
        raise ValueError("distance edges must increase beyond the footprint")
    bins = np.full(len(distances), -1, dtype=np.int8)
    bins[(distances > footprint_radius_mm) & (distances <= near_edge)] = 0
    bins[(distances > near_edge) & (distances <= middle_edge)] = 1
    bins[distances > middle_edge] = 2
    return bins


def balanced_supervision_weights(
    valid_masks: np.ndarray,
    bins: np.ndarray,
) -> np.ndarray:
    """Give every scan and every non-empty off-route distance bin equal mass."""

    valid_masks = np.asarray(valid_masks, dtype=bool)
    if valid_masks.ndim != 2 or valid_masks.shape[0] != len(bins):
        raise ValueError("valid mask must have shape (query, scan)")
    weights = np.zeros(valid_masks.shape, dtype=np.float64)
    scan_count = valid_masks.shape[1]
    for scan_index in range(scan_count):
        available = [
            bin_index
            for bin_index in range(3)
            if np.any(valid_masks[:, scan_index] & (bins == bin_index))
        ]
        if not available:
            raise ValueError("scan %d has no valid off-route targets" % scan_index)
        bin_mass = 1.0 / (scan_count * len(available))
        for bin_index in available:
            selected = valid_masks[:, scan_index] & (bins == bin_index)
            weights[selected, scan_index] = bin_mass / int(np.sum(selected))
    if not np.isclose(float(np.sum(weights)), 1.0, atol=1e-10):
        raise AssertionError("supervision weights do not sum to one")
    return weights


def prepare_feature_data(
    records,
    feature: str,
    mean_parameters: dict,
    query: np.ndarray,
    bounds: tuple[float, ...],
    footprint_radius_mm: float,
    distance_edges_mm: tuple[float, float],
) -> FeatureTrainingData:
    route = records[0].route_coords
    route_targets = []
    full_targets = []
    full_values = []
    full_priors = []
    valid_masks = []
    for record in records:
        route_prior = route_training.prior_mean(
            record, route, mean_parameters, bounds, "runtime_force"
        )
        query_prior = route_training.prior_mean(
            record, query, mean_parameters, bounds, "runtime_force"
        )
        values = route_training.interpolate_surface(record, query, feature)
        route_targets.append(
            (record.route_values(feature) - route_prior)
            / mean_parameters["target_std"]
        )
        full_targets.append(
            (values - query_prior) / mean_parameters["target_std"]
        )
        full_values.append(values)
        full_priors.append(query_prior)
        valid_masks.append(interpolate_valid_mask(record, query))

    valid_matrix = np.column_stack(valid_masks)
    distances = route_distances(query, route)
    bins = distance_bins(distances, footprint_radius_mm, distance_edges_mm)
    weights = balanced_supervision_weights(valid_matrix, bins)
    return FeatureTrainingData(
        feature=feature,
        route_normalized=route_training.normalize_coordinates(route, bounds),
        query_normalized=route_training.normalize_coordinates(query, bounds),
        route_targets=np.column_stack(route_targets),
        full_targets=np.column_stack(full_targets),
        full_values=np.column_stack(full_values),
        full_prior=np.column_stack(full_priors),
        valid_masks=valid_matrix,
        supervision_weights=weights,
        distance_to_route_mm=distances,
        distance_bin=bins,
        target_std=float(mean_parameters["target_std"]),
    )


def conditional_posterior_normalized(
    route_coords: np.ndarray,
    query_coords: np.ndarray,
    route_targets: np.ndarray,
    lengthscale_x: float,
    lengthscale_y: float,
    signal_std: float,
    noise_std: float,
) -> tuple[np.ndarray, np.ndarray, np.ndarray]:
    covariance = route_training.matern52(
        route_coords,
        route_coords,
        lengthscale_x,
        lengthscale_y,
        signal_std,
    )
    covariance.flat[:: len(route_coords) + 1] += noise_std**2 + JITTER
    try:
        lower = np.linalg.cholesky(covariance)
    except np.linalg.LinAlgError as error:
        raise ValueError("non-positive GP covariance") from error
    alpha = solve_triangular(
        lower.T,
        solve_triangular(lower, route_targets, lower=True, check_finite=False),
        lower=False,
        check_finite=False,
    )
    cross = route_training.matern52(
        query_coords,
        route_coords,
        lengthscale_x,
        lengthscale_y,
        signal_std,
    )
    mean = cross @ alpha
    projected = solve_triangular(lower, cross.T, lower=True, check_finite=False)
    latent_variance = np.maximum(
        signal_std**2 - np.sum(projected * projected, axis=0), 0.0
    )
    predictive_variance = latent_variance + noise_std**2
    return mean, latent_variance, predictive_variance


def balanced_rmse(
    prediction: np.ndarray,
    target: np.ndarray,
    weights: np.ndarray,
) -> float:
    error = np.asarray(prediction) - np.asarray(target)
    return float(np.sqrt(np.sum(np.asarray(weights) * error * error)))


def predictive_objective(
    log_parameters: np.ndarray,
    data: FeatureTrainingData,
    isotropic: bool = False,
) -> float:
    parameters = np.exp(log_parameters)
    if isotropic:
        lengthscale_x = lengthscale_y = float(parameters[0])
        nugget_ratio = float(parameters[1])
    else:
        lengthscale_x, lengthscale_y, nugget_ratio = map(float, parameters)
    try:
        mean, _, _ = conditional_posterior_normalized(
            data.route_normalized,
            data.query_normalized,
            data.route_targets,
            lengthscale_x,
            lengthscale_y,
            1.0,
            nugget_ratio,
        )
    except ValueError:
        return 1e12
    value = balanced_rmse(mean, data.full_targets, data.supervision_weights)
    return value if np.isfinite(value) else 1e12


def calibrate_covariance_scale(
    data: FeatureTrainingData,
    lengthscale_x: float,
    lengthscale_y: float,
    nugget_ratio: float,
) -> tuple[float, float, float]:
    """Calibrate the scale not identifiable from posterior-mean RMSE alone."""

    mean, _, unit_predictive_variance = conditional_posterior_normalized(
        data.route_normalized,
        data.query_normalized,
        data.route_targets,
        lengthscale_x,
        lengthscale_y,
        1.0,
        nugget_ratio,
    )
    squared_error = (mean - data.full_targets) ** 2
    scale_squared = float(
        np.sum(
            data.supervision_weights
            * squared_error
            / np.maximum(unit_predictive_variance[:, None], 1e-12)
        )
    )
    lower = max(SIGNAL_STD_BOUNDS[0], NOISE_STD_BOUNDS[0] / nugget_ratio)
    upper = min(SIGNAL_STD_BOUNDS[1], NOISE_STD_BOUNDS[1] / nugget_ratio)
    if lower > upper:
        raise RuntimeError("nugget ratio is incompatible with scale bounds")
    signal_std = float(np.clip(math.sqrt(max(scale_squared, 1e-12)), lower, upper))
    noise_std = float(signal_std * nugget_ratio)
    _, _, predictive_variance = conditional_posterior_normalized(
        data.route_normalized,
        data.query_normalized,
        data.route_targets,
        lengthscale_x,
        lengthscale_y,
        signal_std,
        noise_std,
    )
    point_nll = 0.5 * (
        np.log(2.0 * math.pi * np.maximum(predictive_variance[:, None], 1e-12))
        + squared_error / np.maximum(predictive_variance[:, None], 1e-12)
    )
    return signal_std, noise_std, float(np.sum(data.supervision_weights * point_nll))


def tune_predictive_kernel(
    data: FeatureTrainingData,
    maxiter: int,
    baseline_parameters: dict,
) -> tuple[dict, list[dict]]:
    bounds = [
        tuple(np.log(LENGTHSCALE_BOUNDS)),
        tuple(np.log(LENGTHSCALE_BOUNDS)),
        tuple(np.log(NUGGET_RATIO_BOUNDS)),
    ]
    baseline_ratio = float(
        baseline_parameters["noise_std"] / baseline_parameters["signal_std"]
    )
    starts = (
        (
            baseline_parameters["lengthscale_x"],
            baseline_parameters["lengthscale_y"],
            baseline_ratio,
        ),
        (0.18, 0.18, 0.05),
        (0.30, 0.30, 0.10),
        (0.12, 0.35, 0.08),
        (0.35, 0.12, 0.08),
    )
    traces = []
    results = []
    for restart, start in enumerate(starts):
        evaluation = 0

        def objective(log_parameters):
            nonlocal evaluation
            value = predictive_objective(log_parameters, data)
            lx, ly, ratio = np.exp(log_parameters)
            traces.append(
                {
                    "feature": data.feature,
                    "model": "anisotropic",
                    "restart": restart,
                    "evaluation": evaluation,
                    "global_evaluation": len(traces),
                    "balanced_normalized_rmse": value,
                    "lengthscale_x": lx,
                    "lengthscale_y": ly,
                    "nugget_ratio": ratio,
                }
            )
            evaluation += 1
            return value

        clipped = np.asarray(
            [
                np.clip(start[0], *LENGTHSCALE_BOUNDS),
                np.clip(start[1], *LENGTHSCALE_BOUNDS),
                np.clip(start[2], *NUGGET_RATIO_BOUNDS),
            ]
        )
        results.append(
            minimize(
                objective,
                np.log(clipped),
                method="L-BFGS-B",
                bounds=bounds,
                options={"maxiter": int(maxiter), "ftol": 1e-10},
            )
        )
    finite = [result for result in results if np.isfinite(result.fun)]
    if not finite:
        raise RuntimeError("predictive optimization failed for %s" % data.feature)
    best = min(finite, key=lambda item: item.fun)
    lx, ly, ratio = map(float, np.exp(best.x))
    signal_std, noise_std, predictive_nll = calibrate_covariance_scale(
        data, lx, ly, ratio
    )

    isotropic_bounds = [
        tuple(np.log(LENGTHSCALE_BOUNDS)),
        tuple(np.log(NUGGET_RATIO_BOUNDS)),
    ]
    isotropic_results = []
    for restart, start in enumerate(((0.18, 0.05), (0.35, 0.10))):
        evaluation = 0

        def isotropic_objective(log_parameters):
            nonlocal evaluation
            value = predictive_objective(log_parameters, data, isotropic=True)
            lengthscale, nugget = np.exp(log_parameters)
            traces.append(
                {
                    "feature": data.feature,
                    "model": "isotropic_comparison",
                    "restart": restart,
                    "evaluation": evaluation,
                    "global_evaluation": len(traces),
                    "balanced_normalized_rmse": value,
                    "lengthscale_x": lengthscale,
                    "lengthscale_y": lengthscale,
                    "nugget_ratio": nugget,
                }
            )
            evaluation += 1
            return value

        isotropic_results.append(
            minimize(
                isotropic_objective,
                np.log(np.asarray(start)),
                method="L-BFGS-B",
                bounds=isotropic_bounds,
                options={"maxiter": int(maxiter), "ftol": 1e-10},
            )
        )
    isotropic_best = min(
        (item for item in isotropic_results if np.isfinite(item.fun)),
        key=lambda item: item.fun,
    )
    return (
        {
            "feature": data.feature,
            "kernel": "anisotropic_matern_5_2",
            "lengthscale_x": lx,
            "lengthscale_y": ly,
            "signal_std": signal_std,
            "noise_std": noise_std,
            "nugget_ratio": ratio,
            "balanced_normalized_rmse": float(best.fun),
            "balanced_raw_rmse": float(best.fun * data.target_std),
            "balanced_predictive_nll": predictive_nll,
            "isotropic_best_normalized_rmse": float(isotropic_best.fun),
            "anisotropic_rmse_improvement": float(isotropic_best.fun - best.fun),
            "lengthscale_at_upper_bound": bool(
                np.isclose(lx, LENGTHSCALE_BOUNDS[1], atol=1e-5, rtol=0.0)
                or np.isclose(ly, LENGTHSCALE_BOUNDS[1], atol=1e-5, rtol=0.0)
            ),
            "signal_std_at_upper_bound": bool(
                np.isclose(
                    signal_std, SIGNAL_STD_BOUNDS[1], atol=1e-5, rtol=0.0
                )
            ),
            "optimizer_success": bool(best.success),
            "optimizer_message": str(best.message),
            "optimizer_evaluations": int(sum(item.nfev for item in results)),
        },
        traces,
    )


def artifact_parameters(artifact: dict, feature: str) -> tuple[dict, dict]:
    gp = artifact["gp"][feature]
    force = artifact["force_prior"]
    return (
        {
            "lengthscale_x": float(gp["lengthscale_x_normalized"]),
            "lengthscale_y": float(gp["lengthscale_y_normalized"]),
            "signal_std": float(gp["signal_std_normalized"]),
            "noise_std": float(gp["noise_std_normalized"]),
        },
        {
            "feature": feature,
            "target_mean": float(gp["target_mean"]),
            "target_std": float(gp["target_std"]),
            "force_directional_slope": float(
                force["feature_directional_slopes"][feature]
            ),
            "prior_strength": float(force["prior_strength"]),
        },
    )


def posterior_for_data(data: FeatureTrainingData, parameters: dict):
    return conditional_posterior_normalized(
        data.route_normalized,
        data.query_normalized,
        data.route_targets,
        parameters["lengthscale_x"],
        parameters["lengthscale_y"],
        parameters["signal_std"],
        parameters["noise_std"],
    )


def weighted_quantile(values: np.ndarray, weights: np.ndarray, quantile: float) -> float:
    values = np.asarray(values, dtype=np.float64).ravel()
    weights = np.asarray(weights, dtype=np.float64).ravel()
    selected = np.isfinite(values) & np.isfinite(weights) & (weights > 0.0)
    values = values[selected]
    weights = weights[selected]
    order = np.argsort(values)
    values = values[order]
    cumulative = np.cumsum(weights[order])
    cumulative /= cumulative[-1]
    return float(values[min(np.searchsorted(cumulative, quantile), len(values) - 1)])


def calibrate_beta(data: FeatureTrainingData, parameters: dict) -> float:
    mean, latent_variance, _ = posterior_for_data(data, parameters)
    ratios = np.abs(data.full_targets - mean) / np.maximum(
        np.sqrt(latent_variance)[:, None], 1e-8
    )
    return weighted_quantile(ratios, data.supervision_weights, 0.95)


def region_masks(data: FeatureTrainingData) -> dict[str, np.ndarray]:
    distance = data.distance_to_route_mm
    return {
        "route_footprint_le_1.5mm": distance <= 1.5,
        "offroute_1.5_to_2.5mm": data.distance_bin == 0,
        "offroute_2.5_to_4mm": data.distance_bin == 1,
        "offroute_gt_4mm": data.distance_bin == 2,
        "all_offroute_gt_1.5mm": data.distance_bin >= 0,
        "all_valid": np.ones(len(distance), dtype=bool),
    }


def evaluate_predictions(
    model_name: str,
    records,
    data: FeatureTrainingData,
    parameters: dict,
) -> tuple[list[dict], dict]:
    normalized_mean, latent_variance, predictive_variance = posterior_for_data(
        data, parameters
    )
    raw_mean = data.full_prior + data.target_std * normalized_mean
    raw_predictive_std = data.target_std * np.sqrt(predictive_variance)[:, None]
    rows = []
    for scan_index, record in enumerate(records):
        for region, region_mask in region_masks(data).items():
            selected = region_mask & data.valid_masks[:, scan_index]
            error = raw_mean[selected, scan_index] - data.full_values[selected, scan_index]
            std = np.maximum(raw_predictive_std[selected, 0], 1e-10)
            nll = 0.5 * (np.log(2.0 * math.pi * std * std) + (error / std) ** 2)
            rows.append(
                {
                    "model": model_name,
                    "feature": data.feature,
                    "dataset_id": record.dataset_id,
                    "scan_id": record.scan_id,
                    "angle_deg": record.angle_deg,
                    "region": region,
                    "point_count": int(np.sum(selected)),
                    "rmse": float(np.sqrt(np.mean(error * error))),
                    "mae": float(np.mean(np.abs(error))),
                    "predictive_nll": float(np.mean(nll)),
                    "coverage_95": float(np.mean(np.abs(error) <= 1.96 * std)),
                }
            )
    payload = {
        "normalized_mean": normalized_mean,
        "raw_mean": raw_mean,
        "latent_variance": latent_variance,
        "predictive_variance": predictive_variance,
    }
    return rows, payload


def summarize_metrics(rows: list[dict]) -> list[dict]:
    summaries = []
    keys = sorted({(row["model"], row["feature"], row["region"]) for row in rows})
    for model, feature, region in keys:
        selected = [
            row
            for row in rows
            if row["model"] == model
            and row["feature"] == feature
            and row["region"] == region
        ]
        summaries.append(
            {
                "model": model,
                "feature": feature,
                "region": region,
                "scan_count": len(selected),
                "mean_rmse": float(np.mean([row["rmse"] for row in selected])),
                "median_rmse": float(np.median([row["rmse"] for row in selected])),
                "mean_mae": float(np.mean([row["mae"] for row in selected])),
                "mean_predictive_nll": float(
                    np.mean([row["predictive_nll"] for row in selected])
                ),
                "mean_coverage_95": float(
                    np.mean([row["coverage_95"] for row in selected])
                ),
            }
        )
    return summaries


def evaluate_decisions(
    records,
    query: np.ndarray,
    feature_data: dict,
    prediction_payloads: dict,
) -> tuple[list[dict], list[dict]]:
    truth_mask = (
        feature_data["amplitude_error_log"].full_values
        <= route_training.BASE_THRESHOLD
    ) | (
        feature_data["phase_error_log"].full_values
        <= route_training.BASE_THRESHOLD
    )
    rows = []
    for model_name, payloads in prediction_payloads.items():
        predicted_mask = (
            payloads["amplitude_error_log"]["raw_mean"]
            <= route_training.BASE_THRESHOLD
        ) | (
            payloads["phase_error_log"]["raw_mean"]
            <= route_training.BASE_THRESHOLD
        )
        for scan_index, record in enumerate(records):
            truth = truth_mask[:, scan_index]
            predicted = predicted_mask[:, scan_index]
            truth_centroid = route_training.centroid_values(query, truth)
            predicted_centroid = route_training.centroid_values(query, predicted)
            centroid = route_training.centroid_metrics(
                truth_centroid, predicted_centroid
            )
            rows.append(
                {
                    "model": model_name,
                    "dataset_id": record.dataset_id,
                    "scan_id": record.scan_id,
                    "angle_deg": record.angle_deg,
                    **route_training.mask_scores(truth, predicted),
                    **centroid,
                    "reference_gap_present": bool(np.any(truth)),
                    "predicted_gap_present": bool(np.any(predicted)),
                    "gap_presence_agreement": bool(np.any(truth) == np.any(predicted)),
                }
            )
    summaries = []
    for model_name in sorted(prediction_payloads):
        selected = [row for row in rows if row["model"] == model_name]
        offsets = np.asarray(
            [row["centroid_offset_mm"] for row in selected], dtype=np.float64
        )
        offsets = offsets[np.isfinite(offsets)]
        summaries.append(
            {
                "model": model_name,
                "scan_count": len(selected),
                "mean_mask_f1": float(
                    np.mean([row["mask_f1"] for row in selected])
                ),
                "mean_mask_iou": float(
                    np.mean([row["mask_iou"] for row in selected])
                ),
                "mean_mask_accuracy": float(
                    np.mean([row["mask_accuracy"] for row in selected])
                ),
                "median_centroid_offset_mm": float(np.median(offsets)),
                "p90_centroid_offset_mm": float(np.quantile(offsets, 0.9)),
                "gap_presence_agreement": float(
                    np.mean([row["gap_presence_agreement"] for row in selected])
                ),
            }
        )
    return rows, summaries


def create_candidate_artifact(
    baseline: dict,
    kernels: dict,
    means: dict,
    betas: dict,
    records,
    footprint_radius_mm: float,
    distance_edges_mm: tuple[float, float],
) -> dict:
    artifact = copy.deepcopy(baseline)
    artifact["artifact_name"] = "four_direction_predictive_loss_gp_v3_candidate"
    artifact["research_status"] = (
        "all_32_seen_scan_predictive_fit_candidate_not_live_installed"
    )
    artifact["contains_fitted_posterior_weights"] = False
    artifact["gp"]["kernel_training_objective"] = (
        "balanced_off_route_full_surface_predictive_rmse"
    )
    artifact["gp"]["absolute_scale_calibration"] = (
        "conditional_predictive_gaussian_nll_after_rmse_tuning"
    )
    span = artifact["route"]["full_prediction_bounds_mm"][1] - artifact["route"][
        "full_prediction_bounds_mm"
    ][0]
    for feature in FEATURES:
        values = artifact["gp"][feature]
        kernel = kernels[feature]
        mean = means[feature]
        values.update(
            {
                "lengthscale_x_normalized": kernel["lengthscale_x"],
                "lengthscale_y_normalized": kernel["lengthscale_y"],
                "lengthscale_x_mm": kernel["lengthscale_x"] * span,
                "lengthscale_y_mm": kernel["lengthscale_y"] * span,
                "signal_std_normalized": kernel["signal_std"],
                "noise_std_normalized": kernel["noise_std"],
                "target_mean": mean["target_mean"],
                "target_std": mean["target_std"],
                "predictive_training_scan_count": len(records),
                "balanced_offroute_normalized_rmse": kernel[
                    "balanced_normalized_rmse"
                ],
                "balanced_offroute_raw_rmse": kernel["balanced_raw_rmse"],
                "lengthscale_search_boundary_reached": kernel[
                    "lengthscale_at_upper_bound"
                ],
                "signal_scale_search_boundary_reached": kernel[
                    "signal_std_at_upper_bound"
                ],
            }
        )
        values.pop("optimized_nll", None)
        values.pop("summed_marginal_likelihood_scan_count", None)
    artifact["uncertainty"].update(
        {
            "beta_amplitude": betas["amplitude_error_log"],
            "beta_phase": betas["phase_error_log"],
            "calibration": "weighted_95_percent_off_route_dense_targets_seen_scans",
            "independent_validation": False,
        }
    )
    artifact["force_prior"]["prior_strength"] = means[FEATURES[0]][
        "prior_strength"
    ]
    artifact["force_prior"]["feature_directional_slopes"] = {
        feature: means[feature]["force_directional_slope"] for feature in FEATURES
    }
    artifact["provenance"] = {
        "training_scan_count": len(records),
        "training_directions": ["+X", "-X", "+Y", "-Y"],
        "gp_context": "161 samples on each 4 mm pitch inset outer-in route",
        "supervision": "dense amplitude and phase full-scan surfaces",
        "supervision_exclusion_radius_mm": footprint_radius_mm,
        "supervision_distance_edges_mm": list(distance_edges_mm),
        "distance_weighting": "equal scan mass and equal non-empty distance-bin mass",
        "independent_validation": False,
        "live_installation": False,
        "important": (
            "The same 32 scans supplied route context and dense predictive targets. "
            "This selects a candidate kernel but does not establish performance on "
            "a new patient or contact."
        ),
    }
    return artifact


def plot_optimization(traces: list[dict], output_path: Path) -> None:
    figure, axes = plt.subplots(1, 2, figsize=(12, 4.5))
    for axis, feature in zip(axes, FEATURES):
        selected = [
            row
            for row in traces
            if row["feature"] == feature and row["model"] == "anisotropic"
        ]
        values = np.asarray([row["balanced_normalized_rmse"] for row in selected])
        axis.plot(values, color="0.75", linewidth=0.8, label="evaluated")
        axis.plot(
            np.minimum.accumulate(values),
            color="tab:blue",
            linewidth=2.0,
            label="best so far",
        )
        axis.set_title("%s GP" % FEATURE_LABELS[feature])
        axis.set_xlabel("objective evaluation")
        axis.set_ylabel("distance-balanced normalized RMSE")
        axis.grid(alpha=0.25)
        axis.legend()
    figure.suptitle("Outer-in context -> off-route full-surface predictive loss")
    figure.tight_layout()
    figure.savefig(output_path, dpi=170, bbox_inches="tight")
    plt.close(figure)


def plot_comparison(summaries: list[dict], output_path: Path) -> None:
    regions = (
        "route_footprint_le_1.5mm",
        "offroute_1.5_to_2.5mm",
        "offroute_2.5_to_4mm",
        "offroute_gt_4mm",
    )
    labels = ("<=1.5", "1.5-2.5", "2.5-4", ">4")
    models = ("route_nll_v2", "predictive_loss_v3")
    figure, axes = plt.subplots(1, 2, figsize=(12, 4.5), sharey=False)
    width = 0.35
    x = np.arange(len(regions))
    for axis, feature in zip(axes, FEATURES):
        for model_index, model in enumerate(models):
            values = []
            for region in regions:
                row = next(
                    item
                    for item in summaries
                    if item["model"] == model
                    and item["feature"] == feature
                    and item["region"] == region
                )
                values.append(row["mean_rmse"])
            axis.bar(
                x + (model_index - 0.5) * width,
                values,
                width,
                label=model.replace("_", " "),
            )
        axis.set_xticks(x, labels)
        axis.set_xlabel("distance from measured route (mm)")
        axis.set_ylabel("mean raw-feature RMSE")
        axis.set_title(FEATURE_LABELS[feature])
        axis.grid(axis="y", alpha=0.25)
        axis.legend(fontsize=8)
    figure.suptitle("Dense-surface prediction from the same sparse outer-in route")
    figure.tight_layout()
    figure.savefig(output_path, dpi=170, bbox_inches="tight")
    plt.close(figure)


def plot_representative(
    records,
    query: np.ndarray,
    shape: tuple[int, int],
    feature_data: dict,
    payloads: dict,
    output_path: Path,
) -> None:
    record_index = max(range(len(records)), key=lambda i: records[i].angle_deg)
    record = records[record_index]
    extent = (-11.0, 11.0, -11.0, 11.0)
    figure, axes = plt.subplots(2, 3, figsize=(12, 8), constrained_layout=True)
    for row, feature in enumerate(FEATURES):
        data = feature_data[feature]
        truth = data.full_values[:, record_index].reshape(shape)
        prediction = payloads[feature]["raw_mean"][:, record_index].reshape(shape)
        error = prediction - truth
        minimum = min(float(np.min(truth)), float(np.min(prediction)))
        maximum = max(float(np.max(truth)), float(np.max(prediction)))
        first = axes[row, 0].imshow(
            truth, origin="lower", extent=extent, vmin=minimum, vmax=maximum, cmap="viridis"
        )
        axes[row, 0].set_title("%s dense target" % FEATURE_LABELS[feature])
        axes[row, 1].imshow(
            prediction,
            origin="lower",
            extent=extent,
            vmin=minimum,
            vmax=maximum,
            cmap="viridis",
        )
        axes[row, 1].plot(
            records[0].route_coords[:, 0],
            records[0].route_coords[:, 1],
            color="white",
            linewidth=0.5,
            alpha=0.7,
        )
        axes[row, 1].set_title("predictive-loss GP mean")
        limit = float(np.quantile(np.abs(error), 0.98))
        third = axes[row, 2].imshow(
            error,
            origin="lower",
            extent=extent,
            vmin=-limit,
            vmax=limit,
            cmap="coolwarm",
        )
        axes[row, 2].set_title("prediction - target")
        figure.colorbar(first, ax=axes[row, :2], shrink=0.75)
        figure.colorbar(third, ax=axes[row, 2], shrink=0.75)
    for axis in axes.ravel():
        axis.set_aspect("equal")
        axis.set_xlabel("THz X (mm)")
        axis.set_ylabel("THz Y (mm)")
    figure.suptitle("Seen-scan diagnostic: %s, %d deg" % (record.dataset_id, record.angle_deg))
    figure.savefig(output_path, dpi=160)
    plt.close(figure)


def find_summary(summaries, model: str, feature: str, region: str) -> dict:
    return next(
        row
        for row in summaries
        if row["model"] == model
        and row["feature"] == feature
        and row["region"] == region
    )


def write_readmes(
    output_dir: Path,
    kernels: dict,
    means: dict,
    betas: dict,
    summaries: list[dict],
    decision_summaries: list[dict],
    records,
    footprint_radius_mm: float,
) -> None:
    parameter_lines = []
    comparison_lines = []
    for feature in FEATURES:
        kernel = kernels[feature]
        parameter_lines.append(
            "| %s | %.4f (%.2f) | %.4f (%.2f) | %.4f | %.4f | %.4f | %.4f | %.3f |"
            % (
                feature,
                kernel["lengthscale_x"],
                22.0 * kernel["lengthscale_x"],
                kernel["lengthscale_y"],
                22.0 * kernel["lengthscale_y"],
                kernel["signal_std"],
                kernel["noise_std"],
                kernel["balanced_raw_rmse"],
                kernel["isotropic_best_normalized_rmse"],
                betas[feature],
            )
        )
        old = find_summary(
            summaries, "route_nll_v2", feature, "all_offroute_gt_1.5mm"
        )
        new = find_summary(
            summaries, "predictive_loss_v3", feature, "all_offroute_gt_1.5mm"
        )
        improvement = 100.0 * (old["mean_rmse"] - new["mean_rmse"]) / old[
            "mean_rmse"
        ]
        comparison_lines.append(
            "| %s | %.4f | %.4f | %+.1f%% | %.3f | %.3f |"
            % (
                feature,
                old["mean_rmse"],
                new["mean_rmse"],
                improvement,
                old["mean_coverage_95"],
                new["mean_coverage_95"],
            )
        )
    decision_lines = []
    for model in ("route_nll_v2", "predictive_loss_v3"):
        row = next(item for item in decision_summaries if item["model"] == model)
        decision_lines.append(
            "| %s | %.3f | %.3f | %.3f | %.3f | %.3f |"
            % (
                model,
                row["mean_mask_f1"],
                row["mean_mask_iou"],
                row["median_centroid_offset_mm"],
                row["p90_centroid_offset_mm"],
                row["gap_presence_agreement"],
            )
        )
    baseline_decision = next(
        row for row in decision_summaries if row["model"] == "route_nll_v2"
    )
    candidate_decision = next(
        row for row in decision_summaries if row["model"] == "predictive_loss_v3"
    )
    boundary_features = [
        FEATURE_LABELS[feature]
        for feature in FEATURES
        if kernels[feature]["lengthscale_at_upper_bound"]
        or kernels[feature]["signal_std_at_upper_bound"]
    ]
    boundary_text = ", ".join(boundary_features) if boundary_features else "none"

    english = f"""# Predictive-Loss Dual-GP Kernel Tuning

## Immediate Conclusion

- The GP input remains the **161 measured samples on the 4 mm-pitch inset
  outer-in route**. The model is not given the full surface at inference time.
- During offline tuning, the corresponding dense full-scan amplitude and phase
  surfaces supervise prediction outside a `{footprint_radius_mm:.1f} mm` radius
  around that route. Amplitude and phase have separate Matérn-5/2 kernels.
- The objective balances every one of the **{len(records)} scans** and three
  off-route distance bands equally. This prevents dense far-field pixels or
  easy near-route pixels from dominating the fit.
- This v3 artifact is a **candidate only** and was not copied to the live client.
  The same scans supplied context and targets, so the comparison is a seen-scan
  predictive-fit diagnostic, not new-patient generalization evidence.
- Continuous off-route RMSE improves, but the original-client `-1.5` decision
  mask does not: mean F1 changes from `{baseline_decision['mean_mask_f1']:.3f}`
  to `{candidate_decision['mean_mask_f1']:.3f}`. Therefore plain predictive
  RMSE is not sufficient as the final task loss.
- Search guardrails were reached for: **{boundary_text}**. These parameters are
  constrained candidates, not unconstrained optima; the boundary behavior is
  another reason not to install v3 directly.

## Result Versus Route-Likelihood v2

| feature | v2 off-route RMSE | v3 off-route RMSE | change | v2 95% coverage | v3 95% coverage |
|---|---:|---:|---:|---:|---:|
{chr(10).join(comparison_lines)}

`off-route` means valid dense-surface points more than
`{footprint_radius_mm:.1f} mm` from a measured route point. The table averages
per-scan RMSE; the optimization itself additionally gives each distance band
equal weight.

## Original-Client Decision Check At 80 mm

Both models receive the complete 80 mm outer-in route. The final mask uses the
unchanged rule `amplitude <= -1.5 OR phase <= -1.5`.

| model | mean mask F1 | mean IoU | median centroid offset (mm) | p90 offset (mm) | gap presence agreement |
|---|---:|---:|---:|---:|---:|
{chr(10).join(decision_lines)}

The v3 kernel smooths large continuous surface errors more successfully, but
that smoothing moves enough values across the fixed decision threshold to hurt
the mask. It must not be selected from RMSE alone. A practical next objective
should retain amplitude/phase predictive RMSE while balancing targets around
the decision boundary, then select its weight on an independent scan set.

## Tuned Parameters

Coordinates are normalized by the full 22 mm field. Values in parentheses are
millimetres.

| feature | Lx norm (mm) | Ly norm (mm) | signal std | noise std | balanced raw RMSE | isotropic normalized RMSE | beta95 |
|---|---:|---:|---:|---:|---:|---:|---:|
{chr(10).join(parameter_lines)}

## Predictive-Loss Method

For feature `f` and scan `s`, the route values are the GP context:

`y_s = (f_s(X_route) - m_s(X_route)) / sigma_f`.

For candidate kernel parameters, the conditional mean on the dense query grid
is

`mu_s(X_full) = K_fr (K_rr + sigma_n^2 I)^(-1) y_s`.

The tuned objective is the square root of a weighted full-surface squared
error:

`L_RMSE = sqrt(sum_s sum_q w_sq (mu_s(q) - y_s_full(q))^2)`.

Weights sum to one, give each scan equal mass, and split each scan equally over
`1.5-2.5 mm`, `2.5-4 mm`, and `>4 mm` distance bands. Invalid interpolation
pixels and the measured spot footprint are excluded.

Posterior-mean RMSE identifies `Lx`, `Ly`, and the nugget ratio
`sigma_n/sigma_f`, but not the absolute covariance scale. After RMSE tuning,
the absolute signal/noise scale is calibrated by conditional Gaussian
predictive likelihood. `beta95` is then calibrated from weighted off-route
residual divided by latent standard deviation.

The force contribution remains a weak directional mean prior, not a covariance
input. Its strength is `{means[FEATURES[0]]['prior_strength']:.2f}` and the
client still falls back to a constant mean when force quality fails.

The lengthscale search is intentionally capped at one normalized field width
(`22 mm`) and signal standard deviation at `3.0`. A boundary hit means the
plain predictive objective prefers an even smoother/larger-scale model within
these scans; it does not prove that a larger lengthscale will generalize.

## Files

- `amplitude_phase_predictive_loss_v3_candidate.json`: loadable candidate model;
  it is not installed into the robot client.
- `tables/kernel_parameters.csv`: v3 kernel values and objective results.
- `tables/predictive_metrics.csv`: per-scan dense prediction metrics.
- `tables/predictive_summary.csv`: v2/v3 aggregate comparison.
- `tables/decision_metrics.csv`: per-scan original-client mask/centroid check.
- `tables/decision_summary.csv`: v2/v3 task-level result at 80 mm.
- `tables/optimizer_trace.csv`: all objective evaluations.
- `figures/kernel_optimization.png`: RMSE optimization progress.
- `figures/rmse_by_route_distance.png`: error versus distance from the route.
- `figures/representative_prediction.png`: one dense target/prediction/error check.

## Limitation And Next Validation

The route features were sampled retrospectively from interpolated surfaces, so
some interpolation preprocessing used measurements outside the physical route.
Excluding one spot radius reduces direct target overlap but does not turn this
into a prospective hardware test. Freeze the candidate, then evaluate it on a
new physically acquired outer-in scan and compare against that scan's withheld
dense reference before replacing v2.
"""

    chinese = f"""# 基于预测损失的双 GP Kernel 调参

## 一眼看结论

- GP 的实机输入仍然只是 **4 mm pitch 的 inset outer-in 路线上 161 个测量点**；
  预测时不会把完整 surface 输入模型。
- 离线调参时，使用同一扫描对应的完整 amplitude 和 phase surface 监督路线外预测，
  并排除路线周围 `{footprint_radius_mm:.1f} mm` 的 THz spot 半径。Amplitude 与
  phase 仍是两个独立的 Matérn-5/2 GP。
- loss 对全部 **{len(records)} 组扫描**等权，并对三档路线外距离等权，避免数量多的
  远处像素或容易预测的路线附近像素主导调参。
- v3 目前只是候选模型，**没有覆盖 live client**。训练 context 和完整目标来自同样
  的扫描，所以这里是 seen-scan predictive-fit 检查，不是新病人泛化准确率。
- 路线外连续 feature RMSE 虽然改善，但 original-client 的 `-1.5` mask 没有改善：
  mean F1 从 `{baseline_decision['mean_mask_f1']:.3f}` 变为
  `{candidate_decision['mean_mask_f1']:.3f}`。因此单独使用 predictive RMSE 还不能
  作为最终任务 loss。
- **{boundary_text}** 达到了搜索边界。因此这些参数是受约束的候选值，不是无约束
  optimum；这也是不能直接安装 v3 的另一个原因。

## 与 Route-Likelihood v2 对比

| feature | v2 路线外 RMSE | v3 路线外 RMSE | 变化 | v2 95% coverage | v3 95% coverage |
|---|---:|---:|---:|---:|---:|
{chr(10).join(comparison_lines)}

这里“路线外”指距离任一路线测量点超过 `{footprint_radius_mm:.1f} mm` 且完整
surface 插值有效的位置。表格是逐扫描 RMSE 的平均值；优化 loss 还会对三个距离档
分别等权。

## 80 mm 时的 Original-Client 决策检查

两个模型都输入完整 80 mm outer-in 路线，最终 mask 保持原规则：
`amplitude <= -1.5 OR phase <= -1.5`。

| model | mean mask F1 | mean IoU | centroid 中位 offset (mm) | p90 offset (mm) | gap presence agreement |
|---|---:|---:|---:|---:|---:|
{chr(10).join(decision_lines)}

v3 更擅长减小数值较大的连续 surface error，但这种平滑也让一部分值跨过固定阈值，
所以 mask 变差。不能只按 RMSE 选择它。下一版 objective 应继续保留 amplitude/phase
predictive RMSE，同时平衡 decision boundary 两侧的目标；权重必须由独立扫描集确定。

## 调参结果

坐标按完整 22 mm 扫描域归一化，括号内是 mm。

| feature | Lx 归一化 (mm) | Ly 归一化 (mm) | signal std | noise std | 平衡 raw RMSE | 各向同性 normalized RMSE | beta95 |
|---|---:|---:|---:|---:|---:|---:|---:|
{chr(10).join(parameter_lines)}

## Predictive Loss 原理

对于 feature `f` 和扫描 `s`，outer-in 路线数据作为 GP context：

`y_s = (f_s(X_route) - m_s(X_route)) / sigma_f`。

给定候选 kernel 参数后，在完整网格上的条件均值为：

`mu_s(X_full) = K_fr (K_rr + sigma_n^2 I)^(-1) y_s`。

优化目标是带权完整 surface 误差的平方根：

`L_RMSE = sqrt(sum_s sum_q w_sq (mu_s(q) - y_s_full(q))^2)`。

权重总和为 1；每组扫描等权；每组扫描中的 `1.5-2.5 mm`、`2.5-4 mm`、
`>4 mm` 三个距离档等权。无效插值点和已经被 spot 覆盖的区域不进入 loss。

仅靠 posterior mean RMSE 可以确定 `Lx`、`Ly` 和 nugget ratio
`sigma_n/sigma_f`，但无法唯一确定 covariance 的绝对尺度。因此 RMSE 调参后，再用
conditional Gaussian predictive likelihood 标定 signal/noise 绝对尺度；最后用路线外
误差除以 latent standard deviation 的加权 95% 分位数标定 `beta95`。

力仍然只是较弱的方向性 mean prior，不是 covariance kernel 的输入。强度为
`{means[FEATURES[0]]['prior_strength']:.2f}`；力质量不合格时 client 仍回退到常数 mean。

lengthscale 搜索上限被有意限制为一个归一化完整视野（`22 mm`），signal standard
deviation 上限为 `3.0`。达到边界只说明 plain predictive objective 在当前数据内偏好
更平滑、更大尺度的模型，并不能证明继续增大 lengthscale 可以泛化。

## 输出文件

- `amplitude_phase_predictive_loss_v3_candidate.json`：可加载的候选参数，未安装到实机。
- `tables/kernel_parameters.csv`：v3 kernel 和 objective 结果。
- `tables/predictive_metrics.csv`：逐扫描完整 surface 预测指标。
- `tables/predictive_summary.csv`：v2/v3 汇总对比。
- `tables/decision_metrics.csv`：逐扫描 original-client mask/centroid 检查。
- `tables/decision_summary.csv`：80 mm 时的 v2/v3 任务指标。
- `tables/optimizer_trace.csv`：所有调参 objective evaluation。
- `figures/kernel_optimization.png`：RMSE 优化过程。
- `figures/rmse_by_route_distance.png`：误差随距路线距离的变化。
- `figures/representative_prediction.png`：一个完整目标、预测和误差示例。

## 局限与下一步验证

当前路线 feature 是从完整插值 surface 上回采的，因此插值预处理本身可能使用了物理
路线外的原始测量。排除一个 spot 半径可以减少直接重叠，但不能把它变成前瞻性实机
验证。下一步应冻结 v3 参数，在一组全新的真实 outer-in 扫描上预测，再用该次 withheld
完整扫描作 reference；通过后才能考虑替换 v2。
"""
    (output_dir / "README.md").write_text(english)
    (output_dir / "README_ZH.md").write_text(chinese)


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--config", type=Path, default=DEFAULT_CONFIG)
    parser.add_argument("--source-result-root", type=Path, default=DEFAULT_SOURCE_ROOT)
    parser.add_argument("--baseline-artifact", type=Path, default=DEFAULT_BASELINE_ARTIFACT)
    parser.add_argument("--output-dir", type=Path, default=DEFAULT_OUTPUT)
    parser.add_argument("--optimizer-maxiter", type=int, default=100)
    parser.add_argument("--query-spacing-mm", type=float, default=0.5)
    parser.add_argument(
        "--footprint-radius-mm", type=float, default=DEFAULT_FOOTPRINT_RADIUS_MM
    )
    args = parser.parse_args()

    manifest = route_training.load_manifest(args.config)
    records = route_training.load_records(manifest, args.source_result_root)
    baseline_artifact = load_baseline_artifact(args.baseline_artifact)
    output_dir = args.output_dir.resolve()
    table_dir = output_dir / "tables"
    figure_dir = output_dir / "figures"
    table_dir.mkdir(parents=True, exist_ok=True)
    figure_dir.mkdir(parents=True, exist_ok=True)
    bounds = tuple(
        float(value) for value in manifest["route"]["full_prediction_bounds_mm"]
    )
    x_axis, y_axis, query, shape = route_training.query_grid(
        bounds, args.query_spacing_mm
    )
    prior_strength = float(baseline_artifact["force_prior"]["prior_strength"])
    mean_parameters = {}
    baseline_kernels = {}
    baseline_means = {}
    for feature in FEATURES:
        baseline_kernel, baseline_mean = artifact_parameters(
            baseline_artifact, feature
        )
        baseline_kernels[feature] = baseline_kernel
        baseline_means[feature] = baseline_mean
        mean_parameters[feature] = fit_mean_parameters(
            records,
            feature,
            prior_strength,
            baseline_mean["force_directional_slope"],
        )

    print(
        "Loaded %d scans; route=%d points/%.1f mm; dense query=%dx%d"
        % (
            len(records),
            len(records[0].route_coords),
            records[0].cumulative_distance[-1],
            shape[1],
            shape[0],
        )
    )
    feature_data = {
        feature: prepare_feature_data(
            records,
            feature,
            mean_parameters[feature],
            query,
            bounds,
            args.footprint_radius_mm,
            DEFAULT_DISTANCE_EDGES_MM,
        )
        for feature in FEATURES
    }

    kernels = {}
    traces = []
    for feature in FEATURES:
        print("Tuning %s with off-route predictive RMSE..." % feature)
        kernel, feature_trace = tune_predictive_kernel(
            feature_data[feature],
            args.optimizer_maxiter,
            baseline_kernels[feature],
        )
        kernels[feature] = kernel
        traces.extend(feature_trace)
        print(
            "  Lx=%.2f mm Ly=%.2f mm signal=%.4f noise=%.4f raw RMSE=%.4f"
            % (
                22.0 * kernel["lengthscale_x"],
                22.0 * kernel["lengthscale_y"],
                kernel["signal_std"],
                kernel["noise_std"],
                kernel["balanced_raw_rmse"],
            )
        )

    betas = {
        feature: calibrate_beta(feature_data[feature], kernels[feature])
        for feature in FEATURES
    }
    metric_rows = []
    prediction_payloads = {
        "route_nll_v2": {},
        "predictive_loss_v3": {},
    }
    for feature in FEATURES:
        baseline_data = prepare_feature_data(
            records,
            feature,
            baseline_means[feature],
            query,
            bounds,
            args.footprint_radius_mm,
            DEFAULT_DISTANCE_EDGES_MM,
        )
        baseline_rows, baseline_payload = evaluate_predictions(
            "route_nll_v2",
            records,
            baseline_data,
            baseline_kernels[feature],
        )
        candidate_rows, candidate_payload = evaluate_predictions(
            "predictive_loss_v3",
            records,
            feature_data[feature],
            kernels[feature],
        )
        metric_rows.extend(baseline_rows)
        metric_rows.extend(candidate_rows)
        prediction_payloads["route_nll_v2"][feature] = baseline_payload
        prediction_payloads["predictive_loss_v3"][feature] = candidate_payload
    summaries = summarize_metrics(metric_rows)
    decision_rows, decision_summaries = evaluate_decisions(
        records,
        query,
        feature_data,
        prediction_payloads,
    )

    kernel_rows = []
    for feature in FEATURES:
        row = dict(kernels[feature])
        row["lengthscale_x_mm"] = 22.0 * row["lengthscale_x"]
        row["lengthscale_y_mm"] = 22.0 * row["lengthscale_y"]
        row["beta_95"] = betas[feature]
        kernel_rows.append(row)
    write_csv(table_dir / "kernel_parameters.csv", kernel_rows)
    write_csv(table_dir / "optimizer_trace.csv", traces)
    write_csv(table_dir / "predictive_metrics.csv", metric_rows)
    write_csv(table_dir / "predictive_summary.csv", summaries)
    write_csv(table_dir / "decision_metrics.csv", decision_rows)
    write_csv(table_dir / "decision_summary.csv", decision_summaries)

    artifact = create_candidate_artifact(
        baseline_artifact,
        kernels,
        mean_parameters,
        betas,
        records,
        args.footprint_radius_mm,
        DEFAULT_DISTANCE_EDGES_MM,
    )
    artifact_path = output_dir / "amplitude_phase_predictive_loss_v3_candidate.json"
    artifact_path.write_text(json.dumps(artifact, indent=2) + "\n")
    AmplitudePhaseModelConfig.load(artifact_path)

    plot_optimization(traces, figure_dir / "kernel_optimization.png")
    plot_comparison(summaries, figure_dir / "rmse_by_route_distance.png")
    plot_representative(
        records,
        query,
        shape,
        feature_data,
        prediction_payloads["predictive_loss_v3"],
        figure_dir / "representative_prediction.png",
    )
    write_readmes(
        output_dir,
        kernels,
        mean_parameters,
        betas,
        summaries,
        decision_summaries,
        records,
        args.footprint_radius_mm,
    )
    metadata = {
        "config": str(args.config.resolve()),
        "source_result_root": str(args.source_result_root.resolve()),
        "baseline_artifact": str(args.baseline_artifact.resolve()),
        "output_dir": str(output_dir),
        "scan_count": len(records),
        "route_point_count": len(records[0].route_coords),
        "query_shape": list(shape),
        "query_x_axis": x_axis.tolist(),
        "query_y_axis": y_axis.tolist(),
        "footprint_radius_mm": args.footprint_radius_mm,
        "distance_edges_mm": list(DEFAULT_DISTANCE_EDGES_MM),
        "validation_status": "seen_scan_predictive_fit_not_generalization",
        "live_model_changed": False,
    }
    (output_dir / "run_metadata.json").write_text(
        json.dumps(metadata, indent=2) + "\n"
    )
    print("Candidate artifact and results written to %s" % output_dir)
    print("Live client artifact was not changed.")


if __name__ == "__main__":
    main()
