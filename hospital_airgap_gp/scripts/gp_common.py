import csv
import json
import math
import sys
from dataclasses import dataclass
from pathlib import Path

import numpy as np

try:
    import yaml
except ModuleNotFoundError:  # Config-free GP helpers do not require PyYAML.
    yaml = None
from scipy.interpolate import (
    LinearNDInterpolator,
    NearestNDInterpolator,
    RBFInterpolator,
)
from scipy.linalg import cho_factor, cho_solve, solve_triangular
from scipy.optimize import minimize
from scipy.special import ndtr


PROJECT_ROOT = Path(__file__).resolve().parents[2]
LEGACY_SCRIPTS = PROJECT_ROOT / "scripts"
if str(LEGACY_SCRIPTS) not in sys.path:
    sys.path.insert(0, str(LEGACY_SCRIPTS))

from hospital_airgap_utils import (  # noqa: E402
    compute_waveform_features,
    labelability_reason,
    load_scan_arrays,
    segment_zigzag_lines,
)


DEFAULT_FEATURE_NAMES = [
    "peak_to_peak",
    "max_abs_amplitude",
    "signal_energy",
    "main_peak_index",
    "amp_error_log",
    "phase_error_log",
    "amp_gap_evidence",
    "phase_gap_evidence",
    "combined_severity",
]


@dataclass
class GPFit:
    mean: np.ndarray
    std: np.ndarray
    parameters: dict
    latent_std: np.ndarray = None


def load_config(path):
    if yaml is None:
        raise ModuleNotFoundError(
            "PyYAML is required to load YAML configs; install pyyaml or pass "
            "configuration directly to the GP helper functions."
        )
    with open(path) as f:
        return yaml.safe_load(f)


def truthy(value):
    return str(value).strip().lower() in {"1", "true", "yes", "y"}


def read_csv(path):
    with open(path, newline="") as f:
        return list(csv.DictReader(f))


def write_csv(path, rows, fieldnames=None):
    path = Path(path)
    path.parent.mkdir(parents=True, exist_ok=True)
    if fieldnames is None:
        fieldnames = list(rows[0].keys()) if rows else []
    with path.open("w", newline="") as f:
        writer = csv.DictWriter(f, fieldnames=fieldnames)
        writer.writeheader()
        writer.writerows(rows)


def json_scalar(value):
    if isinstance(value, np.generic):
        return value.item()
    return value


def scan_paths_from_manifest(
    manifest,
    require_training_use=True,
    allowed_region_types=("control", "ROI"),
):
    rows = read_csv(manifest)
    allowed = {
        str(region).strip().lower() for region in allowed_region_types
    }
    selected = []
    for row in rows:
        if require_training_use and not truthy(row.get("training_use", "true")):
            continue
        raw_path = Path(row["raw_file_path"]).resolve()
        if not raw_path.exists():
            continue
        region_type = row.get("region_type", "").strip()
        if region_type.lower() not in allowed:
            continue
        if any("excised" in part.lower() for part in raw_path.parts):
            continue
        selected.append(
            {
                "scan_id": row["scan_id"],
                "raw_file_path": raw_path,
                "date_folder": row.get("date_folder", ""),
                "patient_id": row.get("patient_id", ""),
                "region_type": region_type,
            }
        )
    return selected


def _feature_column(features, names, name):
    return features[:, names.index(name)].astype(np.float64)


def _load_cached_point_features(path):
    data = np.load(path, allow_pickle=True)
    names = [str(name) for name in data["feature_names"]]
    features = np.asarray(data["features"], dtype=np.float64)
    return {
        "coords": np.asarray(data["coords"], dtype=np.float64),
        "line_ids": np.asarray(data["line_id_per_sample"], dtype=np.int64),
        "line_summary": np.asarray(data["line_summary"], dtype=np.float64),
        "p2p": _feature_column(features, names, "p2p"),
        "peak_amp": _feature_column(features, names, "peak_amp"),
        "energy": _feature_column(features, names, "energy"),
        "peak_idx": _feature_column(features, names, "peak_idx"),
        "amp_error": _feature_column(features, names, "amp_rmse"),
        "phase_error": _feature_column(features, names, "phase_rmse"),
    }


