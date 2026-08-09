#!/usr/bin/env python3
"""Tune deployable amplitude/phase GPs on four directional table scans.

All scans are used for hyperparameter fitting, as requested.  Replays on these
same scans are sanity checks and must not be reported as generalization tests.
The force signal supplies a directional mean function; it is not an input to
the Matérn covariance kernel.  Kernel likelihoods use only samples along the
inset outer-in deployment route.
"""

from __future__ import annotations

import argparse
import csv
from dataclasses import dataclass
import json
import math
from pathlib import Path
import shutil
import sys

import matplotlib

matplotlib.use("Agg")
import matplotlib.pyplot as plt
import numpy as np
from scipy.interpolate import RegularGridInterpolator
from scipy.linalg import cho_factor, cho_solve, solve_triangular
from scipy.optimize import minimize
from scipy.special import ndtr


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

from amplitude_phase_model import (  # noqa: E402
    AmplitudePhaseModelConfig,
    directional_probability,
    largest_cluster,
)


FEATURES = ("amplitude_error_log", "phase_error_log")
FEATURE_LABELS = {
    "amplitude_error_log": "Amplitude",
    "phase_error_log": "Phase",
}
DEFAULT_CONFIG = (
    PROJECT_ROOT
    / "hospital_airgap_gp"
    / "configs"
    / "four_direction_force_gp_v2.json"
)
DEFAULT_OUTPUT = (
    PROJECT_ROOT
    / "hospital_airgap_gp"
    / "results"
    / "four_direction_force_gp_v2"
    / "training"
)
DEFAULT_DEPLOYMENT_ARTIFACT = LIVE_DIR / "amplitude_phase_force_prior_v2.json"
BASE_THRESHOLD = -1.5
JITTER = 1e-6
DEPLOYMENT_FORCE_PRIOR_STRENGTH = 0.1
CHECKPOINTS_MM = (20.0, 40.0, 60.0, 80.0)
REPLAY_MODES = ("thz_only", "runtime_force", "aligned_force")
KERNEL_BOUNDS = {
    "lengthscale": (0.03, 1.0),
    "signal_std": (0.10, 3.0),
    "noise_std": (0.01, 0.80),
}


@dataclass
class ScanRecord:
    dataset_id: str
    scan_directory: str
    rotation_axis: str
    expected_direction: np.ndarray
    angle_deg: int
    route_path: Path
    surface_path: Path
    route_coords: np.ndarray
    cumulative_distance: np.ndarray
    amplitude_route: np.ndarray
    phase_route: np.ndarray
    force_direction: np.ndarray
    force_profile: np.ndarray
    force_quality_eligible: bool
    force_physical_alignment: float
    force_training_eligible: bool
    reader_mode: str
    x_axis: np.ndarray
    y_axis: np.ndarray
    amplitude_surface: np.ndarray
    phase_surface: np.ndarray

    @property
    def scan_id(self) -> str:
        return self.route_path.name.replace("_route_only.npz", "")

    def route_values(self, feature: str) -> np.ndarray:
        if feature == "amplitude_error_log":
            return self.amplitude_route
        if feature == "phase_error_log":
            return self.phase_route
        raise KeyError(feature)


def scalar(data, key):
    return np.asarray(data[key]).item()


def load_manifest(path: Path) -> dict:
    with Path(path).open() as stream:
        manifest = json.load(stream)
    if not manifest.get("datasets"):
        raise ValueError("manifest contains no datasets")
    return manifest


def load_records(manifest: dict, result_root: Path) -> list[ScanRecord]:
    records = []
    reference_route = None
    for dataset in manifest["datasets"]:
        route_dir = (
            result_root
            / "preparation"
            / dataset["id"]
            / "force_route"
            / "route_only_inputs"
        )
        paths = sorted(route_dir.glob("*_route_only.npz"))
        if not paths:
            raise FileNotFoundError("no route inputs in %s" % route_dir)
        expected = np.asarray(
            dataset["expected_gap_direction_thz"], dtype=np.float64
        )
        for path in paths:
            with np.load(path, allow_pickle=False) as route:
                coords = np.asarray(route["thz_route_coords"], dtype=np.float64)
                surface_path = Path(str(scalar(route, "source_surface_file")))
                record_values = {
                    "angle_deg": int(scalar(route, "angle_deg")),
                    "route_coords": coords,
                    "cumulative_distance": np.asarray(
                        route["cumulative_distance_mm"], dtype=np.float64
                    ),
                    "amplitude_route": np.asarray(
                        route["amplitude_error_log"], dtype=np.float64
                    ),
                    "phase_route": np.asarray(
                        route["phase_error_log"], dtype=np.float64
                    ),
                    "force_direction": np.asarray(
                        route["force_gap_direction_thz_xy"], dtype=np.float64
                    ),
                    "force_profile": np.asarray(
                        route["force_relative_gap_profile"], dtype=np.float64
                    ),
                    "force_quality_eligible": bool(
                        scalar(route, "force_quality_eligible")
                    ),
                    "force_physical_alignment": float(
                        scalar(route, "force_physical_alignment")
                    ),
                    "force_training_eligible": bool(
                        scalar(route, "force_prior_training_eligible")
                    ),
                    "reader_mode": str(scalar(route, "force_reader_mode")),
                }
            with np.load(surface_path, allow_pickle=False) as surface:
                x_axis = np.asarray(surface["x_axis"], dtype=np.float64)
                y_axis = np.asarray(surface["y_axis"], dtype=np.float64)
                amplitude_surface = np.asarray(
                    surface["amplitude_error_log"], dtype=np.float64
                )
                phase_surface = np.asarray(
                    surface["phase_error_log"], dtype=np.float64
                )
            arrays = (
                coords,
                record_values["cumulative_distance"],
                record_values["amplitude_route"],
                record_values["phase_route"],
                record_values["force_profile"],
                amplitude_surface,
                phase_surface,
            )
            if not all(np.all(np.isfinite(values)) for values in arrays):
                raise ValueError("non-finite values in %s" % path)
            if reference_route is None:
                reference_route = coords
            elif coords.shape != reference_route.shape or not np.allclose(
                coords, reference_route, atol=1e-9
            ):
                raise ValueError("route geometry differs in %s" % path)
            records.append(
                ScanRecord(
                    dataset_id=dataset["id"],
                    scan_directory=dataset["scan_directory"],
                    rotation_axis=dataset["rotation_axis_robot_thz"],
                    expected_direction=expected,
                    route_path=path,
                    surface_path=surface_path,
                    x_axis=x_axis,
                    y_axis=y_axis,
                    amplitude_surface=amplitude_surface,
                    phase_surface=phase_surface,
                    **record_values,
                )
            )
    records.sort(key=lambda item: (item.dataset_id, item.angle_deg, item.scan_id))
    if len(records) != 32:
        raise RuntimeError("expected 32 scans, found %d" % len(records))
    return records


def fit_force_mean(records: list[ScanRecord], feature: str) -> dict:
    def pooled_slope(selected):
        numerator = 0.0
        denominator = 0.0
        for record in selected:
            profile = record.force_profile
            values = record.route_values(feature)
            centered_profile = profile - np.mean(profile)
            centered_values = values - np.mean(values)
            numerator += float(centered_profile @ centered_values)
            denominator += float(centered_profile @ centered_profile)
        if denominator <= 1e-12:
            raise RuntimeError("force profiles have no directional variation")
        return numerator / denominator

    runtime_eligible = [
        record for record in records if record.force_quality_eligible
    ]
    physically_aligned = [
        record for record in records if record.force_training_eligible
    ]
    if not runtime_eligible or not physically_aligned:
        raise RuntimeError("no eligible force records")
    # The deployable slope must use only information available online. Known
    # experimental direction is retained as a diagnostic, never as a runtime
    # selector.
    slope = pooled_slope(runtime_eligible)
    aligned_diagnostic_slope = pooled_slope(physically_aligned)

    adjusted = []
    for record in records:
        contribution = np.zeros_like(record.force_profile)
        if record.force_quality_eligible:
            contribution = (
                DEPLOYMENT_FORCE_PRIOR_STRENGTH
                * slope
                * (record.force_profile - 0.5)
            )
        adjusted.append(record.route_values(feature) - contribution)
    target_mean = float(np.mean(np.concatenate(adjusted)))

    residual_columns = []
    for record in records:
        mean = np.full(len(record.route_coords), target_mean)
        if record.force_quality_eligible:
            mean += (
                DEPLOYMENT_FORCE_PRIOR_STRENGTH
                * slope
                * (record.force_profile - 0.5)
            )
        residual_columns.append(record.route_values(feature) - mean)
    residual_physical = np.column_stack(residual_columns)
    target_std = float(np.std(residual_physical))
    if target_std < 1e-8:
        raise RuntimeError("%s residual scale is zero" % feature)
    return {
        "feature": feature,
        "target_mean": target_mean,
        "target_std": target_std,
        "force_directional_slope": float(slope),
        "prior_strength": DEPLOYMENT_FORCE_PRIOR_STRENGTH,
        "eligible_scan_count": len(runtime_eligible),
        "eligible_scan_ids": [record.scan_id for record in runtime_eligible],
        "physically_aligned_diagnostic_scan_count": len(physically_aligned),
        "physically_aligned_diagnostic_slope": float(aligned_diagnostic_slope),
        "residual_targets": residual_physical / target_std,
    }