def build_severity_dataset(
    raw_path,
    output_path,
    scan_id,
    cached_feature_path=None,
    metadata=None,
):
    raw_path = Path(raw_path).resolve()
    output_path = Path(output_path)
    metadata = dict(metadata or {})

    if cached_feature_path and Path(cached_feature_path).exists():
        cached = _load_cached_point_features(cached_feature_path)
        raw = np.load(raw_path, allow_pickle=True)
        time = np.asarray(raw["time"], dtype=np.float32) if "time" in raw.files else np.asarray([])
        if "ref_start" in raw.files:
            reference = np.asarray(raw["ref_start"], dtype=np.float32)
        elif "ref" in raw.files:
            reference = np.asarray(raw["ref"], dtype=np.float32)
        else:
            reference = np.asarray([])
        coords = cached["coords"]
        line_ids = cached["line_ids"]
        line_summary = cached["line_summary"]
        p2p = cached["p2p"]
        peak_amp = cached["peak_amp"]
        energy = cached["energy"]
        peak_idx = cached["peak_idx"]
        amp_error = cached["amp_error"]
        phase_error = cached["phase_error"]
        wfs_shape_info = {
            "inferred_shape": [int(len(coords)), int(len(time))],
            "orientation": "N_x_T_inferred_from_processed_feature_cache",
            "features_reused_from": str(Path(cached_feature_path).resolve()),
        }
        feature_source = "existing_airgap_point_feature_cache"
    else:
        arrays = load_scan_arrays(raw_path)
        reason = labelability_reason(arrays)
        if reason:
            raise ValueError(f"{raw_path}: {reason}")
        coords = np.asarray(arrays["coords"][:, :2], dtype=np.float64)
        computed = compute_waveform_features(
            arrays["wfs"], arrays["ref"], arrays["time"]
        )
        names = [str(name) for name in computed["feature_names"]]
        features = np.asarray(computed["features"], dtype=np.float64)
        line_ids, _, _, line_summary = segment_zigzag_lines(coords)
        p2p = _feature_column(features, names, "p2p")
        peak_amp = _feature_column(features, names, "peak_amp")
        energy = _feature_column(features, names, "energy")
        peak_idx = _feature_column(features, names, "peak_idx")
        amp_error = _feature_column(features, names, "amp_rmse")
        phase_error = _feature_column(features, names, "phase_rmse")
        time = np.asarray(arrays["time"], dtype=np.float32)
        reference = np.asarray(arrays["ref"], dtype=np.float32)
        wfs_shape_info = {
            "loaded_shape": list(np.asarray(arrays["wfs"]).shape),
            "orientation": "N_x_T_after_loader_normalization",
        }
        feature_source = "computed_from_raw_waveforms"

    amp_evidence = -amp_error
    phase_evidence = -phase_error
    combined_severity = np.maximum(amp_evidence, phase_evidence)
    severity_features = np.column_stack(
        [
            p2p,
            peak_amp,
            energy,
            peak_idx,
            amp_error,
            phase_error,
            amp_evidence,
            phase_evidence,
            combined_severity,
        ]
    ).astype(np.float32)

    metadata.update(
        {
            "source_file": str(raw_path),
            "feature_source": feature_source,
            "combined_severity_definition": "max(-amp_error_log, -phase_error_log)",
            "combined_severity_interpretation": "larger_is_more_gap_like",
        }
    )
    output_path.parent.mkdir(parents=True, exist_ok=True)
    np.savez_compressed(
        output_path,
        coords=np.asarray(coords, dtype=np.float32),
        severity_features=severity_features,
        severity_feature_names=np.asarray(DEFAULT_FEATURE_NAMES),
        line_id_per_sample=np.asarray(line_ids, dtype=np.int64),
        line_summary=np.asarray(line_summary, dtype=np.float32),
        line_summary_columns=np.asarray(
            ["line_id", "approx_y", "start_index", "end_index", "num_samples"]
        ),
        wfs_shape_info=json.dumps(wfs_shape_info),
        time=time,
        ref_start=reference,
        scan_id=scan_id,
        source_file=str(raw_path),
        metadata=json.dumps(metadata),
    )
    return output_path


def load_severity_dataset(path, target="combined_severity"):
    data = np.load(path, allow_pickle=True)
    names = [str(name) for name in data["severity_feature_names"]]
    if target not in names:
        raise ValueError(f"target={target} not in {names}")
    features = np.asarray(data["severity_features"], dtype=np.float64)
    return {
        "path": str(Path(path).resolve()),
        "scan_id": str(data["scan_id"]),
        "source_file": str(data["source_file"]),
        "coords": np.asarray(data["coords"], dtype=np.float64),
        "severity": features[:, names.index(target)],
        "severity_features": features,
        "severity_feature_names": names,
        "line_ids": np.asarray(data["line_id_per_sample"], dtype=np.int64),
        "line_summary": np.asarray(data["line_summary"], dtype=np.float64),
        "target": target,
        "metadata": json.loads(str(data["metadata"])),
    }