def normalize_coordinates(coords: np.ndarray, bounds: tuple[float, ...]) -> np.ndarray:
    xmin, xmax, ymin, ymax = bounds
    minimum = np.asarray([xmin, ymin], dtype=np.float64)
    span = np.asarray([xmax - xmin, ymax - ymin], dtype=np.float64)
    return (np.asarray(coords, dtype=np.float64) - minimum) / span


def matern52(
    first: np.ndarray,
    second: np.ndarray,
    lengthscale_x: float,
    lengthscale_y: float,
    signal_std: float,
) -> np.ndarray:
    dx = (first[:, None, 0] - second[None, :, 0]) / lengthscale_x
    dy = (first[:, None, 1] - second[None, :, 1]) / lengthscale_y
    z = math.sqrt(5.0) * np.sqrt(dx * dx + dy * dy)
    return signal_std**2 * (1.0 + z + z * z / 3.0) * np.exp(-z)


def shared_nll(parameters, coords, targets) -> float:
    lx, ly, signal_std, noise_std = parameters
    covariance = matern52(coords, coords, lx, ly, signal_std)
    covariance.flat[:: len(coords) + 1] += noise_std**2 + JITTER
    try:
        factor = cho_factor(covariance, lower=True, check_finite=False)
    except np.linalg.LinAlgError:
        return 1e15
    alpha = cho_solve(factor, targets, check_finite=False)
    log_determinant = 2.0 * float(np.sum(np.log(np.diag(factor[0]))))
    scan_count = targets.shape[1]
    return float(
        0.5 * np.sum(targets * alpha)
        + 0.5 * scan_count * log_determinant
        + 0.5 * len(coords) * scan_count * math.log(2.0 * math.pi)
    )


def tune_kernel(
    feature: str,
    coords: np.ndarray,
    targets: np.ndarray,
    maxiter: int,
) -> tuple[dict, list[dict]]:
    target_count = int(targets.size)
    anisotropic_starts = (
        (0.25, 0.25, 1.0, 0.15),
        (0.10, 0.35, 1.0, 0.25),
        (0.35, 0.10, 1.0, 0.25),
        (0.55, 0.55, 1.5, 0.30),
    )
    bounds = [
        tuple(np.log(KERNEL_BOUNDS["lengthscale"])),
        tuple(np.log(KERNEL_BOUNDS["lengthscale"])),
        tuple(np.log(KERNEL_BOUNDS["signal_std"])),
        tuple(np.log(KERNEL_BOUNDS["noise_std"])),
    ]
    trace = []
    results = []
    for restart, start in enumerate(anisotropic_starts):
        evaluation = 0

        def objective(log_parameters):
            nonlocal evaluation
            parameters = np.exp(log_parameters)
            value = shared_nll(parameters, coords, targets)
            trace.append(
                {
                    "feature": feature,
                    "model": "anisotropic",
                    "restart": restart,
                    "evaluation": evaluation,
                    "global_evaluation": len(trace),
                    "nll": value,
                    "nll_per_target": value / target_count,
                    "lengthscale_x": parameters[0],
                    "lengthscale_y": parameters[1],
                    "signal_std": parameters[2],
                    "noise_std": parameters[3],
                }
            )
            evaluation += 1
            return value

        results.append(
            minimize(
                objective,
                np.log(np.asarray(start, dtype=np.float64)),
                method="L-BFGS-B",
                bounds=bounds,
                options={"maxiter": int(maxiter)},
            )
        )
    finite = [result for result in results if np.isfinite(result.fun)]
    if not finite:
        raise RuntimeError("kernel optimization failed for %s" % feature)
    best = min(finite, key=lambda result: result.fun)
    parameters = np.exp(best.x)

    isotropic_trace = []
    isotropic_results = []
    isotropic_bounds = [
        tuple(np.log(KERNEL_BOUNDS["lengthscale"])),
        tuple(np.log(KERNEL_BOUNDS["signal_std"])),
        tuple(np.log(KERNEL_BOUNDS["noise_std"])),
    ]
    for restart, start in enumerate(((0.25, 1.0, 0.15), (0.1, 1.0, 0.3))):
        evaluation = 0

        def isotropic_objective(log_parameters):
            nonlocal evaluation
            lengthscale, signal_std, noise_std = np.exp(log_parameters)
            values = np.asarray(
                [lengthscale, lengthscale, signal_std, noise_std]
            )
            value = shared_nll(values, coords, targets)
            isotropic_trace.append(
                {
                    "feature": feature,
                    "model": "isotropic_comparison",
                    "restart": restart,
                    "evaluation": evaluation,
                    "global_evaluation": len(isotropic_trace),
                    "nll": value,
                    "nll_per_target": value / target_count,
                    "lengthscale_x": lengthscale,
                    "lengthscale_y": lengthscale,
                    "signal_std": signal_std,
                    "noise_std": noise_std,
                }
            )
            evaluation += 1
            return value

        isotropic_results.append(
            minimize(
                isotropic_objective,
                np.log(np.asarray(start, dtype=np.float64)),
                method="L-BFGS-B",
                bounds=isotropic_bounds,
                options={"maxiter": int(maxiter)},
            )
        )
    isotropic_best = min(
        (result for result in isotropic_results if np.isfinite(result.fun)),
        key=lambda result: result.fun,
    )
    trace.extend(isotropic_trace)
    return (
        {
            "feature": feature,
            "lengthscale_x": float(parameters[0]),
            "lengthscale_y": float(parameters[1]),
            "signal_std": float(parameters[2]),
            "noise_std": float(parameters[3]),
            "kernel": "anisotropic_matern_5_2",
            "optimizer_success": bool(best.success),
            "optimizer_message": str(best.message),
            "optimizer_evaluations": int(sum(result.nfev for result in results)),
            "optimized_nll": float(best.fun),
            "optimized_nll_per_target": float(best.fun / target_count),
            "isotropic_best_nll": float(isotropic_best.fun),
            "isotropic_best_nll_per_target": float(
                isotropic_best.fun / target_count
            ),
            "anisotropic_nll_improvement": float(isotropic_best.fun - best.fun),
            "anisotropic_nll_improvement_per_target": float(
                (isotropic_best.fun - best.fun) / target_count
            ),
            "training_target_count": target_count,
        },
        trace,
    )


def query_grid(bounds: tuple[float, ...], spacing: float):
    xmin, xmax, ymin, ymax = bounds
    x_count = int(round((xmax - xmin) / spacing)) + 1
    y_count = int(round((ymax - ymin) / spacing)) + 1
    x_axis = np.linspace(xmin, xmax, x_count)
    y_axis = np.linspace(ymin, ymax, y_count)
    xx, yy = np.meshgrid(x_axis, y_axis)
    return x_axis, y_axis, np.column_stack([xx.ravel(), yy.ravel()]), xx.shape


def interpolate_surface(record: ScanRecord, query: np.ndarray, feature: str):
    values = (
        record.amplitude_surface
        if feature == "amplitude_error_log"
        else record.phase_surface
    )
    interpolator = RegularGridInterpolator(
        (record.y_axis, record.x_axis),
        values,
        method="linear",
        bounds_error=False,
        fill_value=None,
    )
    return np.asarray(interpolator(query[:, [1, 0]]), dtype=np.float64)


def force_active(record: ScanRecord, mode: str) -> bool:
    if mode == "thz_only":
        return False
    if mode == "runtime_force":
        return record.force_quality_eligible
    if mode == "aligned_force":
        return record.force_training_eligible
    raise KeyError(mode)


def prior_mean(
    record: ScanRecord,
    coords: np.ndarray,
    mean_parameters: dict,
    bounds: tuple[float, ...],
    mode: str,
) -> np.ndarray:
    mean = np.full(len(coords), mean_parameters["target_mean"], dtype=np.float64)
    if force_active(record, mode):
        profile = directional_probability(
            coords,
            tuple(record.force_direction),
            bounds,
            profile_power=1.0,
        )
        mean += (
            mean_parameters.get("prior_strength", 1.0)
            * mean_parameters["force_directional_slope"]
            * (profile - 0.5)
        )
    return mean


def kernel_basis(
    observed: np.ndarray,
    query: np.ndarray,
    parameters: dict,
    bounds: tuple[float, ...],
) -> dict:
    train = normalize_coordinates(observed, bounds)
    target = normalize_coordinates(query, bounds)
    covariance = matern52(
        train,
        train,
        parameters["lengthscale_x"],
        parameters["lengthscale_y"],
        parameters["signal_std"],
    )
    covariance.flat[:: len(train) + 1] += parameters["noise_std"] ** 2 + JITTER
    lower = np.linalg.cholesky(covariance)
    query_train = matern52(
        target,
        train,
        parameters["lengthscale_x"],
        parameters["lengthscale_y"],
        parameters["signal_std"],
    )
    projected = solve_triangular(lower, query_train.T, lower=True, check_finite=False)
    latent_variance = np.maximum(
        parameters["signal_std"] ** 2 - np.sum(projected * projected, axis=0),
        0.0,
    )
    return {
        "lower": lower,
        "query_train": query_train,
        "latent_std_normalized": np.sqrt(latent_variance),
    }


def predict_feature(
    record: ScanRecord,
    observed_coords: np.ndarray,
    observed_values: np.ndarray,
    query: np.ndarray,
    kernel_parameters: dict,
    mean_parameters: dict,
    basis: dict,
    bounds: tuple[float, ...],
    mode: str,
) -> dict:
    observed_prior = prior_mean(record, observed_coords, mean_parameters, bounds, mode)
    query_prior = prior_mean(record, query, mean_parameters, bounds, mode)
    residual = (observed_values - observed_prior) / mean_parameters["target_std"]
    alpha = solve_triangular(
        basis["lower"].T,
        solve_triangular(
            basis["lower"], residual, lower=True, check_finite=False
        ),
        lower=False,
        check_finite=False,
    )
    mean = query_prior + mean_parameters["target_std"] * (
        basis["query_train"] @ alpha
    )
    latent_std = (
        mean_parameters["target_std"] * basis["latent_std_normalized"]
    )
    predictive_std = mean_parameters["target_std"] * np.sqrt(
        basis["latent_std_normalized"] ** 2
        + kernel_parameters["noise_std"] ** 2
    )
    return {
        "mean": mean,
        "latent_std": latent_std,
        "predictive_std": predictive_std,
        "prior_mean": query_prior,
    }


def mask_scores(reference: np.ndarray, predicted: np.ndarray) -> dict:
    reference = np.asarray(reference, dtype=bool)
    predicted = np.asarray(predicted, dtype=bool)
    intersection = int(np.sum(reference & predicted))
    union = int(np.sum(reference | predicted))
    reference_count = int(np.sum(reference))
    predicted_count = int(np.sum(predicted))
    precision = (
        1.0
        if reference_count == 0 and predicted_count == 0
        else intersection / predicted_count if predicted_count else 0.0
    )
    recall = (
        1.0
        if reference_count == 0 and predicted_count == 0
        else intersection / reference_count if reference_count else 0.0
    )
    f1 = 2.0 * precision * recall / (precision + recall) if precision + recall else 0.0
    return {
        "mask_iou": 1.0 if union == 0 else intersection / union,
        "mask_accuracy": float(np.mean(reference == predicted)),
        "mask_precision": precision,
        "mask_recall": recall,
        "mask_f1": f1,
    }


def centroid_values(coords: np.ndarray, mask: np.ndarray):
    centroid, _ = largest_cluster(coords, mask)
    return centroid


def centroid_metrics(reference, predicted) -> dict:
    if reference is None or predicted is None:
        return {
            "centroid_dx_mm": float("nan"),
            "centroid_dy_mm": float("nan"),
            "centroid_offset_mm": float("nan"),
        }
    delta = np.asarray(predicted) - np.asarray(reference)
    return {
        "centroid_dx_mm": float(delta[0]),
        "centroid_dy_mm": float(delta[1]),
        "centroid_offset_mm": float(np.linalg.norm(delta)),
    }


def evaluate_replays(
    records: list[ScanRecord],
    kernel_parameters: dict,
    mean_parameters: dict,
    bounds: tuple[float, ...],
    query_spacing: float,
):
    x_axis, y_axis, query, shape = query_grid(bounds, query_spacing)
    predictions = {}
    truths = {}
    for record_index, record in enumerate(records, start=1):
        true_amplitude = interpolate_surface(
            record, query, "amplitude_error_log"
        )
        true_phase = interpolate_surface(record, query, "phase_error_log")
        true_mask = (true_amplitude <= BASE_THRESHOLD) | (
            true_phase <= BASE_THRESHOLD
        )
        true_centroid = centroid_values(query, true_mask)
        truths[record.scan_id] = {
            "amplitude": true_amplitude,
            "phase": true_phase,
            "mask": true_mask,
            "centroid": true_centroid,
        }
        for budget in CHECKPOINTS_MM:
            indices = np.flatnonzero(record.cumulative_distance <= budget + 1e-9)
            if len(indices) < 2:
                indices = np.arange(min(2, len(record.route_coords)))
            observed = record.route_coords[indices]
            bases = {
                feature: kernel_basis(
                    observed, query, kernel_parameters[feature], bounds
                )
                for feature in FEATURES
            }
            for mode in REPLAY_MODES:
                amplitude = predict_feature(
                    record,
                    observed,
                    record.amplitude_route[indices],
                    query,
                    kernel_parameters["amplitude_error_log"],
                    mean_parameters["amplitude_error_log"],
                    bases["amplitude_error_log"],
                    bounds,
                    mode,
                )
                phase = predict_feature(
                    record,
                    observed,
                    record.phase_route[indices],
                    query,
                    kernel_parameters["phase_error_log"],
                    mean_parameters["phase_error_log"],
                    bases["phase_error_log"],
                    bounds,
                    mode,
                )
                predictions[(record.scan_id, budget, mode)] = {
                    "amplitude": amplitude,
                    "phase": phase,
                    "observed_count": len(indices),
                }
        print(
            "[replay %02d/%02d] %s %d deg"
            % (record_index, len(records), record.dataset_id, record.angle_deg)
        )
    return x_axis, y_axis, query, shape, truths, predictions


def calibrate_betas(records, truths, predictions, target_coverage=0.95):
    ratios = {feature: [] for feature in FEATURES}
    for record in records:
        truth = truths[record.scan_id]
        for budget in CHECKPOINTS_MM:
            prediction = predictions[(record.scan_id, budget, "runtime_force")]
            for feature, truth_key in (
                ("amplitude_error_log", "amplitude"),
                ("phase_error_log", "phase"),
            ):
                posterior = (
                    prediction["amplitude"]
                    if feature == "amplitude_error_log"
                    else prediction["phase"]
                )
                denominator = np.maximum(posterior["latent_std"], 1e-8)
                ratios[feature].append(
                    np.abs(truth[truth_key] - posterior["mean"]) / denominator
                )
    return {
        feature: float(np.quantile(np.concatenate(values), target_coverage))
        for feature, values in ratios.items()
    }