def progressive_space_covering_order(line_y):
    line_y = np.asarray(line_y, dtype=np.float64)
    normalized = (line_y - np.min(line_y)) / max(np.ptp(line_y), 1e-9)
    remaining = set(range(len(line_y)))
    center = min(remaining, key=lambda idx: (abs(normalized[idx] - 0.5), idx))
    order = [center]
    remaining.remove(center)
    if remaining:
        top = max(remaining, key=lambda idx: (normalized[idx], -idx))
        order.append(top)
        remaining.remove(top)
    if remaining:
        bottom = min(remaining, key=lambda idx: (normalized[idx], idx))
        order.append(bottom)
        remaining.remove(bottom)
    while remaining:
        candidate = max(
            remaining,
            key=lambda idx: (
                min(abs(normalized[idx] - normalized[chosen]) for chosen in order),
                -abs(normalized[idx] - 0.5),
                -idx,
            ),
        )
        order.append(candidate)
        remaining.remove(candidate)
    return np.asarray(order, dtype=np.int64)


def select_line_ids(line_summary, pattern, line_count):
    line_summary = np.asarray(line_summary, dtype=np.float64)
    n_lines = len(line_summary)
    if line_count <= 0 or line_count > n_lines:
        raise ValueError(f"line_count={line_count}, available={n_lines}")
    available_line_ids = line_summary[:, 0].astype(np.int64)
    line_y = line_summary[:, 1]
    if pattern == "prefix":
        return available_line_ids[:line_count]
    if pattern == "uniform":
        positions = np.rint(
            np.linspace(0, n_lines - 1, line_count)
        ).astype(np.int64)
        if len(np.unique(positions)) != line_count:
            raise ValueError("uniform selection produced duplicate lines")
        return available_line_ids[positions]
    if pattern == "progressive":
        positions = progressive_space_covering_order(line_y)[:line_count]
        return available_line_ids[positions]
    raise ValueError(f"unknown pattern: {pattern}")


def subsample_line_indices(indices, max_points):
    indices = np.asarray(indices, dtype=np.int64)
    if max_points is None or len(indices) <= max_points:
        return indices
    positions = np.rint(np.linspace(0, len(indices) - 1, max_points)).astype(np.int64)
    return indices[positions]


def make_sparse_selection(dataset, pattern, line_count, points_per_line):
    selected_line_ids = select_line_ids(
        dataset["line_summary"], pattern, line_count
    )
    selected_parts = []
    for line_id in selected_line_ids:
        indices = np.flatnonzero(dataset["line_ids"] == line_id)
        selected_parts.append(subsample_line_indices(indices, points_per_line))
    selected_indices = np.concatenate(selected_parts)
    selected_line_mask = np.isin(dataset["line_ids"], selected_line_ids)
    heldout_indices = np.flatnonzero(~selected_line_mask)
    if len(heldout_indices) == 0:
        raise ValueError("selection leaves no held-out measured line")
    line_metadata = []
    line_directions = []
    for row in np.asarray(dataset["line_summary"]):
        line_id = int(row[0])
        indices = np.flatnonzero(dataset["line_ids"] == line_id)
        start_index = int(indices[0])
        end_index = int(indices[-1])
        start = dataset["coords"][start_index]
        end = dataset["coords"][end_index]
        delta_x = float(end[0] - start[0])
        if abs(delta_x) < 1e-9:
            direction = "stationary_x"
        elif delta_x > 0:
            direction = "increasing_x"
        else:
            direction = "decreasing_x"
        line_metadata.append(
            [
                line_id,
                float(row[1]),
                start_index,
                end_index,
                len(indices),
                float(start[0]),
                float(start[1]),
                float(end[0]),
                float(end[1]),
            ]
        )
        line_directions.append(direction)
    return {
        "pattern_name": pattern,
        "num_selected_lines": int(line_count),
        "selected_line_ids": selected_line_ids,
        "selected_indices": selected_indices,
        "heldout_indices": heldout_indices,
        "full_line_metadata": np.asarray(line_metadata, dtype=np.float64),
        "full_line_metadata_columns": np.asarray(
            [
                "line_id",
                "approx_y",
                "start_index",
                "end_index",
                "num_samples",
                "start_x",
                "start_y",
                "end_x",
                "end_y",
            ]
        ),
        "full_line_directions": np.asarray(line_directions),
    }