def replay_metrics(records, query, truths, predictions, betas):
    rows = []
    for record in records:
        truth = truths[record.scan_id]
        for budget in CHECKPOINTS_MM:
            for mode in REPLAY_MODES:
                prediction = predictions[(record.scan_id, budget, mode)]
                amplitude = prediction["amplitude"]
                phase = prediction["phase"]
                predicted_mask = (amplitude["mean"] <= BASE_THRESHOLD) | (
                    phase["mean"] <= BASE_THRESHOLD
                )
                predicted_centroid = centroid_values(query, predicted_mask)
                amplitude_lower = amplitude["mean"] - betas[
                    "amplitude_error_log"
                ] * amplitude["latent_std"]
                amplitude_upper = amplitude["mean"] + betas[
                    "amplitude_error_log"
                ] * amplitude["latent_std"]
                phase_lower = phase["mean"] - betas[
                    "phase_error_log"
                ] * phase["latent_std"]
                phase_upper = phase["mean"] + betas[
                    "phase_error_log"
                ] * phase["latent_std"]
                definite_air = (amplitude_upper <= BASE_THRESHOLD) | (
                    phase_upper <= BASE_THRESHOLD
                )
                definite_good = (amplitude_lower > BASE_THRESHOLD) & (
                    phase_lower > BASE_THRESHOLD
                )
                uncertain = ~(definite_air | definite_good)
                certain_wrong = (definite_air & ~truth["mask"]) | (
                    definite_good & truth["mask"]
                )
                row = {
                    "dataset_id": record.dataset_id,
                    "scan_id": record.scan_id,
                    "angle_deg": record.angle_deg,
                    "expected_gap_x_thz": record.expected_direction[0],
                    "expected_gap_y_thz": record.expected_direction[1],
                    "force_gap_x_thz": record.force_direction[0],
                    "force_gap_y_thz": record.force_direction[1],
                    "force_quality_eligible": record.force_quality_eligible,
                    "force_physical_alignment": record.force_physical_alignment,
                    "force_training_eligible": record.force_training_eligible,
                    "reader_mode": record.reader_mode,
                    "mode": mode,
                    "distance_mm": budget,
                    "distance_fraction": budget / CHECKPOINTS_MM[-1],
                    "observed_count": prediction["observed_count"],
                    "amplitude_rmse": float(
                        np.sqrt(
                            np.mean(
                                (amplitude["mean"] - truth["amplitude"]) ** 2
                            )
                        )
                    ),
                    "phase_rmse": float(
                        np.sqrt(
                            np.mean((phase["mean"] - truth["phase"]) ** 2)
                        )
                    ),
                    "uncertain_fraction": float(np.mean(uncertain)),
                    "certain_wrong_fraction": float(np.mean(certain_wrong)),
                    "amplitude_interval_coverage": float(
                        np.mean(
                            (truth["amplitude"] >= amplitude_lower)
                            & (truth["amplitude"] <= amplitude_upper)
                        )
                    ),
                    "phase_interval_coverage": float(
                        np.mean(
                            (truth["phase"] >= phase_lower)
                            & (truth["phase"] <= phase_upper)
                        )
                    ),
                    "reference_air_fraction": float(np.mean(truth["mask"])),
                    "predicted_air_fraction": float(np.mean(predicted_mask)),
                    "gap_presence_agreement": bool(
                        np.any(truth["mask"]) == np.any(predicted_mask)
                    ),
                    **mask_scores(truth["mask"], predicted_mask),
                    **centroid_metrics(truth["centroid"], predicted_centroid),
                }
                rows.append(row)
    return rows


def finite_mean(values):
    array = np.asarray(values, dtype=np.float64)
    array = array[np.isfinite(array)]
    return float(np.mean(array)) if len(array) else float("nan")


def finite_median(values):
    array = np.asarray(values, dtype=np.float64)
    array = array[np.isfinite(array)]
    return float(np.median(array)) if len(array) else float("nan")


def finite_quantile(values, q):
    array = np.asarray(values, dtype=np.float64)
    array = array[np.isfinite(array)]
    return float(np.quantile(array, q)) if len(array) else float("nan")


def summarize_metrics(rows):
    summaries = []
    for mode in REPLAY_MODES:
        for budget in CHECKPOINTS_MM:
            selected = [
                row
                for row in rows
                if row["mode"] == mode and row["distance_mm"] == budget
            ]
            summaries.append(
                {
                    "mode": mode,
                    "distance_mm": budget,
                    "scan_count": len(selected),
                    "mean_mask_iou": finite_mean(
                        [row["mask_iou"] for row in selected]
                    ),
                    "mean_mask_f1": finite_mean(
                        [row["mask_f1"] for row in selected]
                    ),
                    "mean_mask_accuracy": finite_mean(
                        [row["mask_accuracy"] for row in selected]
                    ),
                    "mean_amplitude_rmse": finite_mean(
                        [row["amplitude_rmse"] for row in selected]
                    ),
                    "mean_phase_rmse": finite_mean(
                        [row["phase_rmse"] for row in selected]
                    ),
                    "median_centroid_offset_mm": finite_median(
                        [row["centroid_offset_mm"] for row in selected]
                    ),
                    "p90_centroid_offset_mm": finite_quantile(
                        [row["centroid_offset_mm"] for row in selected], 0.9
                    ),
                    "mean_uncertain_fraction": finite_mean(
                        [row["uncertain_fraction"] for row in selected]
                    ),
                    "mean_certain_wrong_fraction": finite_mean(
                        [row["certain_wrong_fraction"] for row in selected]
                    ),
                    "gap_presence_agreement": finite_mean(
                        [float(row["gap_presence_agreement"]) for row in selected]
                    ),
                    "amplitude_interval_coverage": finite_mean(
                        [row["amplitude_interval_coverage"] for row in selected]
                    ),
                    "phase_interval_coverage": finite_mean(
                        [row["phase_interval_coverage"] for row in selected]
                    ),
                }
            )
    return summaries


def summarize_by_direction(rows):
    summaries = []
    dataset_ids = sorted({row["dataset_id"] for row in rows})
    for dataset_id in dataset_ids:
        for mode in REPLAY_MODES:
            for budget in CHECKPOINTS_MM:
                selected = [
                    row
                    for row in rows
                    if row["dataset_id"] == dataset_id
                    and row["mode"] == mode
                    and row["distance_mm"] == budget
                ]
                summaries.append(
                    {
                        "dataset_id": dataset_id,
                        "mode": mode,
                        "distance_mm": budget,
                        "scan_count": len(selected),
                        "mean_mask_f1": finite_mean(
                            [row["mask_f1"] for row in selected]
                        ),
                        "mean_mask_iou": finite_mean(
                            [row["mask_iou"] for row in selected]
                        ),
                        "median_centroid_offset_mm": finite_median(
                            [row["centroid_offset_mm"] for row in selected]
                        ),
                        "p90_centroid_offset_mm": finite_quantile(
                            [row["centroid_offset_mm"] for row in selected], 0.9
                        ),
                        "mean_uncertain_fraction": finite_mean(
                            [row["uncertain_fraction"] for row in selected]
                        ),
                    }
                )
    return summaries


def monitor_tradeoff(rows):
    runtime = [row for row in rows if row["mode"] == "runtime_force"]
    by_scan = {}
    for row in runtime:
        by_scan.setdefault(row["scan_id"], {})[row["distance_mm"]] = row
    final_rows = [values[CHECKPOINTS_MM[-1]] for values in by_scan.values()]
    final_f1 = finite_mean([row["mask_f1"] for row in final_rows])
    final_presence = finite_mean(
        [float(row["gap_presence_agreement"]) for row in final_rows]
    )
    candidates = []
    for threshold in np.arange(0.10, 0.81, 0.05):
        chosen = []
        for values in by_scan.values():
            selected = values[CHECKPOINTS_MM[-1]]
            for budget in CHECKPOINTS_MM[1:]:
                if values[budget]["uncertain_fraction"] <= threshold + 1e-12:
                    selected = values[budget]
                    break
            chosen.append(selected)
        row = {
            "uncertain_fraction_threshold": float(threshold),
            "minimum_distance_mm": 40.0,
            "mean_selected_distance_mm": finite_mean(
                [item["distance_mm"] for item in chosen]
            ),
            "mean_distance_saved_mm": CHECKPOINTS_MM[-1]
            - finite_mean([item["distance_mm"] for item in chosen]),
            "mean_mask_f1": finite_mean([item["mask_f1"] for item in chosen]),
            "median_centroid_offset_mm": finite_median(
                [item["centroid_offset_mm"] for item in chosen]
            ),
            "p90_centroid_offset_mm": finite_quantile(
                [item["centroid_offset_mm"] for item in chosen], 0.9
            ),
            "gap_presence_agreement": finite_mean(
                [float(item["gap_presence_agreement"]) for item in chosen]
            ),
            "mean_certain_wrong_fraction": finite_mean(
                [item["certain_wrong_fraction"] for item in chosen]
            ),
        }
        row["meets_seen_replay_guardrail"] = bool(
            row["mean_mask_f1"] >= final_f1 - 0.03
            and row["gap_presence_agreement"] >= final_presence - 0.03
            and row["p90_centroid_offset_mm"] <= 3.0
        )
        candidates.append(row)
    feasible = [row for row in candidates if row["meets_seen_replay_guardrail"]]
    if feasible:
        recommendation = min(
            feasible,
            key=lambda row: (
                row["mean_selected_distance_mm"],
                row["uncertain_fraction_threshold"],
            ),
        )
    else:
        # No candidate meets the spot-size/accuracy guardrail. Recommend the
        # strictest monitor threshold, which is equivalent to no early stop in
        # this replay, rather than selecting an unsupported time saving.
        recommendation = min(
            candidates,
            key=lambda row: row["uncertain_fraction_threshold"],
        )
    for row in candidates:
        row["provisional_recommendation"] = row is recommendation
    return candidates, recommendation


def write_csv(path: Path, rows: list[dict]):
    path.parent.mkdir(parents=True, exist_ok=True)
    with path.open("w", newline="") as stream:
        writer = csv.DictWriter(stream, fieldnames=list(rows[0]))
        writer.writeheader()
        writer.writerows(rows)


def plot_optimization(traces: list[dict], output_path: Path):
    figure, axes = plt.subplots(1, 2, figsize=(12, 4.5))
    for axis, feature in zip(axes, FEATURES):
        selected = [
            row
            for row in traces
            if row["feature"] == feature and row["model"] == "anisotropic"
        ]
        values = np.asarray([row["nll_per_target"] for row in selected])
        running = np.minimum.accumulate(values)
        optimum = float(np.min(values))
        evaluated_gap = np.maximum(values - optimum, 1e-8)
        running_gap = np.maximum(running - optimum, 1e-8)
        axis.semilogy(
            evaluated_gap, color="0.7", linewidth=0.8, label="evaluated"
        )
        axis.semilogy(
            running_gap, color="tab:blue", linewidth=2.0, label="best so far"
        )
        axis.set_title("%s kernel" % FEATURE_LABELS[feature])
        axis.set_xlabel("objective evaluation")
        axis.set_ylabel("NLL/target gap above final best")
        axis.grid(alpha=0.25)
        axis.legend()
    figure.suptitle("All-32 shared-kernel hyperparameter tuning")
    figure.tight_layout()
    figure.savefig(output_path, dpi=170, bbox_inches="tight")
    plt.close(figure)


def plot_force_fit(records, mean_parameters, output_path: Path):
    figure, axes = plt.subplots(1, 2, figsize=(12, 4.5))
    eligible = [record for record in records if record.force_quality_eligible]
    for axis, feature in zip(axes, FEATURES):
        for record in eligible:
            x = record.force_profile - 0.5
            y = record.route_values(feature) - np.mean(record.route_values(feature))
            axis.scatter(x, y, s=4, alpha=0.08, color="tab:blue")
        x_line = np.linspace(-0.5, 0.5, 100)
        slope = mean_parameters[feature]["force_directional_slope"]
        axis.plot(
            x_line,
            slope * x_line,
            color="tab:red",
            linewidth=1.5,
            label="raw fitted slope",
        )
        axis.plot(
            x_line,
            mean_parameters[feature]["prior_strength"] * slope * x_line,
            color="tab:purple",
            linewidth=2.5,
            label="deployed strength=0.1",
        )
        diagnostic_slope = mean_parameters[feature][
            "physically_aligned_diagnostic_slope"
        ]
        axis.plot(
            x_line,
            diagnostic_slope * x_line,
            color="tab:green",
            linestyle="--",
            linewidth=1.5,
            label="known-direction diagnostic",
        )
        axis.set_title(
            "%s slope=%+.4f" % (FEATURE_LABELS[feature], slope)
        )
        axis.set_xlabel("force directional profile - 0.5")
        axis.set_ylabel("within-scan centered feature")
        axis.grid(alpha=0.25)
        axis.legend(fontsize=8)
    figure.suptitle(
        "Deployable force mean fit (%d runtime quality-gated scans)"
        % len(eligible)
    )
    figure.tight_layout()
    figure.savefig(output_path, dpi=170, bbox_inches="tight")
    plt.close(figure)


def representative_records(records: list[ScanRecord]) -> list[ScanRecord]:
    representatives = []
    for dataset_id in sorted({record.dataset_id for record in records}):
        candidates = [record for record in records if record.dataset_id == dataset_id]
        representatives.append(max(candidates, key=lambda item: item.angle_deg))
    zero_candidates = [record for record in records if record.angle_deg == 0]
    representatives.append(zero_candidates[0])
    return representatives


def plot_replays(
    records,
    query,
    shape,
    truths,
    predictions,
    betas,
    bounds,
    output_path,
):
    representatives = representative_records(records)
    figure, axes = plt.subplots(
        len(representatives),
        1 + len(CHECKPOINTS_MM),
        figsize=(15, 3.0 * len(representatives)),
        squeeze=False,
    )
    extent = (bounds[0], bounds[1], bounds[2], bounds[3])
    probability_image = None
    for row_index, record in enumerate(representatives):
        truth = truths[record.scan_id]
        evidence = np.maximum(-truth["amplitude"], -truth["phase"]).reshape(shape)
        axis = axes[row_index, 0]
        axis.imshow(evidence, origin="lower", extent=extent, cmap="magma")
        axis.contour(
            truth["mask"].reshape(shape),
            levels=[0.5],
            origin="lower",
            extent=extent,
            colors="cyan",
            linewidths=1.0,
        )
        if truth["centroid"] is not None:
            axis.scatter(*truth["centroid"], marker="x", color="white", s=45)
        axis.set_title("reference evidence")
        axis.set_ylabel("%s\n%d deg" % (record.dataset_id, record.angle_deg))
        for column, budget in enumerate(CHECKPOINTS_MM, start=1):
            prediction = predictions[
                (record.scan_id, budget, "runtime_force")
            ]
            amplitude = prediction["amplitude"]
            phase = prediction["phase"]
            amplitude_probability = ndtr(
                (BASE_THRESHOLD - amplitude["mean"])
                / np.maximum(amplitude["predictive_std"], 1e-9)
            )
            phase_probability = ndtr(
                (BASE_THRESHOLD - phase["mean"])
                / np.maximum(phase["predictive_std"], 1e-9)
            )
            probability = 1.0 - (
                (1.0 - amplitude_probability) * (1.0 - phase_probability)
            )
            predicted_mask = (amplitude["mean"] <= BASE_THRESHOLD) | (
                phase["mean"] <= BASE_THRESHOLD
            )
            centroid = centroid_values(query, predicted_mask)
            amplitude_lower = amplitude["mean"] - betas[
                "amplitude_error_log"
            ] * amplitude["latent_std"]
            amplitude_upper = amplitude["mean"] + betas[
                "amplitude_error_log"
            ] * amplitude["latent_std"]
            phase_lower = phase["mean"] - betas[
                "phase_error_log"
            ] * phase["latent_std"]
            phase_upper = phase["mean"] + betas[
                "phase_error_log"
            ] * phase["latent_std"]
            uncertain = ~(
                (amplitude_upper <= BASE_THRESHOLD)
                | (phase_upper <= BASE_THRESHOLD)
                | ((amplitude_lower > BASE_THRESHOLD) & (phase_lower > BASE_THRESHOLD))
            )
            axis = axes[row_index, column]
            probability_image = axis.imshow(
                probability.reshape(shape),
                origin="lower",
                extent=extent,
                cmap="viridis",
                vmin=0.0,
                vmax=1.0,
            )
            axis.contour(
                truth["mask"].reshape(shape),
                levels=[0.5],
                origin="lower",
                extent=extent,
                colors="white",
                linewidths=0.7,
            )
            if centroid is not None:
                axis.scatter(*centroid, marker="x", color="red", s=35)
            scores = mask_scores(truth["mask"], predicted_mask)
            axis.set_title(
                "%g mm: F1 %.2f, U %.0f%%"
                % (budget, scores["mask_f1"], 100.0 * np.mean(uncertain))
            )
        for axis in axes[row_index]:
            axis.set_xlim(bounds[0], bounds[1])
            axis.set_ylim(bounds[2], bounds[3])
            axis.set_aspect("equal")
            axis.tick_params(labelsize=7)
    figure.suptitle(
        "Seen-data runtime-force replay; white=reference mask, red=predicted centroid"
    )
    figure.subplots_adjust(top=0.95, wspace=0.25, hspace=0.35, right=0.94)
    if probability_image is not None:
        colorbar_axis = figure.add_axes([0.955, 0.15, 0.012, 0.70])
        figure.colorbar(
            probability_image,
            cax=colorbar_axis,
            label="predicted air-gap probability",
        )
    figure.savefig(output_path, dpi=160)
    plt.close(figure)