def save_sparse_selection(path, selection, scan_id):
    path = Path(path)
    path.parent.mkdir(parents=True, exist_ok=True)
    np.savez_compressed(
        path,
        scan_id=scan_id,
        pattern_name=selection["pattern_name"],
        num_selected_lines=selection["num_selected_lines"],
        selected_line_ids=selection["selected_line_ids"],
        selected_indices=selection["selected_indices"],
        heldout_indices=selection["heldout_indices"],
        full_line_metadata=selection["full_line_metadata"],
        full_line_metadata_columns=selection["full_line_metadata_columns"],
        full_line_directions=selection["full_line_directions"],
    )


def load_sparse_selection(path):
    data = np.load(path, allow_pickle=True)
    return {
        "scan_id": str(data["scan_id"]),
        "pattern_name": str(data["pattern_name"]),
        "num_selected_lines": int(data["num_selected_lines"]),
        "selected_line_ids": np.asarray(data["selected_line_ids"], dtype=np.int64),
        "selected_indices": np.asarray(data["selected_indices"], dtype=np.int64),
        "heldout_indices": np.asarray(data["heldout_indices"], dtype=np.int64),
        "full_line_metadata": np.asarray(data["full_line_metadata"]),
        "full_line_metadata_columns": np.asarray(
            data["full_line_metadata_columns"]
        ),
        "full_line_directions": np.asarray(data["full_line_directions"]),
    }


def coordinate_normalization(coords):
    coords = np.asarray(coords, dtype=np.float64)
    minimum = np.min(coords, axis=0)
    span = np.ptp(coords, axis=0)
    span[span < 1e-9] = 1.0
    return minimum, span


def normalize_coords(coords, minimum, span):
    return (np.asarray(coords, dtype=np.float64) - minimum) / span


def matern52(distance):
    z = math.sqrt(5.0) * np.asarray(distance, dtype=np.float64)
    return (1.0 + z + z * z / 3.0) * np.exp(-z)


def gp_kernel(a, b, lengthscale_x, lengthscale_y, signal_variance):
    dx = (a[:, None, 0] - b[None, :, 0]) / lengthscale_x
    dy = (a[:, None, 1] - b[None, :, 1]) / lengthscale_y
    return signal_variance * matern52(np.sqrt(dx * dx + dy * dy))


def _gp_nll(log_parameters, x, y):
    lengthscale_x, lengthscale_y, signal_std, noise_std = np.exp(log_parameters)
    kernel = gp_kernel(
        x, x, lengthscale_x, lengthscale_y, signal_std**2
    )
    kernel.flat[:: len(x) + 1] += noise_std**2 + 1e-6
    try:
        factor = cho_factor(kernel, lower=True, check_finite=False)
    except np.linalg.LinAlgError:
        return 1e12
    alpha = cho_solve(factor, y, check_finite=False)
    log_det = 2.0 * np.sum(np.log(np.diag(factor[0])))
    return float(
        0.5 * y @ alpha + 0.5 * log_det + 0.5 * len(y) * math.log(2 * math.pi)
    )