def model_artifact(
    kernel_parameters,
    mean_parameters,
    betas,
    recommendation,
    records,
    bounds,
):
    span_x = bounds[1] - bounds[0]
    span_y = bounds[3] - bounds[2]
    quality_count = sum(record.force_quality_eligible for record in records)
    training_count = sum(record.force_training_eligible for record in records)
    gp_features = {
        feature: {
            "lengthscale_x_normalized": kernel_parameters[feature][
                "lengthscale_x"
            ],
            "lengthscale_y_normalized": kernel_parameters[feature][
                "lengthscale_y"
            ],
            "lengthscale_x_mm": kernel_parameters[feature]["lengthscale_x"]
            * span_x,
            "lengthscale_y_mm": kernel_parameters[feature]["lengthscale_y"]
            * span_y,
            "signal_std_normalized": kernel_parameters[feature]["signal_std"],
            "noise_std_normalized": kernel_parameters[feature]["noise_std"],
            "target_mean": mean_parameters[feature]["target_mean"],
            "target_std": mean_parameters[feature]["target_std"],
            "summed_marginal_likelihood_scan_count": len(records),
            "optimized_nll": kernel_parameters[feature]["optimized_nll"],
        }
        for feature in FEATURES
    }
    return {
        "artifact_version": 2,
        "artifact_name": "four_direction_amplitude_phase_force_prior_v2",
        "artifact_type": "online_amplitude_phase_gp",
        "contains_fitted_posterior_weights": False,
        "research_status": "all_32_seen_data_fit_monitor_only_no_autonomous_stop",
        "feature": {
            "frequency_low_thz": 0.1,
            "frequency_high_thz": 1.0,
            "epsilon": 1e-12,
            "amplitude_error_log": "log(sqrt(mean((abs(impedance_response)-1)^2))+epsilon)",
            "phase_error_log": "log(sqrt(mean(angle(impedance_response)^2))+epsilon)",
        },
        "gp": {
            "kernel": "anisotropic_matern_5_2",
            "jitter": JITTER,
            "max_observations": 384,
            "optimize_kernel_online": False,
            "fixed_training_scaling": True,
            **gp_features,
        },
        "uncertainty": {
            "standard_deviation": "latent_function_std_excluding_noise",
            "beta_amplitude": betas["amplitude_error_log"],
            "beta_phase": betas["phase_error_log"],
            "calibration": "all_32_seen_data_runtime_force_replay_all_20_40_60_80mm_points_95_percent",
            "independent_validation": False,
        },
        "force_prior": {
            "mode": "direction_only_no_absolute_force_calibration",
            "prior_strength": DEPLOYMENT_FORCE_PRIOR_STRENGTH,
            "strength_selection": "all_32_seen_data_ablation_0_0.1_0.25_0.5_0.75_1.0; selected weakest non-zero value",
            "profile_power": 1.0,
            "feature_directional_slopes": {
                feature: mean_parameters[feature]["force_directional_slope"]
                for feature in FEATURES
            },
            "slope_training": "pooled_within_scan_centered_regression_on_runtime_quality_eligible_force",
            "quality_eligible_scan_count": quality_count,
            "physically_aligned_diagnostic_scan_count": training_count,
            "offline_alignment_gate": "diagnostic only: known direction dot force direction >= 0.5; angle > 0; XY SNR >= 2; concentration >= 0.9",
            "runtime_direction": "current contact force buffer; known direction label unavailable",
            "contact_xy_baseline_s": [-0.25, -0.05],
            "contact_xy_response_s": [0.02, 0.15],
            "sensor_to_thz_xy": [[1.0, 0.0], [0.0, -1.0]],
            "gap_direction_sign": 1.0,
        },
        "decision": {
            "base_threshold": BASE_THRESHOLD,
            "air_rule": "amplitude_error_log <= threshold OR phase_error_log <= threshold",
            "minimum_gap_area_fraction": 0.01,
            "global_gap_area_fraction": 0.35,
            "center_tolerance_normalized": 0.15,
            "candidate_uncertain_grid_fraction_threshold": recommendation[
                "uncertain_fraction_threshold"
            ],
            "candidate_stop_minimum_distance_mm": recommendation[
                "minimum_distance_mm"
            ],
            "candidate_stop_stable_updates": 2,
            "early_stop_execution": False,
            "early_stop_note": "provisional seen-data monitor threshold only; never interrupt stage movement",
        },
        "route": {
            "name": "continuous_rectangular_outer_in",
            "pitch_mm": 4.0,
            "inset_mm": 4.0,
            "route_bounds_mm": [-7.0, 7.0, -7.0, 7.0],
            "full_prediction_bounds_mm": list(bounds),
            "total_distance_mm": CHECKPOINTS_MM[-1],
            "monitor_update_distance_mm": 0.5,
            "query_grid_spacing_mm": 0.5,
            "spot_size_mm": 3.0,
        },
        "provenance": {
            "training_scan_count": len(records),
            "training_directions": ["+X", "-X", "+Y", "-Y"],
            "training_input": "only 161 points on each inset outer-in route",
            "full_surfaces": "reference/replay only; not kernel likelihood inputs",
            "rotation_augmentation": False,
            "independent_validation": False,
            "important": "Every replayed scan was used to tune the shared kernel and force mean. Metrics are optimistic sanity checks, not generalization performance.",
        },
    }


def format_float(value, digits=3):
    if value is None or not np.isfinite(float(value)):
        return "n/a"
    return f"{float(value):.{digits}f}"