def fit_gp_predict(train_coords, train_values, query_coords, gp_config):
    minimum, span = coordinate_normalization(
        np.vstack([train_coords, query_coords])
    )
    train_x = normalize_coords(train_coords, minimum, span)
    query_x = normalize_coords(query_coords, minimum, span)
    target_mean = float(
        gp_config.get("target_mean", np.mean(train_values))
    )
    target_std = float(
        gp_config.get("target_std", np.std(train_values))
    )
    if target_std < 1e-6:
        target_std = 1.0
    train_y = (np.asarray(train_values) - target_mean) / target_std

    initial = np.asarray(
        [
            gp_config["lengthscale_x"],
            gp_config["lengthscale_y"],
            gp_config.get("signal_std", 1.0),
            gp_config.get("noise_std", 0.08),
        ],
        dtype=np.float64,
    )
    optimized = False
    if gp_config.get("optimize_kernel", False):
        bounds = [
            (math.log(0.03), math.log(1.0)),
            (math.log(0.03), math.log(1.0)),
            (math.log(0.1), math.log(3.0)),
            (math.log(0.01), math.log(0.8)),
        ]
        result = minimize(
            _gp_nll,
            np.log(initial),
            args=(train_x, train_y),
            method="L-BFGS-B",
            bounds=bounds,
            options={"maxiter": int(gp_config.get("optimizer_maxiter", 40))},
        )
        if result.success and np.isfinite(result.fun):
            initial = np.exp(result.x)
            optimized = True

    lengthscale_x, lengthscale_y, signal_std, noise_std = initial
    signal_variance = signal_std**2
    kernel = gp_kernel(
        train_x,
        train_x,
        lengthscale_x,
        lengthscale_y,
        signal_variance,
    )
    kernel.flat[:: len(train_x) + 1] += noise_std**2 + 1e-6
    factor = cho_factor(kernel, lower=True, check_finite=False)
    alpha = cho_solve(factor, train_y, check_finite=False)

    query_train = gp_kernel(
        query_x,
        train_x,
        lengthscale_x,
        lengthscale_y,
        signal_variance,
    )
    mean_normalized = query_train @ alpha
    projected = solve_triangular(
        factor[0], query_train.T, lower=True, check_finite=False
    )
    latent_variance = np.maximum(
        signal_variance - np.sum(projected * projected, axis=0), 0.0
    )
    predictive_variance = latent_variance + noise_std**2
    mean = target_mean + target_std * mean_normalized
    latent_std = target_std * np.sqrt(latent_variance)
    std = target_std * np.sqrt(predictive_variance)
    return GPFit(
        mean=mean,
        std=std,
        parameters={
            "lengthscale_x": float(lengthscale_x),
            "lengthscale_y": float(lengthscale_y),
            "signal_std_normalized": float(signal_std),
            "noise_std_normalized": float(noise_std),
            "target_mean": target_mean,
            "target_std": target_std,
            "optimized": optimized,
            "coordinate_minimum": minimum.tolist(),
            "coordinate_span": span.tolist(),
        },
        latent_std=latent_std,
    )


def interpolate_baselines(train_coords, train_values, query_coords, methods):
    results = {}
    nearest = NearestNDInterpolator(train_coords, train_values)
    nearest_values = np.asarray(nearest(query_coords), dtype=np.float64)
    if "nearest" in methods:
        results["nearest"] = nearest_values

    if "linear" in methods:
        try:
            linear = LinearNDInterpolator(
                train_coords, train_values, fill_value=np.nan
            )
            values = np.asarray(linear(query_coords), dtype=np.float64)
            missing = ~np.isfinite(values)
            values[missing] = nearest_values[missing]
            results["linear"] = values
        except Exception:
            results["linear"] = nearest_values.copy()

    if "rbf" in methods:
        try:
            neighbors = min(64, len(train_coords))
            rbf = RBFInterpolator(
                train_coords,
                train_values,
                kernel="thin_plate_spline",
                neighbors=neighbors,
                smoothing=0.02,
            )
            results["rbf"] = np.asarray(rbf(query_coords), dtype=np.float64)
        except Exception:
            results["rbf"] = nearest_values.copy()
    return results


def reconstruct_methods(dataset, selection, config):
    selected = selection["selected_indices"]
    coords = dataset["coords"]
    severity = dataset["severity"]
    gp_fit = fit_gp_predict(
        coords[selected],
        severity[selected],
        coords,
        config["gp"],
    )
    methods = {
        "gp": {
            "mean": gp_fit.mean,
            "std": gp_fit.std,
            "parameters": gp_fit.parameters,
        }
    }
    baselines = interpolate_baselines(
        coords[selected],
        severity[selected],
        coords,
        config["baselines"],
    )
    for name, values in baselines.items():
        methods[name] = {
            "mean": values,
            "std": None,
            "parameters": {},
        }
    return methods


def regression_metrics(true, predicted, std=None):
    true = np.asarray(true, dtype=np.float64)
    predicted = np.asarray(predicted, dtype=np.float64)
    residual = predicted - true
    mae = float(np.mean(np.abs(residual)))
    rmse = float(np.sqrt(np.mean(residual**2)))
    denominator = float(np.sum((true - np.mean(true)) ** 2))
    r2 = (
        float(1.0 - np.sum(residual**2) / denominator)
        if denominator > 1e-12
        else float("nan")
    )
    metrics = {
        "mae": mae,
        "rmse": rmse,
        "r2": r2,
        "nlpd": "",
        "coverage_68": "",
        "coverage_95": "",
        "mean_posterior_std": "",
    }
    if std is not None:
        std = np.maximum(np.asarray(std, dtype=np.float64), 1e-9)
        variance = std**2
        metrics.update(
            {
                "nlpd": float(
                    np.mean(
                        0.5 * np.log(2 * math.pi * variance)
                        + 0.5 * residual**2 / variance
                    )
                ),
                "coverage_68": float(np.mean(np.abs(residual) <= std)),
                "coverage_95": float(np.mean(np.abs(residual) <= 1.96 * std)),
                "mean_posterior_std": float(np.mean(std)),
            }
        )
    return metrics


def severity_probability(mean, std, threshold):
    std = np.maximum(np.asarray(std, dtype=np.float64), 1e-9)
    return ndtr((np.asarray(mean) - threshold) / std)


def weighted_centroid(coords, weights):
    weights = np.asarray(weights, dtype=np.float64)
    total = float(np.sum(weights))
    if total <= 1e-12:
        return None
    return np.sum(np.asarray(coords) * weights[:, None], axis=0) / total


def direction_from_descriptor(
    coords,
    centroid,
    gap_area_fraction,
    min_gap_area_fraction,
    global_gap_area_fraction,
    center_tolerance,
):
    if centroid is None or gap_area_fraction < min_gap_area_fraction:
        return "good_contact"
    if gap_area_fraction >= global_gap_area_fraction:
        return "global"
    minimum = np.min(coords, axis=0)
    span = np.ptp(coords, axis=0)
    normalized = (centroid - minimum) / np.maximum(span, 1e-9)
    offset = normalized - 0.5
    if np.max(np.abs(offset)) < center_tolerance:
        return "unclear_center"
    if abs(offset[0]) >= abs(offset[1]):
        return "right" if offset[0] > 0 else "left"
    return "top" if offset[1] > 0 else "bottom"


def describe_reference_field(coords, severity, evaluation_config):
    threshold = float(evaluation_config["severity_threshold"])
    excess = np.maximum(np.asarray(severity) - threshold, 0.0)
    gap_mask = np.asarray(severity) > threshold
    area = float(np.mean(gap_mask))
    centroid = weighted_centroid(coords, excess)
    direction = direction_from_descriptor(
        coords,
        centroid,
        area,
        float(evaluation_config["min_gap_area_fraction"]),
        float(evaluation_config["global_gap_area_fraction"]),
        float(evaluation_config["center_tolerance"]),
    )
    peak_index = int(np.argmax(severity))
    return {
        "centroid": centroid,
        "direction": direction,
        "gap_area_fraction": area,
        "peak": np.asarray(coords[peak_index], dtype=np.float64),
        "weights": excess,
        "probability": gap_mask.astype(np.float64),
    }


def describe_predicted_field(coords, mean, std, evaluation_config):
    threshold = float(evaluation_config["severity_threshold"])
    probability_cutoff = float(evaluation_config["gap_probability_cutoff"])
    if std is None:
        probability = (np.asarray(mean) > threshold).astype(np.float64)
    else:
        probability = severity_probability(mean, std, threshold)
    credible_mask = probability >= probability_cutoff
    weights = np.where(credible_mask, probability, 0.0)
    area = float(np.mean(credible_mask))
    centroid = weighted_centroid(coords, weights)
    direction = direction_from_descriptor(
        coords,
        centroid,
        area,
        float(evaluation_config["min_gap_area_fraction"]),
        float(evaluation_config["global_gap_area_fraction"]),
        float(evaluation_config["center_tolerance"]),
    )
    peak_index = int(np.argmax(mean))
    return {
        "centroid": centroid,
        "direction": direction,
        "gap_area_fraction": area,
        "peak": np.asarray(coords[peak_index], dtype=np.float64),
        "weights": weights,
        "probability": probability,
        "credible_region_fraction": area,
    }


def direction_axis(direction):
    if direction in {"left", "right"}:
        return "roll"
    if direction in {"top", "bottom"}:
        return "pitch"
    return direction