def write_readmes(
    output_dir,
    records,
    kernel_parameters,
    mean_parameters,
    betas,
    summaries,
    recommendation,
):
    counts = {
        dataset_id: sum(record.dataset_id == dataset_id for record in records)
        for dataset_id in sorted({record.dataset_id for record in records})
    }
    quality_count = sum(record.force_quality_eligible for record in records)
    training_count = sum(record.force_training_eligible for record in records)
    recovered_count = sum("fallback" in record.reader_mode for record in records)
    runtime_rows = [row for row in summaries if row["mode"] == "runtime_force"]
    runtime_final = next(
        row for row in runtime_rows if row["distance_mm"] == CHECKPOINTS_MM[-1]
    )
    thz_final = next(
        row
        for row in summaries
        if row["mode"] == "thz_only"
        and row["distance_mm"] == CHECKPOINTS_MM[-1]
    )
    table_lines = []
    for row in runtime_rows:
        table_lines.append(
            "| {distance:.0f} | {f1:.3f} | {iou:.3f} | {offset} | {uncertain:.1%} | {wrong:.1%} |".format(
                distance=row["distance_mm"],
                f1=row["mean_mask_f1"],
                iou=row["mean_mask_iou"],
                offset=format_float(row["median_centroid_offset_mm"]),
                uncertain=row["mean_uncertain_fraction"],
                wrong=row["mean_certain_wrong_fraction"],
            )
        )
    parameter_lines = []
    for feature in FEATURES:
        kernel = kernel_parameters[feature]
        mean = mean_parameters[feature]
        parameter_lines.append(
            "| {feature} | {lx:.4f} ({lxmm:.2f}) | {ly:.4f} ({lymm:.2f}) | {signal:.4f} | {noise:.4f} | {mean_value:.4f} | {std:.4f} | {slope:+.4f} | {beta:.3f} |".format(
                feature=feature,
                lx=kernel["lengthscale_x"],
                lxmm=22.0 * kernel["lengthscale_x"],
                ly=kernel["lengthscale_y"],
                lymm=22.0 * kernel["lengthscale_y"],
                signal=kernel["signal_std"],
                noise=kernel["noise_std"],
                mean_value=mean["target_mean"],
                std=mean["target_std"],
                slope=mean["force_directional_slope"],
                beta=betas[feature],
            )
        )
    counts_text = ", ".join("%s=%d" % item for item in counts.items())
    english = f"""# Four-Direction Force-Prior Dual-GP Training

## Immediate Conclusion

- Two separate anisotropic Matérn-5/2 kernels were tuned successfully on all
  **{len(records)} scans** ({counts_text}). Amplitude and phase are modeled
  directly; no severity map is a GP input.
- Every kernel likelihood used only the **161 samples on the inset outer-in
  route** (`4 mm` pitch, `[-7,7] mm`, `80 mm` total). Full 2D surfaces were used
  only as replay references.
- Force is a learned directional **mean prior**, not a kernel input. Of the
  {len(records)} force traces, {quality_count} passed deployable SNR/concentration
  gates and were used to fit the deployable slope. Of those, {training_count}
  also agreed with the known experimental direction and are reported as a
  diagnostic subset only. {recovered_count} damaged bag indexes were read
  through a non-destructive sequential fallback.
- The exported model is ready for supervised hardware replay, but autonomous
  stopping remains disabled. All validation below reuses scans seen during
  hyperparameter fitting, so it is an optimistic reconstruction check rather
  than evidence for performance on a new patient/contact.
- The force mean did **not** improve this seen-data ablation. At `80 mm`, the
  same-kernel THz-only replay reached mean F1 `{thz_final['mean_mask_f1']:.3f}`
  and median centroid offset `{thz_final['median_centroid_offset_mm']:.3f} mm`,
  versus F1 `{runtime_final['mean_mask_f1']:.3f}` and offset
  `{runtime_final['median_centroid_offset_mm']:.3f} mm` with runtime force.
  Therefore v2 is an A/B-test candidate, not a justified default replacement.

## Tuned Parameters

Normalized lengthscales use the full `22 mm x 22 mm` prediction domain.

| feature | Lx norm (mm) | Ly norm (mm) | signal std | noise std | target mean | target std | force slope | beta |
|---|---:|---:|---:|---:|---:|---:|---:|---:|
{chr(10).join(parameter_lines)}

The force prior is

`m_f(q) = mu_f + s_force * b_f * (r_force(q) - 0.5)`,

where `r_force` is a 0-to-1 directional ramp toward the force-estimated gap
side and `s_force=0.1` is the deployed attenuation. The GP kernel is fitted to
`(feature - m_f) / target_std`. At runtime a
failed force-quality check falls back to the constant mean `mu_f`.

## Seen-Data Replay

The reference is the original-client rule applied to the interpolated full
surface: `amplitude <= -1.5 OR phase <= -1.5`.

`thz_only` disables the directional mean, `runtime_force` uses only live
SNR/concentration gates, and `aligned_force` is a label-assisted diagnostic
that cannot be reproduced on an unknown deployment scan.

| distance (mm) | mean mask F1 | mean IoU | median centroid offset (mm) | uncertain grid | certainly wrong grid |
|---:|---:|---:|---:|---:|---:|
{chr(10).join(table_lines)}

The provisional monitor policy is `uncertain_fraction <= {recommendation['uncertain_fraction_threshold']:.2f}`
after at least `{recommendation['minimum_distance_mm']:.0f} mm`. In this seen-data
replay it selects a mean distance of `{recommendation['mean_selected_distance_mm']:.1f} mm`
and saves `{recommendation['mean_distance_saved_mm']:.1f} mm`; this threshold is
monitor-only and must be independently validated before it can stop the stage.

## Coordinate and Force Calibration

- THz view: `+X` right, `+Y` up.
- Robot/force frame to THz: `(x_thz, y_thz) = (x_robot, -y_robot)`.
- Contact direction uses the local XY baseline `[-0.25,-0.05] s` and response
  `[+0.02,+0.15] s` around first touch. No additional gap-direction sign flip is
  applied.
- Known directory directions are used only for offline force calibration. A
  deployed scan has no such label, so occasional wrong force directions remain
  a hardware risk and are included in the `runtime_force` replay.

## Outputs

- `amplitude_phase_force_prior_v2.json`: deployable fixed parameter artifact.
- `tables/kernel_parameters.csv`: tuned covariance parameters.
- `tables/force_mean_parameters.csv`: learned force means/slopes.
- `tables/replay_metrics.csv`: per-scan, per-distance, per-mode replay results.
- `tables/replay_summary.csv`: aggregate route progress results.
- `tables/replay_by_direction.csv`: separate `+X/-X/+Y/-Y` summaries.
- `tables/monitor_threshold_tradeoff.csv`: provisional uncertainty policies.
- `figures/kernel_optimization.png`: objective evaluations and best-so-far NLL.
- `figures/force_prior_fit.png`: compact force-mean fit check.
- `figures/representative_seen_replays.png`: five selected replay examples.
"""
    chinese = f"""# 四方向 Force-Prior 双 GP 训练结果

## 一眼看结论

- 已使用全部 **{len(records)} 组扫描**完成两个独立的各向异性 Matérn-5/2
  kernel 调参（{counts_text}）。GP 直接学习 amplitude 与 phase，不使用 severity。
- 每个 kernel 的 likelihood 只使用 inset outer-in 路线上的 **161 个点**：pitch
  `4 mm`、路线域 `[-7,7] mm`、总路程 `80 mm`。完整 2D surface 只用于回放参照，
  没有拿来训练 kernel。
- force 学的是方向性 **mean prior**，不是 kernel 的额外输入。{quality_count} 组力
  数据通过实机可用的 SNR/集中度门控，并用于学习可部署的 slope；其中
  {training_count} 组还与已知物理方向一致，但这部分标签只作为诊断，不参与实机
  选择。另有 {recovered_count} 个 bag 的尾部索引损坏，已用只读顺序解析恢复完整
  接触区间，没有改动原 bag。
- v2 模型可用于有人监督的实机回放，但自动停止仍关闭。下面是在训练时已经看过的
  32 组数据上回放，因此只是偏乐观的 reconstruction sanity check，不能写成新病人
  或新接触面的泛化准确率。
- 当前 force mean **没有改善**训练集内消融结果。`80 mm` 时，相同 kernel 关闭
  force mean 的 THz-only 平均 F1 为 `{thz_final['mean_mask_f1']:.3f}`、centroid
  中位 offset 为 `{thz_final['median_centroid_offset_mm']:.3f} mm`；真实 runtime
  force 门控下分别为 `{runtime_final['mean_mask_f1']:.3f}` 和
  `{runtime_final['median_centroid_offset_mm']:.3f} mm`。因此 v2 只能作为 A/B 测试
  候选，不能直接宣称优于或替换 THz-only。

## 调优后的参数

lengthscale 按完整 `22 mm x 22 mm` 预测域归一化。

| feature | Lx 归一化 (mm) | Ly 归一化 (mm) | signal std | noise std | target mean | target std | force slope | beta |
|---|---:|---:|---:|---:|---:|---:|---:|---:|
{chr(10).join(parameter_lines)}

force mean 的公式是：

`m_f(q) = mu_f + s_force * b_f * (r_force(q) - 0.5)`。

`r_force` 是沿力所指 air-gap 方向从 0 到 1 的平面斜坡，实机衰减系数
`s_force=0.1`；kernel 对
`(feature - m_f) / target_std` 的 residual 调参。实机 force 质量不通过时，自动
回退到常数 mean `mu_f`。

## 训练集内回放

参照结果是把 original-client 规则应用到完整插值 surface：
`amplitude <= -1.5 OR phase <= -1.5`。

`thz_only` 关闭方向 mean；`runtime_force` 只使用实机可获得的 SNR/集中度门控；
`aligned_force` 借助已知实验方向，只是诊断模式，未知实机扫描无法使用。

| 路程 (mm) | 平均 mask F1 | 平均 IoU | centroid 中位 offset (mm) | 不确定区域 | 确定但错误区域 |
|---:|---:|---:|---:|---:|---:|
{chr(10).join(table_lines)}

暂定监控条件是至少扫描 `{recommendation['minimum_distance_mm']:.0f} mm` 后，
`uncertain_fraction <= {recommendation['uncertain_fraction_threshold']:.2f}`。在这次
训练集内回放中，平均选择 `{recommendation['mean_selected_distance_mm']:.1f} mm`，
相对完整路线少 `{recommendation['mean_distance_saved_mm']:.1f} mm`。这个阈值只做
显示，必须有独立数据验证后才能真的停止 stage。

## 坐标与力标定

- THz 正视图：右为 `+X`、上为 `+Y`。
- robot/force 到 THz：`(x_thz, y_thz) = (x_robot, -y_robot)`。
- XY 跳变使用首触前 `[-0.25,-0.05] s` 的局部基线和首触后
  `[+0.02,+0.15] s` 的响应窗，不再额外反转 gap 方向。
- 文件夹里的已知方向只用于离线标定。新扫描没有该标签，所以 force 偶尔指错方向
  仍是实机风险；`runtime_force` 回放保留了这个真实风险，没有用标签纠正。

## 文件

- `amplitude_phase_force_prior_v2.json`：实机固定参数模型。
- `tables/kernel_parameters.csv`：两个 tuned covariance kernel。
- `tables/force_mean_parameters.csv`：force mean 与 slope。
- `tables/replay_metrics.csv`：逐扫描、逐路程、逐模式结果。
- `tables/replay_summary.csv`：汇总结果。
- `tables/replay_by_direction.csv`：分别汇总 `+X/-X/+Y/-Y`。
- `tables/monitor_threshold_tradeoff.csv`：uncertainty 停止阈值对比。
- `figures/kernel_optimization.png`：调参 objective 变化。
- `figures/force_prior_fit.png`：force mean 拟合检查。
- `figures/representative_seen_replays.png`：5 个代表性回放。
"""
    (output_dir / "README.md").write_text(english)
    (output_dir / "README_ZH.md").write_text(chinese)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--config", type=Path, default=DEFAULT_CONFIG)
    parser.add_argument("--output-dir", type=Path, default=DEFAULT_OUTPUT)
    parser.add_argument("--optimizer-maxiter", type=int, default=160)
    parser.add_argument("--query-spacing-mm", type=float, default=0.5)
    parser.add_argument(
        "--deployment-artifact", type=Path, default=DEFAULT_DEPLOYMENT_ARTIFACT
    )
    args = parser.parse_args()

    manifest = load_manifest(args.config)
    output_dir = args.output_dir.resolve()
    result_root = output_dir.parent
    table_dir = output_dir / "tables"
    figure_dir = output_dir / "figures"
    table_dir.mkdir(parents=True, exist_ok=True)
    figure_dir.mkdir(parents=True, exist_ok=True)
    records = load_records(manifest, result_root)
    bounds = tuple(
        float(value)
        for value in manifest["route"]["full_prediction_bounds_mm"]
    )
    normalized_route = normalize_coordinates(records[0].route_coords, bounds)
    print(
        "Loaded %d scans; %d route points per scan; %.1f mm route"
        % (
            len(records),
            len(records[0].route_coords),
            records[0].cumulative_distance[-1],
        )
    )

    mean_parameters = {
        feature: fit_force_mean(records, feature) for feature in FEATURES
    }
    kernel_parameters = {}
    traces = []
    for feature in FEATURES:
        print("Tuning %s kernel..." % feature)
        parameters, feature_trace = tune_kernel(
            feature,
            normalized_route,
            mean_parameters[feature]["residual_targets"],
            args.optimizer_maxiter,
        )
        kernel_parameters[feature] = parameters
        traces.extend(feature_trace)
        print(
            "  lx=%.5f ly=%.5f signal=%.5f noise=%.5f NLL/target=%.5f"
            % (
                parameters["lengthscale_x"],
                parameters["lengthscale_y"],
                parameters["signal_std"],
                parameters["noise_std"],
                parameters["optimized_nll_per_target"],
            )
        )

    (
        x_axis,
        y_axis,
        query,
        shape,
        truths,
        predictions,
    ) = evaluate_replays(
        records,
        kernel_parameters,
        mean_parameters,
        bounds,
        args.query_spacing_mm,
    )
    betas = calibrate_betas(records, truths, predictions)
    rows = replay_metrics(records, query, truths, predictions, betas)
    summaries = summarize_metrics(rows)
    direction_summaries = summarize_by_direction(rows)
    policies, recommendation = monitor_tradeoff(rows)

    mean_rows = []
    kernel_rows = []
    for feature in FEATURES:
        mean_rows.append(
            {
                key: value
                for key, value in mean_parameters[feature].items()
                if key != "residual_targets"
            }
        )
        kernel_rows.append(kernel_parameters[feature])
    write_csv(table_dir / "force_mean_parameters.csv", mean_rows)
    write_csv(table_dir / "kernel_parameters.csv", kernel_rows)
    write_csv(table_dir / "optimizer_trace.csv", traces)
    write_csv(table_dir / "replay_metrics.csv", rows)
    write_csv(table_dir / "replay_summary.csv", summaries)
    write_csv(table_dir / "replay_by_direction.csv", direction_summaries)
    write_csv(table_dir / "monitor_threshold_tradeoff.csv", policies)

    artifact = model_artifact(
        kernel_parameters,
        mean_parameters,
        betas,
        recommendation,
        records,
        bounds,
    )
    artifact_path = output_dir / "amplitude_phase_force_prior_v2.json"
    artifact_path.write_text(json.dumps(artifact, indent=2) + "\n")
    args.deployment_artifact.parent.mkdir(parents=True, exist_ok=True)
    shutil.copy2(artifact_path, args.deployment_artifact)
    AmplitudePhaseModelConfig.load(args.deployment_artifact)

    plot_optimization(traces, figure_dir / "kernel_optimization.png")
    plot_force_fit(records, mean_parameters, figure_dir / "force_prior_fit.png")
    plot_replays(
        records,
        query,
        shape,
        truths,
        predictions,
        betas,
        bounds,
        figure_dir / "representative_seen_replays.png",
    )
    write_readmes(
        output_dir,
        records,
        kernel_parameters,
        mean_parameters,
        betas,
        summaries,
        recommendation,
    )
    metadata = {
        "config": str(args.config.resolve()),
        "output_dir": str(output_dir),
        "deployment_artifact": str(args.deployment_artifact.resolve()),
        "scan_count": len(records),
        "route_point_count": len(records[0].route_coords),
        "query_shape": list(shape),
        "query_x_axis": x_axis.tolist(),
        "query_y_axis": y_axis.tolist(),
        "betas": betas,
        "provisional_monitor_policy": recommendation,
        "validation_status": "seen_data_reconstruction_not_generalization",
    }
    (output_dir / "run_metadata.json").write_text(
        json.dumps(metadata, indent=2) + "\n"
    )
    print("beta amplitude=%.5f phase=%.5f" % tuple(betas.values()))
    print("Model and results written to %s" % output_dir)


if __name__ == "__main__":
    main()