def descriptor_comparison(reference, predicted):
    if reference["centroid"] is None or predicted["centroid"] is None:
        centroid_error = ""
    else:
        centroid_error = float(
            np.linalg.norm(reference["centroid"] - predicted["centroid"])
        )
    same_direction = int(reference["direction"] == predicted["direction"])
    axis_agreement = int(
        direction_axis(reference["direction"])
        == direction_axis(predicted["direction"])
    )
    false_safe = int(
        reference["direction"] != "good_contact"
        and predicted["direction"] == "good_contact"
    )
    wrong_direction = int(
        reference["direction"] in {"left", "right", "top", "bottom"}
        and predicted["direction"] != reference["direction"]
    )
    return {
        "centroid_error_mm": centroid_error,
        "same_direction": same_direction,
        "roll_pitch_axis_agreement": axis_agreement,
        "false_safe": false_safe,
        "wrong_direction": wrong_direction,
    }


def evaluate_reconstruction(
    dataset,
    selection,
    method_name,
    reconstruction,
    evaluation_config,
):
    heldout = selection["heldout_indices"]
    true = dataset["severity"][heldout]
    mean = reconstruction["mean"]
    std = reconstruction["std"]
    metrics = regression_metrics(
        true,
        mean[heldout],
        std[heldout] if std is not None else None,
    )
    reference = describe_reference_field(
        dataset["coords"], dataset["severity"], evaluation_config
    )
    predicted = describe_predicted_field(
        dataset["coords"], mean, std, evaluation_config
    )
    comparison = descriptor_comparison(reference, predicted)
    if std is None:
        hidden_risk_max = ""
        hidden_risk_q95 = ""
    else:
        probability = predicted["probability"][heldout]
        hidden_risk_max = float(np.max(probability))
        hidden_risk_q95 = float(np.quantile(probability, 0.95))
    metadata = dataset.get("metadata", {})
    return {
        "scan_id": dataset["scan_id"],
        "source_file": dataset["source_file"],
        "date_folder": metadata.get("date_folder", ""),
        "patient_id": metadata.get("patient_id", ""),
        "region_type": metadata.get("region_type", ""),
        "target": dataset["target"],
        "pattern": selection["pattern_name"],
        "line_count": selection["num_selected_lines"],
        "full_line_count": len(dataset["line_summary"]),
        "lines_used": selection["num_selected_lines"],
        "percentage_of_full_scan": (
            100.0
            * selection["num_selected_lines"]
            / len(dataset["line_summary"])
        ),
        "estimated_time_fraction": (
            selection["num_selected_lines"] / len(dataset["line_summary"])
        ),
        "selected_line_ids": ";".join(
            str(int(value)) for value in selection["selected_line_ids"]
        ),
        "train_point_count": len(selection["selected_indices"]),
        "heldout_point_count": len(heldout),
        "method": method_name,
        **metrics,
        "severity_threshold": evaluation_config["severity_threshold"],
        "reference_gap_area_fraction": reference["gap_area_fraction"],
        "predicted_gap_area_fraction": predicted["gap_area_fraction"],
        "reference_centroid_x": ""
        if reference["centroid"] is None
        else float(reference["centroid"][0]),
        "reference_centroid_y": ""
        if reference["centroid"] is None
        else float(reference["centroid"][1]),
        "predicted_centroid_x": ""
        if predicted["centroid"] is None
        else float(predicted["centroid"][0]),
        "predicted_centroid_y": ""
        if predicted["centroid"] is None
        else float(predicted["centroid"][1]),
        "reference_peak_x": float(reference["peak"][0]),
        "reference_peak_y": float(reference["peak"][1]),
        "predicted_peak_x": float(predicted["peak"][0]),
        "predicted_peak_y": float(predicted["peak"][1]),
        "peak_location_error_mm": float(
            np.linalg.norm(reference["peak"] - predicted["peak"])
        ),
        "reference_direction": reference["direction"],
        "predicted_direction": predicted["direction"],
        **comparison,
        "hidden_gap_risk_max": hidden_risk_max,
        "hidden_gap_risk_q95": hidden_risk_q95,
        "credible_region_fraction": predicted.get(
            "credible_region_fraction", predicted["gap_area_fraction"]
        ),
        "kernel_parameters": json.dumps(reconstruction["parameters"]),
    }


def save_gp_output(
    path,
    dataset,
    selection,
    reconstruction,
    evaluation_config,
):
    path = Path(path)
    path.parent.mkdir(parents=True, exist_ok=True)
    probability = severity_probability(
        reconstruction["mean"],
        reconstruction["std"],
        float(evaluation_config["severity_threshold"]),
    )
    np.savez_compressed(
        path,
        scan_id=dataset["scan_id"],
        target=dataset["target"],
        pattern_name=selection["pattern_name"],
        num_selected_lines=selection["num_selected_lines"],
        selected_line_ids=selection["selected_line_ids"],
        selected_indices=selection["selected_indices"],
        heldout_indices=selection["heldout_indices"],
        query_coords=dataset["coords"].astype(np.float32),
        full_measured_severity=dataset["severity"].astype(np.float32),
        train_coords=dataset["coords"][selection["selected_indices"]].astype(
            np.float32
        ),
        train_severity=dataset["severity"][selection["selected_indices"]].astype(
            np.float32
        ),
        heldout_coords=dataset["coords"][selection["heldout_indices"]].astype(
            np.float32
        ),
        heldout_severity=dataset["severity"][
            selection["heldout_indices"]
        ].astype(np.float32),
        posterior_mean=reconstruction["mean"].astype(np.float32),
        posterior_std=reconstruction["std"].astype(np.float32),
        gap_probability=probability.astype(np.float32),
        kernel_after_fit=json.dumps(reconstruction["parameters"]),
    )


def aggregate_rows(rows):
    groups = {}
    for row in rows:
        key = (row["pattern"], int(row["line_count"]), row["method"])
        groups.setdefault(key, []).append(row)
    summary = []
    for (pattern, line_count, method), group in sorted(groups.items()):
        def values(name):
            return np.asarray(
                [
                    float(row[name])
                    for row in group
                    if row.get(name, "") not in {"", None}
                    and np.isfinite(float(row[name]))
                ],
                dtype=np.float64,
            )

        rmse = values("rmse")
        mae = values("mae")
        r2 = values("r2")
        centroid = values("centroid_error_mm")
        reference_centroid_rows = [
            row
            for row in group
            if row.get("reference_centroid_x", "") not in {"", None}
        ]
        centroid_pair_rows = [
            row
            for row in reference_centroid_rows
            if row.get("predicted_centroid_x", "") not in {"", None}
        ]
        direction = values("same_direction")
        axis = values("roll_pitch_axis_agreement")
        action_rows = [
            row
            for row in group
            if row.get("reference_direction") != "good_contact"
        ]
        directional_rows = [
            row
            for row in group
            if row.get("reference_direction")
            in {"left", "right", "top", "bottom"}
        ]
        false_safe = np.asarray(
            [float(row["false_safe"]) for row in action_rows],
            dtype=np.float64,
        )
        wrong_direction = np.asarray(
            [float(row["wrong_direction"]) for row in directional_rows],
            dtype=np.float64,
        )
        coverage95 = values("coverage_95")
        hidden_q95 = values("hidden_gap_risk_q95")
        full_lines = values("full_line_count")
        summary.append(
            {
                "pattern": pattern,
                "line_count": line_count,
                "method": method,
                "n_scans": len(group),
                "mean_scan_fraction": float(
                    np.mean(line_count / full_lines)
                ),
                "mean_rmse": float(np.mean(rmse)),
                "median_rmse": float(np.median(rmse)),
                "mean_mae": float(np.mean(mae)),
                "mean_r2": float(np.mean(r2)) if len(r2) else "",
                "mean_centroid_error_mm": float(np.mean(centroid))
                if len(centroid)
                else "",
                "median_centroid_error_mm": float(np.median(centroid))
                if len(centroid)
                else "",
                "n_reference_centroid": len(reference_centroid_rows),
                "n_centroid_pairs": len(centroid_pair_rows),
                "centroid_available_rate": (
                    len(centroid_pair_rows) / len(reference_centroid_rows)
                    if reference_centroid_rows
                    else ""
                ),
                "direction_agreement": float(np.mean(direction))
                if len(direction)
                else "",
                "roll_pitch_axis_agreement": float(np.mean(axis))
                if len(axis)
                else "",
                "n_reference_action": len(action_rows),
                "n_reference_directional": len(directional_rows),
                "false_safe_rate": float(np.mean(false_safe))
                if len(false_safe)
                else "",
                "wrong_direction_rate": float(np.mean(wrong_direction))
                if len(wrong_direction)
                else "",
                "coverage_95": float(np.mean(coverage95))
                if len(coverage95)
                else "",
                "mean_hidden_gap_risk_q95": float(np.mean(hidden_q95))
                if len(hidden_q95)
                else "",
            }
        )
    return summary
