#!/usr/bin/env python3
"""Train amplitude/phase GP kernels and replay a 4 mm outer-in route.

Raw THz waveforms are first interpolated onto a regular full-plane grid. The
frequency-domain amplitude and phase log-RMSE features from the original client
are then extracted at every grid pixel. Shared isotropic Matérn-5/2
hyperparameters are tuned by summed marginal likelihood across training scans.
Every training surface is augmented by 90/180/270-degree rotations to make the
directional assumption explicit. Leave-one-scan-out evaluation keeps every
tested full surface and all of its rotations out of its kernel training fold.
"""

import argparse
import csv
import json
import math
import sys
from dataclasses import dataclass
from pathlib import Path

import matplotlib

matplotlib.use("Agg")
import matplotlib.pyplot as plt
from matplotlib.colors import ListedColormap
import numpy as np
from scipy.interpolate import (
    LinearNDInterpolator,
    NearestNDInterpolator,
    RegularGridInterpolator,
)
from scipy.linalg import cho_factor, cho_solve
from scipy.optimize import minimize
from scipy.special import ndtr


PROJECT_ROOT = Path(__file__).resolve().parents[2]
SCRIPT_DIR = Path(__file__).resolve().parent
if str(SCRIPT_DIR) not in sys.path:
    sys.path.insert(0, str(SCRIPT_DIR))

from compare_original_client_outer_in import (  # noqa: E402
    centroid_to_grid_label,
    rectangular_spiral_vertices,
    sample_polyline,
)
from gp_common import fit_gp_predict, gp_kernel  # noqa: E402
from plot_hospital_original_client_comparison import (  # noqa: E402
    ORIGINAL_BASE_THRESHOLD,
    compute_waveform_maps,
    original_largest_cluster,
)
from plot_table_scan_surfaces import (  # noqa: E402
    intended_bounds,
    load_table_scan,
)

FORCE_PRIOR_DIR = (
    PROJECT_ROOT / "hospital_airgap_gp" / "force_prior_replay_table_scan2"
)
if str(FORCE_PRIOR_DIR) not in sys.path:
    sys.path.insert(0, str(FORCE_PRIOR_DIR))

from force_prior import (  # noqa: E402
    detect_contact_transient,
    directional_probability,
    read_force_bag,
)


FORCE_PRIOR_MINIMUM_XY_JUMP_SNR = 2.0
FORCE_PRIOR_MINIMUM_DIRECTION_CONCENTRATION = 0.90

DEFAULT_INPUT_DIRS = [PROJECT_ROOT / "table_scan", PROJECT_ROOT / "table_scan2"]
DEFAULT_OUTPUT_DIR = (
    PROJECT_ROOT
    / "hospital_airgap_gp"
    / "results"
    / "table_scan_gp_outer_in_qc_filtered"
)
DEFAULT_EXCLUSION_MANIFEST = (
    PROJECT_ROOT
    / "hospital_airgap_gp"
    / "configs"
    / "table_scan_exclusions.json"
)
FEATURES = ("amplitude_error_log", "phase_error_log")
METHODS = ("fixed", "tuned")
ROTATION_QUARTER_TURNS = (0, 1, 2, 3)
FIXED_KERNEL = {
    "lengthscale_x": 0.20,
    "lengthscale_y": 0.20,
    "signal_std": 1.0,
    "noise_std": 0.08,
}
KERNEL_BOUNDS = {
    "lengthscale_x": (0.03, 1.0),
    "lengthscale_y": (0.03, 1.0),
    "signal_std": (0.1, 3.0),
    "noise_std": (0.01, 0.8),
}
POLICIES = [
    {
        "name": "permissive",
        "minimum_distance_mm": 25.0,
        "stable_checkpoints": 1,
        "minimum_peak_probability": 0.90,
        "minimum_observed_air_points": 3,
        "centroid_tolerance_mm": 4.0,
    },
    {
        "name": "balanced",
        "minimum_distance_mm": 50.0,
        "stable_checkpoints": 2,
        "minimum_peak_probability": 0.95,
        "minimum_observed_air_points": 5,
        "centroid_tolerance_mm": 3.0,
    },
    {
        "name": "conservative",
        "minimum_distance_mm": 75.0,
        "stable_checkpoints": 2,
        "minimum_peak_probability": 0.975,
        "minimum_observed_air_points": 8,
        "centroid_tolerance_mm": 2.0,
    },
]


@dataclass
class SurfaceRecord:
    scan_id: str
    source_group: str
    source_path: Path
    angle_deg: float
    x_axis: np.ndarray
    y_axis: np.ndarray
    amplitude_error_log: np.ndarray
    phase_error_log: np.ndarray
    severity: np.ndarray
    air_mask: np.ndarray
    linear_valid_mask: np.ndarray
    surface_path: Path


def write_csv(path, rows, fieldnames=None):
    path = Path(path)
    path.parent.mkdir(parents=True, exist_ok=True)
    if fieldnames is None:
        fieldnames = list(rows[0].keys()) if rows else []
    with path.open("w", newline="") as stream:
        writer = csv.DictWriter(stream, fieldnames=fieldnames)
        writer.writeheader()
        writer.writerows(rows)


def checkpoint_centroid_rows(rows):
    fields = [
        "scan_id",
        "source_group",
        "angle_deg",
        "method",
        "checkpoint_index",
        "checkpoint",
        "distance_mm",
        "route_length_mm",
        "distance_fraction",
        "reference_centroid_x_mm",
        "reference_centroid_y_mm",
        "predicted_centroid_x_mm",
        "predicted_centroid_y_mm",
        "centroid_offset_x_mm",
        "centroid_offset_y_mm",
        "centroid_offset_distance_mm",
        "reference_air_fraction",
        "predicted_air_fraction",
        "mask_iou",
    ]
    return [{field: row[field] for field in fields} for row in rows]


def early_stop_centroid_rows(rows):
    fields = [
        "scan_id",
        "source_group",
        "angle_deg",
        "method",
        "policy",
        "early_stopped",
        "selected_checkpoint",
        "selected_distance_mm",
        "route_length_mm",
        "saved_distance_mm",
        "saved_distance_fraction",
        "reference_centroid_x_mm",
        "reference_centroid_y_mm",
        "gp_centroid_x_mm",
        "gp_centroid_y_mm",
        "centroid_offset_x_mm",
        "centroid_offset_y_mm",
        "centroid_offset_distance_mm",
        "mask_iou",
        "maximum_air_probability",
        "observed_air_points",
    ]
    return [{field: row[field] for field in fields} for row in rows]


def load_exclusion_manifest(path):
    if path is None:
        return {}, None
    path = Path(path).resolve()
    data = json.loads(path.read_text())
    entries = data.get("excluded_scans", [])
    exclusions = {}
    for entry in entries:
        key = (str(entry["source_group"]), str(entry["scan_id"]))
        if key in exclusions:
            raise ValueError(f"duplicate exclusion entry: {key}")
        exclusions[key] = dict(entry)
    return exclusions, path


def apply_quality_exclusions(records, exclusions):
    retained = []
    excluded = []
    matched = set()
    for record in records:
        key = (record.source_group, record.scan_id)
        entry = exclusions.get(key)
        if entry is None:
            retained.append(record)
            continue
        matched.add(key)
        excluded.append(
            {
                "source_group": record.source_group,
                "scan_id": record.scan_id,
                "angle_deg": record.angle_deg,
                "source_file": str(record.source_path),
                "reason": entry.get("reason", "quality_exclusion"),
                "evidence": entry.get("evidence", ""),
            }
        )
    unmatched = sorted(set(exclusions) - matched)
    if unmatched:
        missing = ", ".join(f"{group}/{scan_id}" for group, scan_id in unmatched)
        raise ValueError(f"exclusion manifest entries did not match inputs: {missing}")
    return retained, excluded


def full_plane_axes(bounds, spacing_mm):
    xmin, xmax, ymin, ymax = bounds
    nx = int(round((xmax - xmin) / spacing_mm)) + 1
    ny = int(round((ymax - ymin) / spacing_mm)) + 1
    x_axis = np.linspace(xmin, xmax, nx)
    y_axis = np.linspace(ymin, ymax, ny)
    xx, yy = np.meshgrid(x_axis, y_axis)
    query = np.column_stack([xx.ravel(), yy.ravel()])
    return x_axis, y_axis, xx, yy, query


def interpolate_waveforms_first(scan, grid_spacing_mm):
    """Interpolate raw waveforms before original-client feature extraction."""
    bounds = intended_bounds(scan["coords"], scan["requested_path"])
    x_axis, y_axis, xx, yy, query = full_plane_axes(bounds, grid_spacing_mm)
    try:
        linear = LinearNDInterpolator(
            scan["coords"], scan["waveforms"], fill_value=np.nan
        )
        grid_waveforms = np.asarray(linear(query), dtype=np.float64)
        linear_valid = np.isfinite(grid_waveforms).all(axis=1)
        interpolation = "linear_waveform_with_nearest_boundary_fill"
    except Exception:
        grid_waveforms = np.full(
            (len(query), scan["waveforms"].shape[1]), np.nan, dtype=np.float64
        )
        linear_valid = np.zeros(len(query), dtype=bool)
        interpolation = "nearest_waveform_fallback"

    if not np.all(linear_valid):
        nearest = NearestNDInterpolator(scan["coords"], scan["waveforms"])
        grid_waveforms[~linear_valid] = nearest(query[~linear_valid])
    if not np.isfinite(grid_waveforms).all():
        raise ValueError("waveform interpolation left non-finite values")

    maps = compute_waveform_maps(
        grid_waveforms, scan["reference"], scan["time"], chunk_size=256
    )
    return {
        "x_axis": x_axis,
        "y_axis": y_axis,
        "amplitude_error_log": maps["amplitude_error_log"].reshape(xx.shape),
        "phase_error_log": maps["phase_error_log"].reshape(xx.shape),
        "severity": maps["severity"].reshape(xx.shape),
        "air_mask": maps["air_flags"].reshape(xx.shape),
        "linear_valid_mask": linear_valid.reshape(xx.shape),
        "interpolation": interpolation,
        "bounds": bounds,
    }


def preprocess_scans(input_dirs, output_dir, grid_spacing_mm):
    surface_dir = Path(output_dir) / "preprocessed_surfaces"
    surface_dir.mkdir(parents=True, exist_ok=True)
    records = []
    skipped = []
    for input_dir in input_dirs:
        input_dir = Path(input_dir).resolve()
        group = input_dir.name
        for source_path in sorted(input_dir.glob("*.npz")):
            try:
                scan, metadata = load_table_scan(source_path)
                if scan is None:
                    skipped.append(
                        {
                            "source_group": group,
                            "source_file": str(source_path),
                            "reason": "missing:" + ",".join(metadata["missing_keys"]),
                        }
                    )
                    continue
                surface = interpolate_waveforms_first(scan, grid_spacing_mm)
                scan_id = source_path.stem
                surface_path = surface_dir / f"{group}__{scan_id}__surface.npz"
                np.savez_compressed(
                    surface_path,
                    x_axis=surface["x_axis"].astype(np.float32),
                    y_axis=surface["y_axis"].astype(np.float32),
                    amplitude_error_log=surface["amplitude_error_log"].astype(
                        np.float32
                    ),
                    phase_error_log=surface["phase_error_log"].astype(np.float32),
                    severity=surface["severity"].astype(np.float32),
                    air_mask=surface["air_mask"].astype(np.uint8),
                    linear_valid_mask=surface["linear_valid_mask"].astype(np.uint8),
                    source_file=np.asarray(str(source_path)),
                    source_group=np.asarray(group),
                    angle_deg=np.float32(scan["angle_deg"]),
                    interpolation=np.asarray(surface["interpolation"]),
                    preprocessing_order=np.asarray(
                        "raw_waveform_interpolation_then_original_client_features"
                    ),
                )
                records.append(
                    SurfaceRecord(
                        scan_id=scan_id,
                        source_group=group,
                        source_path=source_path,
                        angle_deg=float(scan["angle_deg"]),
                        x_axis=surface["x_axis"],
                        y_axis=surface["y_axis"],
                        amplitude_error_log=surface["amplitude_error_log"],
                        phase_error_log=surface["phase_error_log"],
                        severity=surface["severity"],
                        air_mask=surface["air_mask"],
                        linear_valid_mask=surface["linear_valid_mask"],
                        surface_path=surface_path,
                    )
                )
                print(f"preprocessed: {group}/{source_path.name}")
            except Exception as exc:
                skipped.append(
                    {
                        "source_group": group,
                        "source_file": str(source_path),
                        "reason": f"{type(exc).__name__}: {exc}",
                    }
                )
    records.sort(key=lambda record: (record.source_group, record.angle_deg, record.scan_id))
    return records, skipped


def _validate_rotation_grid(records):
    shape = records[0].amplitude_error_log.shape
    if shape[0] != shape[1]:
        raise ValueError("90-degree augmentation requires a square surface grid")
    reference_x = records[0].x_axis
    reference_y = records[0].y_axis
    if not np.allclose(reference_x, reference_y):
        raise ValueError("90-degree augmentation requires identical X/Y axes")
    for record in records:
        if record.amplitude_error_log.shape != shape:
            raise ValueError("all training surfaces must have the same shape")
        if not np.allclose(record.x_axis, reference_x) or not np.allclose(
            record.y_axis, reference_y
        ):
            raise ValueError("all training surfaces must share the same X/Y grid")


FORCE_BAG_TOPICS = ("/force_xyz/biased", "/cartesian_wrench_tool_biased")


def _matching_force_bag(record):
    prefix = record.scan_id.removesuffix("_thz")
    directory = Path(record.source_path).parent
    # Older table_scan2 replay bags: "<prefix>_contact..._force_xyz.bag".
    # Newer live-topic captures: plain "<prefix>.bag".
    matches = sorted(directory.glob(f"{prefix}_contact*_force_xyz.bag"))
    if len(matches) == 1:
        return matches[0]
    matches = sorted(directory.glob(f"{prefix}.bag"))
    return matches[0] if len(matches) == 1 else None


def _read_force_trace(bag_path):
    """Try each known force topic/message layout in turn."""
    last_error = None
    for topic in FORCE_BAG_TOPICS:
        try:
            return read_force_bag(bag_path, topic=topic)
        except ValueError as error:
            last_error = error
    raise last_error


def force_prior_gap_directions(records):
    """scan_id -> gap_direction_image_xy for scans with a quality-gated force bag."""
    directions = {}
    for record in records:
        bag_path = _matching_force_bag(record)
        if bag_path is None:
            continue
        try:
            transient = detect_contact_transient(_read_force_trace(bag_path))
        except Exception as error:
            print(f"skipping force bag for {record.scan_id}: {error}")
            continue
        if (
            transient.xy_jump_snr < FORCE_PRIOR_MINIMUM_XY_JUMP_SNR
            or transient.settled_direction_concentration
            < FORCE_PRIOR_MINIMUM_DIRECTION_CONCENTRATION
        ):
            continue
        directions[record.scan_id] = transient.gap_direction_image_xy
    return directions


def fit_force_prior_slopes(records, gap_direction=(0.0, 1.0)):
    """Pooled centered-least-squares feature-unit slope from table_scan (no-force) records."""
    training = [record for record in records if record.source_group == "table_scan"]
    if not training:
        raise RuntimeError(
            "no table_scan records available for force-prior slope calibration"
        )
    slopes = {}
    for feature in FEATURES:
        numerator = 0.0
        denominator = 0.0
        for record in training:
            xx, yy = np.meshgrid(record.x_axis, record.y_axis)
            coordinates = np.column_stack([xx.ravel(), yy.ravel()])
            bounds = (
                float(record.x_axis[0]),
                float(record.x_axis[-1]),
                float(record.y_axis[0]),
                float(record.y_axis[-1]),
            )
            relative = directional_probability(coordinates, gap_direction, bounds)
            values = np.asarray(getattr(record, feature), dtype=np.float64).ravel()
            centered_relative = relative - float(np.mean(relative))
            centered_values = values - float(np.mean(values))
            numerator += float(centered_relative @ centered_values)
            denominator += float(centered_relative @ centered_relative)
        slopes[feature] = numerator / denominator
    return slopes


def _training_matrix(
    records,
    feature,
    training_grid_size,
    rotation_quarter_turns=ROTATION_QUARTER_TURNS,
):
    _validate_rotation_grid(records)
    height, width = records[0].amplitude_error_log.shape
    y_indices = np.unique(
        np.rint(np.linspace(0, height - 1, training_grid_size)).astype(int)
    )
    x_indices = np.unique(
        np.rint(np.linspace(0, width - 1, training_grid_size)).astype(int)
    )
    xx, yy = np.meshgrid(records[0].x_axis, records[0].y_axis)
    coarse = np.ix_(y_indices, x_indices)
    valid = np.ones((len(y_indices), len(x_indices)), dtype=bool)
    for record in records:
        for quarter_turns in rotation_quarter_turns:
            rotated_valid = np.rot90(
                record.linear_valid_mask, k=quarter_turns
            )
            valid &= rotated_valid[coarse]
    if np.sum(valid) < 25:
        valid[:] = True

    coords = np.column_stack([xx[coarse][valid], yy[coarse][valid]])
    # Match fit_gp_predict(), which normalizes every online posterior against
    # the complete query plane rather than the subset retained for fitting.
    minimum = np.asarray(
        [records[0].x_axis[0], records[0].y_axis[0]], dtype=np.float64
    )
    span = np.asarray(
        [np.ptp(records[0].x_axis), np.ptp(records[0].y_axis)],
        dtype=np.float64,
    )
    span[span < 1e-9] = 1.0
    normalized_coords = (coords - minimum) / span
    columns = []
    for record in records:
        surface = np.asarray(getattr(record, feature), dtype=np.float64)
        for quarter_turns in rotation_quarter_turns:
            values = np.rot90(surface, k=quarter_turns)[coarse][valid]
            std = float(np.std(values))
            if std < 1e-8:
                std = 1.0
            columns.append((values - np.mean(values)) / std)
    return normalized_coords, np.column_stack(columns), span


def inner_start_spiral_vertices(bounds, pitch_mm, inset_mm):
    """Same fixed start point as rectangular_spiral_vertices, but skips
    straight to an inset rectangle instead of tracing the outer rim first.
    """
    left, right, bottom, top = [float(value) for value in bounds]
    start = (left, top)
    inner_bounds = (left + inset_mm, right - inset_mm, bottom + inset_mm, top - inset_mm)
    inner_left, inner_right, inner_bottom, inner_top = inner_bounds
    if inner_right <= inner_left or inner_top <= inner_bottom:
        raise ValueError(
            "route_inset_mm too large for this domain: inset rectangle "
            "collapsed to zero or negative area"
        )
    inner_vertices = rectangular_spiral_vertices(inner_bounds, pitch_mm)
    return np.asarray([start] + [tuple(v) for v in inner_vertices], dtype=np.float64)


def _route_vertices(bounds, pitch_mm, route_inset_mm):
    if route_inset_mm <= 0:
        return rectangular_spiral_vertices(bounds, pitch_mm)
    return inner_start_spiral_vertices(bounds, pitch_mm, route_inset_mm)


def _training_route_matrix(
    records,
    feature,
    pitch_mm,
    route_spacing_mm,
    max_observations,
    gap_directions,
    slopes,
    force_prior_strength,
    route_inset_mm=0.0,
    rotation_quarter_turns=ROTATION_QUARTER_TURNS,
):
    """Sparse route-sampled coords/targets, mean-shifted by each scan's force prior.

    `records` must already be restricted to scans with a usable force bag
    (`gap_directions[record.scan_id]` for every record) -- there is no flat-mean
    fallback here.
    """
    _validate_rotation_grid(records)
    bounds = (
        float(records[0].x_axis[0]),
        float(records[0].x_axis[-1]),
        float(records[0].y_axis[0]),
        float(records[0].y_axis[-1]),
    )
    vertices = _route_vertices(bounds, pitch_mm, route_inset_mm)
    route_points, _ = sample_polyline(vertices, route_spacing_mm)
    route_points = route_points[
        evenly_subsample(np.arange(len(route_points), dtype=np.int64), max_observations)
    ]

    minimum = np.asarray(
        [records[0].x_axis[0], records[0].y_axis[0]], dtype=np.float64
    )
    span = np.asarray(
        [np.ptp(records[0].x_axis), np.ptp(records[0].y_axis)], dtype=np.float64
    )
    span[span < 1e-9] = 1.0
    normalized_coords = (route_points - minimum) / span

    columns = []
    for record in records:
        surface = np.asarray(getattr(record, feature), dtype=np.float64)
        xx, yy = np.meshgrid(record.x_axis, record.y_axis)
        relative_field = directional_probability(
            np.column_stack([xx.ravel(), yy.ravel()]),
            gap_directions[record.scan_id],
            bounds,
        ).reshape(surface.shape)
        for quarter_turns in rotation_quarter_turns:
            # Rotate the surface and the force-direction field with the same
            # np.rot90 call so the mean stays aligned with the target values
            # under rotation augmentation, regardless of rot90's sign convention.
            values = sample_surface(
                RegularGridInterpolator(
                    (record.y_axis, record.x_axis),
                    np.rot90(surface, k=quarter_turns),
                    method="linear",
                    bounds_error=False,
                    fill_value=None,
                ),
                route_points,
            )
            relative_sampled = sample_surface(
                RegularGridInterpolator(
                    (record.y_axis, record.x_axis),
                    np.rot90(relative_field, k=quarter_turns),
                    method="linear",
                    bounds_error=False,
                    fill_value=None,
                ),
                route_points,
            )
            mean_field = np.mean(values) + force_prior_strength * slopes[feature] * (
                relative_sampled - 0.5
            )
            residual = values - mean_field
            std = float(np.std(residual))
            if std < 1e-8:
                std = 1.0
            columns.append(residual / std)
    return normalized_coords, np.column_stack(columns), span


def shared_kernel_nll(log_parameters, coords, targets):
    lengthscale, signal_std, noise_std = np.exp(log_parameters)
    kernel = gp_kernel(
        coords, coords, lengthscale, lengthscale, signal_std**2
    )
    kernel.flat[:: len(coords) + 1] += noise_std**2 + 1e-6
    try:
        factor = cho_factor(kernel, lower=True, check_finite=False)
    except np.linalg.LinAlgError:
        return 1e12
    alpha = cho_solve(factor, targets, check_finite=False)
    log_det = 2.0 * np.sum(np.log(np.diag(factor[0])))
    scan_count = targets.shape[1]
    return float(
        0.5 * np.sum(targets * alpha)
        + 0.5 * scan_count * log_det
        + 0.5 * len(coords) * scan_count * math.log(2.0 * math.pi)
    )


def tune_shared_kernel(
    records,
    feature,
    pitch_mm,
    route_spacing_mm,
    max_observations,
    gap_directions,
    slopes,
    force_prior_strength,
    optimizer_maxiter,
    optimizer_restarts,
    route_inset_mm=0.0,
):
    coords, targets, physical_span = _training_route_matrix(
        records,
        feature,
        pitch_mm,
        route_spacing_mm,
        max_observations,
        gap_directions,
        slopes,
        force_prior_strength,
        route_inset_mm=route_inset_mm,
    )
    bounds = [
        tuple(np.log(KERNEL_BOUNDS["lengthscale_x"])),
        tuple(np.log(KERNEL_BOUNDS["signal_std"])),
        tuple(np.log(KERNEL_BOUNDS["noise_std"])),
    ]
    starts = [
        np.asarray([0.20, 1.0, 0.08]),
        np.asarray([0.10, 1.0, 0.20]),
        np.asarray([0.40, 1.5, 0.20]),
    ][: max(1, optimizer_restarts)]
    fixed_nll = shared_kernel_nll(np.log(starts[0]), coords, targets)
    results = []
    for start in starts:
        results.append(
            minimize(
                shared_kernel_nll,
                np.log(start),
                args=(coords, targets),
                method="L-BFGS-B",
                bounds=bounds,
                options={"maxiter": int(optimizer_maxiter)},
            )
        )
    finite = [result for result in results if np.isfinite(result.fun)]
    if not finite:
        raise RuntimeError(f"kernel optimization failed for {feature}")
    best = min(finite, key=lambda result: result.fun)
    parameters = np.exp(best.x)
    target_value_count = int(targets.size)
    return {
        "feature": feature,
        "lengthscale_x": float(parameters[0]),
        "lengthscale_y": float(parameters[0]),
        "signal_std": float(parameters[1]),
        "noise_std": float(parameters[2]),
        "lengthscale_x_mm": float(parameters[0] * physical_span[0]),
        "lengthscale_y_mm": float(parameters[0] * physical_span[1]),
        "kernel": "isotropic_matern_5_2",
        "rotation_augmentation_deg": "0;90;180;270",
        "rotation_copy_count_per_scan": len(ROTATION_QUARTER_TURNS),
        "optimizer_success": bool(best.success),
        "optimizer_message": str(best.message),
        "optimized_nll": float(best.fun),
        "fixed_nll": float(fixed_nll),
        "nll_improvement": float(fixed_nll - best.fun),
        "optimized_nll_per_target_value": float(best.fun / target_value_count),
        "fixed_nll_per_target_value": float(fixed_nll / target_value_count),
        "nll_improvement_per_target_value": float(
            (fixed_nll - best.fun) / target_value_count
        ),
        "training_scan_count": len(records),
        "augmented_surface_count": len(records) * len(ROTATION_QUARTER_TURNS),
        "training_point_count_per_scan": len(coords),
        "optimizer_evaluations": int(best.nfev),
        "optimize_kernel": True,
    }


def gp_config(parameters):
    config = {
        "lengthscale_x": float(parameters["lengthscale_x"]),
        "lengthscale_y": float(parameters["lengthscale_y"]),
        "signal_std": float(parameters["signal_std"]),
        "noise_std": float(parameters["noise_std"]),
        # Hyperparameters were optimized on training scans and are frozen here.
        "optimize_kernel": False,
    }
    if "target_mean" in parameters:
        config["target_mean"] = float(parameters["target_mean"])
    if "target_std" in parameters:
        config["target_std"] = float(parameters["target_std"])
    return config


def surface_interpolator(record, feature):
    values = np.asarray(getattr(record, feature), dtype=np.float64)
    return RegularGridInterpolator(
        (record.y_axis, record.x_axis),
        values,
        method="linear",
        bounds_error=False,
        fill_value=None,
    )


def sample_surface(interpolator, xy):
    xy = np.asarray(xy, dtype=np.float64)
    return np.asarray(interpolator(xy[:, [1, 0]]), dtype=np.float64)


def route_budgets(route_length, checkpoint_step):
    budgets = list(np.arange(checkpoint_step, route_length, checkpoint_step))
    if not budgets or route_length - budgets[-1] > 1e-6:
        budgets.append(route_length)
    return [float(value) for value in budgets]


def prefix_indices(cumulative_distance, budget):
    if budget >= cumulative_distance[-1] - 1e-9:
        return np.arange(len(cumulative_distance), dtype=np.int64)
    indices = np.flatnonzero(cumulative_distance <= budget)
    return indices if len(indices) >= 2 else np.arange(min(2, len(cumulative_distance)))


def evenly_subsample(indices, maximum):
    indices = np.asarray(indices, dtype=np.int64)
    if len(indices) <= maximum:
        return indices
    positions = np.rint(np.linspace(0, len(indices) - 1, maximum)).astype(int)
    return indices[positions]


def combine_feature_posteriors(
    amplitude_mean,
    amplitude_std,
    phase_mean,
    phase_std,
    base_threshold,
):
    amplitude_std = np.maximum(np.asarray(amplitude_std), 1e-9)
    phase_std = np.maximum(np.asarray(phase_std), 1e-9)
    amplitude_air_probability = ndtr(
        (base_threshold - np.asarray(amplitude_mean)) / amplitude_std
    )
    phase_air_probability = ndtr(
        (base_threshold - np.asarray(phase_mean)) / phase_std
    )
    air_probability = 1.0 - (
        (1.0 - amplitude_air_probability) * (1.0 - phase_air_probability)
    )
    severity_mean = np.maximum(-np.asarray(amplitude_mean), -np.asarray(phase_mean))
    mean_rule_mask = (np.asarray(amplitude_mean) <= base_threshold) | (
        np.asarray(phase_mean) <= base_threshold
    )
    return {
        "amplitude_air_probability": amplitude_air_probability,
        "phase_air_probability": phase_air_probability,
        "air_probability": air_probability,
        "severity_mean": severity_mean,
        "probability_mask": air_probability >= 0.5,
        "mean_rule_mask": mean_rule_mask,
    }


def field_descriptor(coords, mask, global_fraction=0.35):
    mask = np.asarray(mask, dtype=bool)
    centroid, cluster, eps = original_largest_cluster(coords, mask)
    fraction = float(np.mean(mask))
    if centroid is None:
        label = "good_contact"
    elif fraction >= global_fraction:
        label = "global_gap"
    else:
        label = centroid_to_grid_label(centroid, coords)
    return {
        "centroid": centroid,
        "cluster": cluster,
        "eps": eps,
        "fraction": fraction,
        "label": label,
    }


def mask_metrics(true_mask, predicted_mask):
    true_mask = np.asarray(true_mask, dtype=bool)
    predicted_mask = np.asarray(predicted_mask, dtype=bool)
    intersection = int(np.sum(true_mask & predicted_mask))
    union = int(np.sum(true_mask | predicted_mask))
    true_count = int(np.sum(true_mask))
    predicted_count = int(np.sum(predicted_mask))
    precision = 1.0 if predicted_count == 0 and true_count == 0 else (
        intersection / predicted_count if predicted_count else 0.0
    )
    recall = 1.0 if true_count == 0 and predicted_count == 0 else (
        intersection / true_count if true_count else 0.0
    )
    f1 = (
        2.0 * precision * recall / (precision + recall)
        if precision + recall
        else 0.0
    )
    return {
        "mask_iou": 1.0 if union == 0 else intersection / union,
        "mask_accuracy": float(np.mean(true_mask == predicted_mask)),
        "mask_precision": precision,
        "mask_recall": recall,
        "mask_f1": f1,
    }


def rmse(true, predicted):
    return float(np.sqrt(np.mean((np.asarray(predicted) - np.asarray(true)) ** 2)))


def centroid_offsets(reference, predicted):
    if reference is None or predicted is None:
        return "", "", ""
    delta = np.asarray(predicted, dtype=np.float64) - np.asarray(
        reference, dtype=np.float64
    )
    return float(delta[0]), float(delta[1]), float(np.linalg.norm(delta))


def checkpoint_prediction(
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
    method,
    max_observations,
    base_threshold,
):
    traversed_indices = prefix_indices(cumulative_distance, budget)
    model_indices = evenly_subsample(traversed_indices, max_observations)
    observed_points = route_points[model_indices]
    amplitude_observed = amplitude_route[model_indices]
    phase_observed = phase_route[model_indices]
    amplitude_fit = fit_gp_predict(
        observed_points,
        amplitude_observed,
        query_coords,
        gp_config(parameters["amplitude_error_log"]),
    )
    phase_fit = fit_gp_predict(
        observed_points,
        phase_observed,
        query_coords,
        gp_config(parameters["phase_error_log"]),
    )
    combined = combine_feature_posteriors(
        amplitude_fit.mean,
        amplitude_fit.std,
        phase_fit.mean,
        phase_fit.std,
        base_threshold,
    )
    predicted_descriptor = field_descriptor(
        query_coords, combined["probability_mask"]
    )
    true_mask = (
        (true_amplitude <= base_threshold) | (true_phase <= base_threshold)
    )
    metrics = mask_metrics(true_mask, combined["probability_mask"])
    true_severity = np.maximum(-true_amplitude, -true_phase)
    traversed_amplitude = amplitude_route[traversed_indices]
    traversed_phase = phase_route[traversed_indices]
    traversed_air = (traversed_amplitude <= base_threshold) | (
        traversed_phase <= base_threshold
    )
    offset_x, offset_y, offset_distance = centroid_offsets(
        true_descriptor["centroid"], predicted_descriptor["centroid"]
    )
    row = {
        "scan_id": record.scan_id,
        "source_group": record.source_group,
        "angle_deg": record.angle_deg,
        "method": method,
        "checkpoint_index": "",
        "checkpoint": "",
        "distance_mm": float(min(budget, cumulative_distance[-1])),
        "route_length_mm": float(cumulative_distance[-1]),
        "distance_fraction": float(min(budget, cumulative_distance[-1]))
        / float(cumulative_distance[-1]),
        "traversed_route_points": len(traversed_indices),
        "model_observations": len(model_indices),
        "observed_air_points": int(np.sum(traversed_air)),
        "observed_peak_severity": float(
            np.max(np.maximum(-traversed_amplitude, -traversed_phase))
        ),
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
        "maximum_air_probability": float(np.max(combined["air_probability"])),
        "mean_air_probability": float(np.mean(combined["air_probability"])),
        "amplitude_rmse": rmse(true_amplitude, amplitude_fit.mean),
        "phase_rmse": rmse(true_phase, phase_fit.mean),
        "severity_rmse": rmse(true_severity, combined["severity_mean"]),
        "centroid_offset_x_mm": offset_x,
        "centroid_offset_y_mm": offset_y,
        "centroid_offset_distance_mm": offset_distance,
        # Kept as a compatibility alias for earlier result readers.
        "centroid_error_mm": offset_distance,
        "reference_centroid_x_mm": (
            "" if true_descriptor["centroid"] is None else true_descriptor["centroid"][0]
        ),
        "reference_centroid_y_mm": (
            "" if true_descriptor["centroid"] is None else true_descriptor["centroid"][1]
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
        "amplitude_coverage_95": float(
            np.mean(np.abs(amplitude_fit.mean - true_amplitude) <= 1.96 * amplitude_fit.std)
        ),
        "phase_coverage_95": float(
            np.mean(np.abs(phase_fit.mean - true_phase) <= 1.96 * phase_fit.std)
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
        **combined,
        "predicted_descriptor": predicted_descriptor,
        "model_points": observed_points,
    }
    return row, payload


def run_fold_predictions(
    record,
    tuned_parameters,
    pitch_mm,
    route_spacing_mm,
    checkpoint_step_mm,
    max_observations,
    base_threshold,
    route_inset_mm=0.0,
):
    xx, yy = np.meshgrid(record.x_axis, record.y_axis)
    query_coords = np.column_stack([xx.ravel(), yy.ravel()])
    true_amplitude = record.amplitude_error_log.ravel()
    true_phase = record.phase_error_log.ravel()
    true_mask = (true_amplitude <= base_threshold) | (true_phase <= base_threshold)
    true_descriptor = field_descriptor(query_coords, true_mask)
    bounds = (
        float(record.x_axis[0]),
        float(record.x_axis[-1]),
        float(record.y_axis[0]),
        float(record.y_axis[-1]),
    )
    vertices = _route_vertices(bounds, pitch_mm, route_inset_mm)
    route_points, cumulative_distance = sample_polyline(vertices, route_spacing_mm)
    amplitude_route = sample_surface(
        surface_interpolator(record, "amplitude_error_log"), route_points
    )
    phase_route = sample_surface(
        surface_interpolator(record, "phase_error_log"), route_points
    )
    budgets = route_budgets(float(cumulative_distance[-1]), checkpoint_step_mm)
    parameter_sets = {
        "fixed": {
            feature: {**FIXED_KERNEL, "feature": feature} for feature in FEATURES
        },
        "tuned": tuned_parameters,
    }
    rows = []
    payloads = {}
    for method in METHODS:
        for checkpoint_index, budget in enumerate(budgets, start=1):
            row, payload = checkpoint_prediction(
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
                parameter_sets[method],
                method,
                max_observations,
                base_threshold,
            )
            row["checkpoint_index"] = checkpoint_index
            row["checkpoint"] = (
                "full"
                if budget >= cumulative_distance[-1] - 1e-6
                else str(int(round(budget)))
            )
            rows.append(row)
            payloads[(method, checkpoint_index)] = payload
    context = {
        "query_coords": query_coords,
        "true_amplitude": true_amplitude,
        "true_phase": true_phase,
        "true_severity": np.maximum(-true_amplitude, -true_phase),
        "true_mask": true_mask,
        "true_descriptor": true_descriptor,
        "route_points": route_points,
        "cumulative_distance": cumulative_distance,
    }
    return rows, payloads, context


def _row_centroid(row):
    if row["predicted_centroid_x_mm"] == "":
        return None
    return np.asarray(
        [row["predicted_centroid_x_mm"], row["predicted_centroid_y_mm"]],
        dtype=np.float64,
    )


def apply_early_stop_policy(rows, policy):
    ordered = sorted(rows, key=lambda row: int(row["checkpoint_index"]))
    stable_count = 0
    previous_centroid = None
    selected = None
    for row in ordered:
        centroid = _row_centroid(row)
        candidate = (
            float(row["distance_mm"]) >= float(policy["minimum_distance_mm"])
            and float(row["maximum_air_probability"])
            >= float(policy["minimum_peak_probability"])
            and int(row["observed_air_points"])
            >= int(policy["minimum_observed_air_points"])
            and centroid is not None
        )
        stable = False
        if candidate and previous_centroid is not None:
            movement = float(np.linalg.norm(centroid - previous_centroid))
            stable = movement <= float(policy["centroid_tolerance_mm"])
        if candidate and (previous_centroid is None or stable):
            stable_count += 1
        elif candidate:
            stable_count = 1
        else:
            stable_count = 0
        previous_centroid = centroid if candidate else None
        if stable_count >= int(policy["stable_checkpoints"]):
            selected = row
            break

    if selected is None:
        selected = ordered[-1]
    early = float(selected["distance_mm"]) < float(selected["route_length_mm"]) - 1e-6
    reference_gap = selected["reference_label"] != "good_contact"
    predicted_gap = selected["predicted_label"] != "good_contact"
    exact_correct = selected["reference_label"] == selected["predicted_label"]
    binary_correct = reference_gap == predicted_gap
    return {
        "scan_id": selected["scan_id"],
        "source_group": selected["source_group"],
        "angle_deg": selected["angle_deg"],
        "method": selected["method"],
        "policy": policy["name"],
        "reference_label": selected["reference_label"],
        "selected_label": selected["predicted_label"],
        "early_stopped": int(early),
        "selected_checkpoint_index": selected["checkpoint_index"],
        "selected_checkpoint": selected["checkpoint"],
        "selected_distance_mm": selected["distance_mm"],
        "route_length_mm": selected["route_length_mm"],
        "saved_distance_mm": float(selected["route_length_mm"])
        - float(selected["distance_mm"]),
        "saved_distance_fraction": 1.0
        - float(selected["distance_mm"]) / float(selected["route_length_mm"]),
        "binary_correct": int(binary_correct),
        "exact_label_correct": int(exact_correct),
        "false_positive": int(not reference_gap and predicted_gap),
        "missed_gap": int(reference_gap and not predicted_gap),
        "false_early_stop": int(early and not reference_gap),
        "binary_incorrect_early_stop": int(early and not binary_correct),
        "incorrect_early_stop": int(early and not exact_correct),
        "wrong_location_early_stop": int(
            early and reference_gap and predicted_gap and not exact_correct
        ),
        "centroid_error_mm": selected["centroid_error_mm"],
        "reference_centroid_x_mm": selected["reference_centroid_x_mm"],
        "reference_centroid_y_mm": selected["reference_centroid_y_mm"],
        "gp_centroid_x_mm": selected["predicted_centroid_x_mm"],
        "gp_centroid_y_mm": selected["predicted_centroid_y_mm"],
        "centroid_offset_x_mm": selected["centroid_offset_x_mm"],
        "centroid_offset_y_mm": selected["centroid_offset_y_mm"],
        "centroid_offset_distance_mm": selected[
            "centroid_offset_distance_mm"
        ],
        "mask_iou": selected["mask_iou"],
        "maximum_air_probability": selected["maximum_air_probability"],
        "observed_air_points": selected["observed_air_points"],
        "minimum_distance_mm": policy["minimum_distance_mm"],
        "stable_checkpoints": policy["stable_checkpoints"],
        "minimum_peak_probability": policy["minimum_peak_probability"],
        "minimum_observed_air_points": policy["minimum_observed_air_points"],
        "centroid_tolerance_mm": policy["centroid_tolerance_mm"],
    }


def mean_field(rows, field):
    values = [float(row[field]) for row in rows if row[field] not in {"", None}]
    return float(np.mean(values)) if values else ""


def median_field(rows, field):
    values = [float(row[field]) for row in rows if row[field] not in {"", None}]
    return float(np.median(values)) if values else ""


def percentile_field(rows, field, percentile):
    values = [float(row[field]) for row in rows if row[field] not in {"", None}]
    return float(np.percentile(values, percentile)) if values else ""


def summarize_checkpoints(rows):
    groups = {}
    for row in rows:
        groups.setdefault((row["method"], row["checkpoint_index"]), []).append(row)
    output = []
    for (method, checkpoint_index), group in sorted(groups.items()):
        output.append(
            {
                "method": method,
                "checkpoint_index": checkpoint_index,
                "checkpoint": group[0]["checkpoint"],
                "mean_distance_mm": mean_field(group, "distance_mm"),
                "mean_distance_fraction": mean_field(group, "distance_fraction"),
                "n_scans": len(group),
                "binary_accuracy": mean_field(group, "binary_correct"),
                "exact_label_accuracy": mean_field(group, "exact_label_correct"),
                "mean_mask_iou": mean_field(group, "mask_iou"),
                "mean_mask_f1": mean_field(group, "mask_f1"),
                "mean_amplitude_rmse": mean_field(group, "amplitude_rmse"),
                "mean_phase_rmse": mean_field(group, "phase_rmse"),
                "mean_severity_rmse": mean_field(group, "severity_rmse"),
                "centroid_pair_count": sum(
                    row["centroid_offset_distance_mm"] not in {"", None}
                    for row in group
                ),
                "mean_centroid_offset_x_mm": mean_field(
                    group, "centroid_offset_x_mm"
                ),
                "mean_centroid_offset_y_mm": mean_field(
                    group, "centroid_offset_y_mm"
                ),
                "mean_centroid_offset_distance_mm": mean_field(
                    group, "centroid_offset_distance_mm"
                ),
                "median_centroid_error_mm": median_field(group, "centroid_error_mm"),
                "p90_centroid_offset_distance_mm": percentile_field(
                    group, "centroid_offset_distance_mm", 90
                ),
                "mean_amplitude_coverage_95": mean_field(
                    group, "amplitude_coverage_95"
                ),
                "mean_phase_coverage_95": mean_field(group, "phase_coverage_95"),
            }
        )
    return output


def summarize_early_stop(rows):
    groups = {}
    for row in rows:
        groups.setdefault((row["method"], row["policy"]), []).append(row)
    output = []
    for (method, policy), group in sorted(groups.items()):
        output.append(
            {
                "method": method,
                "policy": policy,
                "n_scans": len(group),
                "early_stop_count": int(
                    np.sum([int(row["early_stopped"]) for row in group])
                ),
                "early_stop_rate": mean_field(group, "early_stopped"),
                "mean_selected_distance_mm": mean_field(group, "selected_distance_mm"),
                "mean_saved_distance_mm": mean_field(group, "saved_distance_mm"),
                "mean_saved_distance_fraction": mean_field(
                    group, "saved_distance_fraction"
                ),
                "binary_accuracy": mean_field(group, "binary_correct"),
                "binary_correct_count": int(
                    np.sum([int(row["binary_correct"]) for row in group])
                ),
                "exact_label_accuracy": mean_field(group, "exact_label_correct"),
                "exact_label_correct_count": int(
                    np.sum([int(row["exact_label_correct"]) for row in group])
                ),
                "mean_mask_iou": mean_field(group, "mask_iou"),
                "centroid_pair_count": sum(
                    row["centroid_offset_distance_mm"] not in {"", None}
                    for row in group
                ),
                "mean_centroid_offset_x_mm": mean_field(
                    group, "centroid_offset_x_mm"
                ),
                "mean_centroid_offset_y_mm": mean_field(
                    group, "centroid_offset_y_mm"
                ),
                "mean_centroid_offset_distance_mm": mean_field(
                    group, "centroid_offset_distance_mm"
                ),
                "median_centroid_error_mm": median_field(group, "centroid_error_mm"),
                "p90_centroid_offset_distance_mm": percentile_field(
                    group, "centroid_offset_distance_mm", 90
                ),
                "false_positive_count": int(
                    np.sum([int(row["false_positive"]) for row in group])
                ),
                "missed_gap_count": int(
                    np.sum([int(row["missed_gap"]) for row in group])
                ),
                "false_early_stop_count": int(
                    np.sum([int(row["false_early_stop"]) for row in group])
                ),
                "binary_incorrect_early_stop_count": int(
                    np.sum(
                        [int(row["binary_incorrect_early_stop"]) for row in group]
                    )
                ),
                "incorrect_early_stop_count": int(
                    np.sum([int(row["incorrect_early_stop"]) for row in group])
                ),
                "wrong_location_early_stop_count": int(
                    np.sum([int(row["wrong_location_early_stop"]) for row in group])
                ),
            }
        )
    return output


def plot_kernel_parameters(fold_rows, final_parameters, output_path):
    figure, axes = plt.subplots(1, 2, figsize=(11, 4.8), constrained_layout=True)
    for axis, feature in zip(axes, FEATURES):
        rows = [row for row in fold_rows if row["feature"] == feature]
        x = np.arange(len(rows))
        axis.plot(
            x,
            [row["lengthscale_x_mm"] for row in rows],
            "o-",
            label="isotropic l",
        )
        final = final_parameters[feature]
        axis.axhline(final["lengthscale_x_mm"], color="C0", linestyle="--")
        axis.set_title(feature)
        axis.set_xlabel("Held-out scan fold")
        axis.set_ylabel("Length scale (mm)")
        axis.grid(alpha=0.25)
        axis.legend()
    figure.suptitle(
        "LOSO tuned isotropic Matérn-5/2 length scales (four rotations)"
    )
    figure.savefig(output_path, dpi=160, bbox_inches="tight")
    plt.close(figure)


def plot_checkpoint_summary(summary_rows, output_path):
    figure, axes = plt.subplots(2, 2, figsize=(12, 9), constrained_layout=True)
    fields = [
        ("mean_mask_iou", "Mean air-mask IoU"),
        ("median_centroid_error_mm", "Median centroid offset distance (mm)"),
        ("mean_centroid_offset_x_mm", "Mean signed centroid offset dx (mm)"),
        ("mean_centroid_offset_y_mm", "Mean signed centroid offset dy (mm)"),
    ]
    for axis, (field, title) in zip(axes.ravel(), fields):
        for method in METHODS:
            rows = sorted(
                [row for row in summary_rows if row["method"] == method],
                key=lambda row: int(row["checkpoint_index"]),
            )
            axis.plot(
                [row["mean_distance_mm"] for row in rows],
                [float(row[field]) if row[field] != "" else np.nan for row in rows],
                "o-",
                label=method,
            )
        axis.set_xlabel("Outer-in distance (mm)")
        axis.set_title(title)
        axis.grid(alpha=0.25)
        axis.legend()
    figure.suptitle("4 mm outer-in prediction versus route progress")
    figure.savefig(output_path, dpi=160, bbox_inches="tight")
    plt.close(figure)


def plot_early_stop_summary(summary_rows, output_path):
    policies = [policy["name"] for policy in POLICIES]
    figure, axes = plt.subplots(1, 3, figsize=(15, 4.8), constrained_layout=True)
    width = 0.35
    x = np.arange(len(policies))
    for offset, method in zip((-width / 2, width / 2), METHODS):
        lookup = {
            row["policy"]: row
            for row in summary_rows
            if row["method"] == method
        }
        axes[0].bar(
            x + offset,
            [lookup[policy]["mean_saved_distance_fraction"] for policy in policies],
            width,
            label=method,
        )
        axes[1].bar(
            x + offset,
            [lookup[policy]["median_centroid_error_mm"] for policy in policies],
            width,
            label=method,
        )
        axes[2].bar(
            x + offset,
            [
                lookup[policy]["p90_centroid_offset_distance_mm"]
                for policy in policies
            ],
            width,
            label=method,
        )
    for axis, title in zip(
        axes,
        (
            "Mean route distance saved",
            "Median centroid offset (mm)",
            "90th-percentile centroid offset (mm)",
        ),
    ):
        axis.set_xticks(x, policies, rotation=20)
        axis.set_title(title)
        axis.grid(axis="y", alpha=0.25)
        axis.legend()
    axes[0].set_ylim(0, 1.0)
    figure.suptitle("Early-stop distance versus continuous centroid offset")
    figure.savefig(output_path, dpi=160, bbox_inches="tight")
    plt.close(figure)


def plot_scan_prediction(
    record,
    context,
    selected_row,
    selected_payload,
    checkpoint_rows,
    output_path,
):
    xx, yy = np.meshgrid(record.x_axis, record.y_axis)
    shape = xx.shape
    true_severity = context["true_severity"].reshape(shape)
    true_mask = context["true_mask"].reshape(shape)
    predicted_severity = selected_payload["severity_mean"].reshape(shape)
    probability = selected_payload["air_probability"].reshape(shape)
    predicted_mask = selected_payload["probability_mask"].reshape(shape)
    route = context["route_points"]
    cumulative = context["cumulative_distance"]
    prefix = route[cumulative <= float(selected_row["selected_distance_mm"]) + 1e-9]
    vmax = float(np.percentile(np.concatenate([true_severity.ravel(), predicted_severity.ravel()]), 99))

    figure, axes = plt.subplots(2, 2, figsize=(14, 11), constrained_layout=True)
    reference_axis, prediction_axis, probability_axis, progress_axis = axes.ravel()
    reference_image = reference_axis.pcolormesh(
        xx, yy, true_severity, shading="auto", cmap="magma", vmin=0, vmax=vmax
    )
    reference_axis.contour(xx, yy, true_mask.astype(float), levels=[0.5], colors="cyan")
    reference_axis.plot(route[:, 0], route[:, 1], color="white", alpha=0.25, linewidth=0.7)
    reference_axis.plot(prefix[:, 0], prefix[:, 1], color="#00e5ff", linewidth=1.4)
    reference_centroid = context["true_descriptor"]["centroid"]
    if reference_centroid is not None:
        reference_axis.scatter(
            reference_centroid[0],
            reference_centroid[1],
            marker="X",
            c="#00e5ff",
            edgecolors="black",
            s=130,
            label="original-client centroid",
            zorder=5,
        )
        reference_axis.legend(loc="lower left")
    reference_axis.set_title("Original client on complete interpolated surface")

    prediction_axis.pcolormesh(
        xx,
        yy,
        predicted_severity,
        shading="auto",
        cmap="magma",
        vmin=0,
        vmax=vmax,
    )
    prediction_axis.contour(
        xx, yy, predicted_mask.astype(float), levels=[0.5], colors="cyan"
    )
    centroid = selected_payload["predicted_descriptor"]["centroid"]
    if centroid is not None:
        prediction_axis.scatter(
            centroid[0],
            centroid[1],
            marker="*",
            c="white",
            edgecolors="black",
            s=170,
            label="GP centroid",
            zorder=6,
        )
    if reference_centroid is not None:
        prediction_axis.scatter(
            reference_centroid[0],
            reference_centroid[1],
            marker="X",
            c="#00e5ff",
            edgecolors="black",
            s=130,
            label="original-client centroid",
            zorder=5,
        )
    if centroid is not None and reference_centroid is not None:
        delta = np.asarray(centroid) - np.asarray(reference_centroid)
        prediction_axis.arrow(
            reference_centroid[0],
            reference_centroid[1],
            delta[0],
            delta[1],
            color="#00e5ff",
            width=0.04,
            head_width=0.45,
            length_includes_head=True,
            zorder=4,
        )
        prediction_axis.legend(loc="lower left")
    prediction_axis.set_title(
        f"Tuned GP at {float(selected_row['selected_distance_mm']):.0f} mm | "
        f"dx={float(selected_row['centroid_offset_x_mm']):+.2f}, "
        f"dy={float(selected_row['centroid_offset_y_mm']):+.2f}, "
        f"distance={float(selected_row['centroid_offset_distance_mm']):.2f} mm"
        if selected_row["centroid_offset_distance_mm"] != ""
        else f"Tuned GP at {float(selected_row['selected_distance_mm']):.0f} mm | no centroid pair"
    )
    figure.colorbar(reference_image, ax=[reference_axis, prediction_axis], label="Severity")

    probability_image = probability_axis.pcolormesh(
        xx, yy, probability, shading="auto", cmap="viridis", vmin=0, vmax=1
    )
    probability_axis.contour(
        xx, yy, predicted_mask.astype(float), levels=[0.5], colors="white"
    )
    probability_axis.set_title("Predicted P(air by amplitude OR phase)")
    figure.colorbar(probability_image, ax=probability_axis, label="Air probability")

    ordered = sorted(checkpoint_rows, key=lambda row: int(row["checkpoint_index"]))
    distances = [float(row["distance_mm"]) for row in ordered]
    def offset_values(field):
        return [
            float(row[field]) if row[field] != "" else np.nan for row in ordered
        ]

    progress_axis.plot(
        distances,
        offset_values("centroid_offset_x_mm"),
        "o-",
        label="dx (GP - original)",
    )
    progress_axis.plot(
        distances,
        offset_values("centroid_offset_y_mm"),
        "s-",
        label="dy (GP - original)",
    )
    progress_axis.plot(
        distances,
        offset_values("centroid_offset_distance_mm"),
        "^-",
        label="offset distance",
    )
    progress_axis.axvline(
        float(selected_row["selected_distance_mm"]), color="black", linestyle="--", label="selected stop"
    )
    progress_axis.axhline(0.0, color="gray", linewidth=0.8)
    progress_axis.set_xlabel("Outer-in distance (mm)")
    progress_axis.set_ylabel("Centroid offset (mm)")
    progress_axis.set_title("GP centroid offset from original client")
    progress_axis.grid(alpha=0.25)
    progress_axis.legend()

    for axis in (reference_axis, prediction_axis, probability_axis):
        axis.set_xlim(record.x_axis[0], record.x_axis[-1])
        axis.set_ylim(record.y_axis[0], record.y_axis[-1])
        axis.set_aspect("equal", adjustable="box")
        axis.set_xlabel("Stage x (mm)")
        axis.set_ylabel("Stage y (mm)")
    figure.suptitle(
        f"{record.source_group}/{record.scan_id} | angle={record.angle_deg:g} deg | "
        "LOSO tuned kernels, balanced policy",
        fontsize=13,
    )
    Path(output_path).parent.mkdir(parents=True, exist_ok=True)
    figure.savefig(output_path, dpi=150, bbox_inches="tight")
    plt.close(figure)


def report_percent(value):
    return f"{float(value):.1%}"


def write_reports(
    output_dir,
    records,
    skipped,
    quality_excluded,
    final_parameters,
    checkpoint_summary,
    early_summary,
    route_length,
):
    checkpoint_lookup = {
        (row["method"], row["checkpoint"]): row for row in checkpoint_summary
    }
    early_lookup = {
        (row["method"], row["policy"]): row for row in early_summary
    }
    tuned_balanced = early_lookup[("tuned", "balanced")]
    fixed_balanced = early_lookup[("fixed", "balanced")]
    tuned_full = checkpoint_lookup[("tuned", "full")]
    fixed_full = checkpoint_lookup[("fixed", "full")]
    amplitude = final_parameters["amplitude_error_log"]
    phase = final_parameters["phase_error_log"]
    table_lines = []
    for method in METHODS:
        for policy in [policy["name"] for policy in POLICIES]:
            row = early_lookup[(method, policy)]
            table_lines.append(
                f"| {method} | {policy} | {row['early_stop_count']}/{row['n_scans']} | "
                f"{float(row['mean_selected_distance_mm']):.1f} | "
                f"{report_percent(row['mean_saved_distance_fraction'])} | "
                f"{row['centroid_pair_count']}/{row['n_scans']} | "
                f"{float(row['mean_centroid_offset_x_mm']):+.2f} | "
                f"{float(row['mean_centroid_offset_y_mm']):+.2f} | "
                f"{float(row['median_centroid_error_mm']):.2f} | "
                f"{float(row['p90_centroid_offset_distance_mm']):.2f} |"
            )
    policy_table = "\n".join(table_lines)
    policy_purpose_en = {
        "permissive": "earliest stop; accepts larger localization risk",
        "balanced": "default time/localization trade-off",
        "conservative": "prioritizes centroid stability over route saving",
    }
    policy_purpose_zh = {
        "permissive": "最早停止，接受更大的定位误差风险",
        "balanced": "默认的时间与定位误差折中",
        "conservative": "优先保证 centroid 稳定，牺牲路径节省",
    }
    policy_definition_lines_en = []
    policy_definition_lines_zh = []
    for policy in POLICIES:
        name = policy["name"]
        values = (
            f"{float(policy['minimum_distance_mm']):.0f}",
            f"{int(policy['stable_checkpoints'])}",
            f"{float(policy['minimum_peak_probability']):.3f}",
            f"{int(policy['minimum_observed_air_points'])}",
            f"{float(policy['centroid_tolerance_mm']):.1f}",
        )
        policy_definition_lines_en.append(
            f"| `{name}` | {policy_purpose_en[name]} | {values[0]} | "
            f"{values[1]} | {values[2]} | {values[3]} | {values[4]} |"
        )
        policy_definition_lines_zh.append(
            f"| `{name}` | {policy_purpose_zh[name]} | {values[0]} | "
            f"{values[1]} | {values[2]} | {values[3]} | {values[4]} |"
        )
    policy_definitions_en = "\n".join(policy_definition_lines_en)
    policy_definitions_zh = "\n".join(policy_definition_lines_zh)

    english = f"""# Table-Scan Amplitude/Phase GP and Outer-In Early Stopping

## One-Minute Conclusion

This experiment retains `{len(records)}` complete scans from `table_scan` and
`table_scan2`; `{len(quality_excluded)}` user-confirmed invalid acquisitions are
excluded from both training and evaluation. Raw 1504-sample waveforms are
interpolated first onto a 0.5 mm full-plane grid, then the original-client
amplitude and phase log-RMSE
features are extracted. Kernel optimization is enabled during training.

The primary endpoint is now a continuous centroid comparison, not 11-class
classification. The reference point is the largest-cluster centroid returned
by the original client on the complete interpolated surface. The GP point is
the centroid predicted from the outer-in prefix. Offsets are `GP - original`:
positive `dx` is rightward and positive `dy` is upward in stage coordinates.
This reference is algorithmic, not an independently measured physical truth.

All acquisitions tilt the probe toward image `-Y`. To prevent this known
direction from becoming an `X`/`Y` covariance preference, every training
surface contributes `0/90/180/270-degree` versions and the tuned Matérn-5/2
kernel is constrained to one isotropic length scale (`lx = ly`). Rotations of a
held-out scan never enter its fold. These deterministic rotations enforce
coordinate symmetry; they do not count as new physical acquisitions.

Leakage-free leave-one-scan-out evaluation tunes both kernels on the other
`{len(records) - 1}` scans before predicting each held-out scan. Under the
balanced policy, tuned GP saves
`{report_percent(tuned_balanced['mean_saved_distance_fraction'])}` of the
`{route_length:.1f} mm` route on average. Among
`{tuned_balanced['centroid_pair_count']}` scans with both centroids, mean signed
offset is `dx={float(tuned_balanced['mean_centroid_offset_x_mm']):+.2f} mm`,
`dy={float(tuned_balanced['mean_centroid_offset_y_mm']):+.2f} mm`; median and
90th-percentile offset distance are
`{float(tuned_balanced['median_centroid_error_mm']):.2f} mm` and
`{float(tuned_balanced['p90_centroid_offset_distance_mm']):.2f} mm`.

The fixed balanced baseline saves
`{report_percent(fixed_balanced['mean_saved_distance_fraction'])}` with median /
90th-percentile offset of
`{float(fixed_balanced['median_centroid_error_mm']):.2f} mm` /
`{float(fixed_balanced['p90_centroid_offset_distance_mm']):.2f} mm`. At the
complete 4 mm route, tuned versus fixed median centroid offset is
`{float(tuned_full['median_centroid_error_mm']):.2f} mm` versus
`{float(fixed_full['median_centroid_error_mm']):.2f} mm`; mean mask IoU is
`{float(tuned_full['mean_mask_iou']):.3f}` versus
`{float(fixed_full['mean_mask_iou']):.3f}`. Tuned amplitude/phase empirical 95%
coverage is `{report_percent(tuned_full['mean_amplitude_coverage_95'])}` /
`{report_percent(tuned_full['mean_phase_coverage_95'])}`.

## Exact Tuned Kernel Parameters

The final deployment artifact was tuned on all `{len(records)}` retained scans.
Coordinates were normalized over the 22 mm field, so physical length scale is
`l_normalized * 22 mm`. Feature targets were standardized per surface;
therefore `signal_std` and `noise_std` are in standardized feature units.

| Feature GP | `lx = ly` normalized | `lx = ly` mm | signal std | noise std | Optimized NLL | NLL / target | Evaluations |
|---|---:|---:|---:|---:|---:|---:|---:|
| amplitude log-RMSE | {amplitude['lengthscale_x']:.9f} | {amplitude['lengthscale_x_mm']:.9f} | {amplitude['signal_std']:.9f} | {amplitude['noise_std']:.9f} | {amplitude['optimized_nll']:.6f} | {amplitude['optimized_nll_per_target_value']:.9f} | {amplitude['optimizer_evaluations']} |
| phase log-RMSE | {phase['lengthscale_x']:.9f} | {phase['lengthscale_x_mm']:.9f} | {phase['signal_std']:.9f} | {phase['noise_std']:.9f} | {phase['optimized_nll']:.6f} | {phase['optimized_nll_per_target_value']:.9f} | {phase['optimizer_evaluations']} |

Both use an isotropic Matérn-5/2 kernel with jitter `1e-6`:

```text
r = sqrt((dx/l)^2 + (dy/l)^2)
k(r) = signal_std^2 * (1 + sqrt(5)r + 5r^2/3) * exp(-sqrt(5)r)
```

The fixed comparator uses `l=0.200000000` normalized (`4.400000000 mm`),
`signal_std=1.000000000`, and `noise_std=0.080000000` for both features.
Optimization reduced amplitude NLL from
`{amplitude['fixed_nll']:.6f}` to `{amplitude['optimized_nll']:.6f}` and phase
NLL from `{phase['fixed_nll']:.6f}` to `{phase['optimized_nll']:.6f}`. This is
training-objective improvement, not proof of better localization.

`trained_table_gp_kernel.json` contains these deployable hyperparameters. It
contains no reusable patient weights: a new scan still conditions a new GP
posterior on its own outer-in observations. Online re-optimization is disabled
after offline training.
The comparison figures use leakage-free LOSO tuning: each held-out scan uses
parameters fitted on the other `{len(records) - 1}` scans. Those fold-specific
values are recorded in `tables/fold_kernel_parameters.csv`; they are not the
same object as the final all-scan artifact above.

## Early-Stop Policies

| Model | Policy | Stops | Mean selected mm | Mean saved | Centroid pairs | Mean dx mm | Mean dy mm | Median distance mm | P90 distance mm |
|---|---|---:|---:|---:|---:|---:|---:|---:|---:|
{policy_table}

The three policy names are manually defined stopping-rule settings, not three
different trained models. All listed conditions must hold at a 25 mm
checkpoint; otherwise scanning continues.

| Policy | Meaning | Earliest distance (mm) | Consecutive qualifying checkpoints | Minimum peak probability | Minimum directly observed air-like points | Maximum centroid movement (mm) |
|---|---|---:|---:|---:|---:|---:|
{policy_definitions_en}

An observed air-like point is a route sample satisfying the original-client
rule `amplitude <= -1.5 OR phase <= -1.5`; it is not a GP-filled point. Peak
probability is the maximum combined air probability on the reconstructed 2D
plane. Centroid movement compares consecutive qualifying checkpoints. Because
`permissive` needs only one checkpoint, its configured 4 mm movement tolerance
does not affect its first stop.

### How to Read `figures/early_stop_tradeoff.png`

![Early-stop policy comparison](figures/early_stop_tradeoff.png)

- `fixed` and `tuned` are kernel choices; the three names on the x-axis are
  stopping policies applied to the same GP predictions.
- Left panel, mean route distance saved: higher is faster.
- Middle panel, median centroid offset from the complete-surface original
  client: lower is better.
- Right panel, P90 centroid offset: lower is better and describes the poorer
  end of the observed localization errors.
- `balanced` is the current default trade-off, not a claim of optimality.
  `conservative` waits longer for tighter stability. `permissive` saves most
  distance but has clearly larger tail error in this small dataset.

Signed means can cancel across scans, so median and P90 Euclidean distances are
the primary offset statistics.

## Interpretation Boundary

The original-client reference centroid is reconstructed from the same dense
zig-zag scan; it is not an independently measured physical centroid. The scans
are two acquisition batches from one table experiment, not independent
patients or materials. `table_scan2` 0/4/8 degrees are excluded by the QC
manifest. Early stopping remains a retrospective replay until tested
prospectively on the stage.
Because every measured tilt is toward `-Y`, performance on real `+Y/-X/+X`
gaps remains unverified despite the rotation-invariant kernel.

## Outputs

- `trained_table_gp_kernel.json`: final all-scan tuned kernel artifact
- `tables/fold_kernel_parameters.csv`: leakage-free fold parameters
- `tables/quality_excluded.csv`: user-confirmed invalid acquisitions
- `tables/checkpoint_predictions.csv`: every held-out checkpoint prediction
- `tables/centroid_offsets_by_checkpoint.csv`: GP-original offsets at each checkpoint
- `tables/early_stop_per_scan.csv`: policy outcome per scan
- `tables/centroid_offsets_at_early_stop.csv`: selected continuous offsets
- `figures/`: aggregate and per-scan prediction figures
- `preprocessed_surfaces/`: waveform-first amplitude/phase surfaces, including
  QC-excluded scans for diagnosis only; excluded IDs never enter fitting or evaluation
"""

    chinese = f"""# Table Scan Amplitude/Phase GP 与 Outer-In Early Stopping

## 一眼结论

本实验保留 `table_scan` 和 `table_scan2` 的 `{len(records)}` 个完整扫描，并从
训练和评估中排除 `{len(quality_excluded)}` 个由用户确认无效的采集。处理顺序严格
为：先把 1504 点 raw waveform 插值到 0.5 mm 全平面网格，再按
`air_gap_client_original` 提取 amplitude/phase log-RMSE。训练阶段已打开 kernel
hyperparameter optimization。

主要终点已改为连续 centroid 比较，不再是 11 分类。Reference point 是 original
client 在完整插值 surface 上返回的 largest-cluster centroid；GP point 是仅使用
outer-in prefix 预测出的 centroid。Offset 定义为 `GP - original`：`dx>0` 表示
stage 坐标中偏右，`dy>0` 表示偏上。该 reference 是算法结果，不是独立测得的物理
ground truth。

目前所有采集都把 probe 朝图中的 `-Y` 方向倾斜。为避免这个已知方向被 kernel
学成 `X/Y` 相关性偏好，每张训练 surface 都加入 `0/90/180/270 度`版本，同时将
Matérn-5/2 约束成单一各向同性长度尺度（`lx = ly`）。被留出的扫描及其所有旋转
版本均不会进入该 fold。旋转只是施加坐标旋转对称性，不算新的物理采集数据。

为防止数据泄漏，每次预测一张扫描时都只用另外 `{len(records) - 1}` 张调两个
kernel。Balanced policy 下，tuned GP 平均节省
`{report_percent(tuned_balanced['mean_saved_distance_fraction'])}` 的
`{route_length:.1f} mm` outer-in 路径。在同时具有两个 centroid 的
`{tuned_balanced['centroid_pair_count']}` 张扫描中，平均 signed offset 为
`dx={float(tuned_balanced['mean_centroid_offset_x_mm']):+.2f} mm`、
`dy={float(tuned_balanced['mean_centroid_offset_y_mm']):+.2f} mm`；offset distance
中位数和 90th percentile 分别是
`{float(tuned_balanced['median_centroid_error_mm']):.2f} mm` 和
`{float(tuned_balanced['p90_centroid_offset_distance_mm']):.2f} mm`。

Fixed balanced 平均节省
`{report_percent(fixed_balanced['mean_saved_distance_fraction'])}`，offset distance
中位数 / P90 为 `{float(fixed_balanced['median_centroid_error_mm']):.2f} mm` /
`{float(fixed_balanced['p90_centroid_offset_distance_mm']):.2f} mm`。走完整条 4 mm
路线后，tuned 与 fixed 的 centroid offset 中位数分别为
`{float(tuned_full['median_centroid_error_mm']):.2f} mm` 和
`{float(fixed_full['median_centroid_error_mm']):.2f} mm`；平均 mask IoU 为
`{float(tuned_full['mean_mask_iou']):.3f}` 和
`{float(fixed_full['mean_mask_iou']):.3f}`。Tuned amplitude/phase empirical 95%
coverage 为 `{report_percent(tuned_full['mean_amplitude_coverage_95'])}` /
`{report_percent(tuned_full['mean_phase_coverage_95'])}`。

## Tuned Kernel 精确参数

最终部署 artifact 使用全部 `{len(records)}` 张保留扫描调参。坐标按 22 mm 视野归一化，
所以物理长度尺度为 `l_normalized * 22 mm`。每张 surface 的 feature target 会单独
标准化，因此 `signal_std` 和 `noise_std` 是标准化 feature 单位。

| Feature GP | `lx = ly` normalized | `lx = ly` mm | signal std | noise std | Optimized NLL | NLL / target | Evaluations |
|---|---:|---:|---:|---:|---:|---:|---:|
| amplitude log-RMSE | {amplitude['lengthscale_x']:.9f} | {amplitude['lengthscale_x_mm']:.9f} | {amplitude['signal_std']:.9f} | {amplitude['noise_std']:.9f} | {amplitude['optimized_nll']:.6f} | {amplitude['optimized_nll_per_target_value']:.9f} | {amplitude['optimizer_evaluations']} |
| phase log-RMSE | {phase['lengthscale_x']:.9f} | {phase['lengthscale_x_mm']:.9f} | {phase['signal_std']:.9f} | {phase['noise_std']:.9f} | {phase['optimized_nll']:.6f} | {phase['optimized_nll_per_target_value']:.9f} | {phase['optimizer_evaluations']} |

两个 GP 都使用各向同性 Matérn-5/2 kernel，jitter 为 `1e-6`：

```text
r = sqrt((dx/l)^2 + (dy/l)^2)
k(r) = signal_std^2 * (1 + sqrt(5)r + 5r^2/3) * exp(-sqrt(5)r)
```

Fixed 对照对两个 feature 都使用 `l=0.200000000` normalized
（`4.400000000 mm`）、`signal_std=1.000000000`、
`noise_std=0.080000000`。调参后 amplitude NLL 从
`{amplitude['fixed_nll']:.6f}` 降到 `{amplitude['optimized_nll']:.6f}`，phase NLL 从
`{phase['fixed_nll']:.6f}` 降到 `{phase['optimized_nll']:.6f}`。这只是训练目标改善，
不能单独证明定位更准。

`trained_table_gp_kernel.json` 是使用全部 `{len(records)}` 张保留 surface 训练出的
最终 artifact。
它保存的是共享 kernel hyperparameters，不是可直接复用的 patient weights；新
扫描仍然需要用自身已经走过的 outer-in 数据建立 posterior。离线训练完成后，
在线预测不会再用测试 surface 调参。比较图使用无泄漏 LOSO tuning：每张 held-out
扫描都只用另外 `{len(records) - 1}` 张得到自己的 fold-specific 参数，记录在
`tables/fold_kernel_parameters.csv`。这些参数不是上面使用全部扫描得到的最终
artifact；泛化表现应看 LOSO route metrics，而不是 training NLL。

## Early-Stop Policies

| Model | Policy | Stops | Mean selected mm | Mean saved | Centroid pairs | Mean dx mm | Mean dy mm | Median distance mm | P90 distance mm |
|---|---|---:|---:|---:|---:|---:|---:|---:|---:|
{policy_table}

这三个名称是人工定义的停止规则，不是三个不同的训练模型。每到 25 mm checkpoint，
表中全部条件同时满足才允许停止；否则继续扫描。

| Policy | 含义 | 最早停止距离 (mm) | 连续合格 checkpoints | 最低 peak probability | 最少直接测得 air-like 点 | centroid 最大移动 (mm) |
|---|---|---:|---:|---:|---:|---:|
{policy_definitions_zh}

直接测得的 air-like 点是路径样本满足 original-client 规则
`amplitude <= -1.5 OR phase <= -1.5`，不是 GP 插值出来的点。Peak probability
是完整预测平面上的最大 combined air probability。Centroid movement 比较连续两个
合格 checkpoint。由于 `permissive` 只要求一个 checkpoint，它配置的 4 mm movement
tolerance 不会约束第一次停止。

### 如何阅读 `figures/early_stop_tradeoff.png`

![Early-stop policy 对比](figures/early_stop_tradeoff.png)

- `fixed` 和 `tuned` 表示 kernel 参数来源；横轴三个名称是施加在同一批 GP 预测上的
  early-stop 规则。
- 左图 Mean route distance saved：越高表示节省路径越多、越快。
- 中图 Median centroid offset：相对完整 surface original client 的中位定位偏差，
  越低越好。
- 右图 P90 centroid offset：较差一端的定位偏差，越低越好。
- `balanced` 是当前默认折中，并不表示已经证明最优；`conservative` 会多扫描一些来
  换取更严格的稳定性；`permissive` 节省最多，但当前小数据中的尾部误差明显更大。

Signed mean 可能在不同扫描间抵消，因此 centroid distance 的 median 和 P90 是主要
offset 指标。

## 解释边界

Original-client reference centroid 仍然来自同一次 dense zig-zag 的插值，不是
独立测得的物理 centroid。这些扫描来自同一个 table experiment 的两批采集，不是
独立病人或不同材料。`table_scan2` 的 0/4/8 度已通过 QC manifest 排除。
Early stopping 目前仍是 retrospective replay，正式节省时间需要下一次 stage
prospective scan 验证。
由于实测倾斜目前全部朝 `-Y`，即使 kernel 已保证旋转不偏置，在真实的
`+Y/-X/+X` air gap 上表现如何仍未得到验证。

## 输出

- `trained_table_gp_kernel.json`：全部扫描训练的最终 kernel artifact
- `tables/fold_kernel_parameters.csv`：每个无泄漏 fold 的 tuned parameters
- `tables/quality_excluded.csv`：用户确认无效并排除的采集
- `tables/checkpoint_predictions.csv`：每个 checkpoint 的预测
- `tables/centroid_offsets_by_checkpoint.csv`：每个 checkpoint 的 GP-original offset
- `tables/early_stop_per_scan.csv`：每张扫描的 early-stop 结果
- `tables/centroid_offsets_at_early_stop.csv`：最终选中点的连续 offset
- `figures/`：汇总图和逐扫描图
- `preprocessed_surfaces/`：waveform-first amplitude/phase surfaces；其中保留 QC 排除项仅供
  排查，排除 ID 不会进入训练或评估
"""
    output_dir = Path(output_dir)
    (output_dir / "README.md").write_text(english)
    (output_dir / "README_ZH.md").write_text(chinese)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument(
        "--input-dir",
        action="append",
        dest="input_dirs",
        help="Input directory; repeat for multiple batches",
    )
    parser.add_argument("--output-dir", default=str(DEFAULT_OUTPUT_DIR))
    parser.add_argument("--surface-grid-spacing-mm", type=float, default=0.5)
    parser.add_argument("--training-grid-size", type=int, default=17)
    parser.add_argument("--pitch-mm", type=float, default=4.0)
    parser.add_argument("--route-spacing-mm", type=float, default=0.5)
    parser.add_argument("--checkpoint-step-mm", type=float, default=25.0)
    parser.add_argument("--max-observations", type=int, default=192)
    parser.add_argument("--base-threshold", type=float, default=ORIGINAL_BASE_THRESHOLD)
    parser.add_argument("--optimizer-maxiter", type=int, default=80)
    parser.add_argument("--optimizer-restarts", type=int, default=2)
    parser.add_argument("--force-prior-strength", type=float, default=1.0)
    parser.add_argument(
        "--exclusion-manifest", default=str(DEFAULT_EXCLUSION_MANIFEST)
    )
    parser.add_argument(
        "--include-quality-excluded",
        action="store_true",
        help="Ignore the exclusion manifest; intended only for QC reproduction",
    )
    parser.add_argument("--no-figures", action="store_true")
    args = parser.parse_args()

    input_dirs = [Path(path).resolve() for path in (args.input_dirs or DEFAULT_INPUT_DIRS)]
    output_dir = Path(args.output_dir).resolve()
    table_dir = output_dir / "tables"
    figure_dir = output_dir / "figures"
    posterior_dir = output_dir / "selected_posteriors"
    for directory in (output_dir, table_dir, figure_dir, posterior_dir):
        directory.mkdir(parents=True, exist_ok=True)

    all_records, skipped = preprocess_scans(
        input_dirs, output_dir, args.surface_grid_spacing_mm
    )
    exclusions, exclusion_manifest_path = load_exclusion_manifest(
        args.exclusion_manifest
    )
    if args.include_quality_excluded:
        records = all_records
        quality_excluded = []
    else:
        records, quality_excluded = apply_quality_exclusions(
            all_records, exclusions
        )
    if len(records) < 3:
        raise RuntimeError(
            f"Need at least 3 retained complete scans; found {len(records)}"
        )
    write_csv(table_dir / "preprocessing_skipped.csv", skipped)
    write_csv(table_dir / "quality_excluded.csv", quality_excluded)

    force_prior_slopes = fit_force_prior_slopes(records)
    force_prior_directions = force_prior_gap_directions(records)
    force_prior_records = [
        record for record in records if record.scan_id in force_prior_directions
    ]
    if not force_prior_records:
        raise RuntimeError("no training scans have a usable force-prior bag")
    print(
        f"force-prior training set: {len(force_prior_records)}/{len(records)} scans "
        f"({', '.join(record.scan_id for record in force_prior_records)})"
    )

    fold_kernel_rows = []
    checkpoint_rows = []
    all_payloads = {}
    contexts = {}
    for fold_index, test_record in enumerate(records, start=1):
        training_records = [
            record for record in force_prior_records if record is not test_record
        ]
        tuned_parameters = {}
        for feature in FEATURES:
            parameters = tune_shared_kernel(
                training_records,
                feature,
                args.pitch_mm,
                args.route_spacing_mm,
                args.max_observations,
                force_prior_directions,
                force_prior_slopes,
                args.force_prior_strength,
                args.optimizer_maxiter,
                args.optimizer_restarts,
            )
            tuned_parameters[feature] = parameters
            fold_kernel_rows.append(
                {
                    "held_out_scan_id": test_record.scan_id,
                    "held_out_source_group": test_record.source_group,
                    "held_out_angle_deg": test_record.angle_deg,
                    "training_scan_ids": ";".join(
                        f"{record.source_group}/{record.scan_id}"
                        for record in training_records
                    ),
                    **parameters,
                }
            )
        rows, payloads, context = run_fold_predictions(
            test_record,
            tuned_parameters,
            args.pitch_mm,
            args.route_spacing_mm,
            args.checkpoint_step_mm,
            args.max_observations,
            args.base_threshold,
        )
        checkpoint_rows.extend(rows)
        contexts[test_record.scan_id] = context
        for key, value in payloads.items():
            all_payloads[(test_record.scan_id, *key)] = value
        print(f"[{fold_index}/{len(records)}] LOSO prediction: {test_record.scan_id}")

    early_rows = []
    for record in records:
        for method in METHODS:
            scan_method_rows = [
                row
                for row in checkpoint_rows
                if row["scan_id"] == record.scan_id and row["method"] == method
            ]
            for policy in POLICIES:
                early_rows.append(apply_early_stop_policy(scan_method_rows, policy))

    checkpoint_summary = summarize_checkpoints(checkpoint_rows)
    early_summary = summarize_early_stop(early_rows)
    final_parameters = {
        feature: tune_shared_kernel(
            force_prior_records,
            feature,
            args.pitch_mm,
            args.route_spacing_mm,
            args.max_observations,
            force_prior_directions,
            force_prior_slopes,
            args.force_prior_strength,
            args.optimizer_maxiter,
            max(args.optimizer_restarts, 3),
        )
        for feature in FEATURES
    }

    write_csv(table_dir / "fold_kernel_parameters.csv", fold_kernel_rows)
    write_csv(table_dir / "checkpoint_predictions.csv", checkpoint_rows)
    write_csv(
        table_dir / "centroid_offsets_by_checkpoint.csv",
        checkpoint_centroid_rows(checkpoint_rows),
    )
    write_csv(table_dir / "checkpoint_summary.csv", checkpoint_summary)
    write_csv(table_dir / "early_stop_per_scan.csv", early_rows)
    write_csv(
        table_dir / "centroid_offsets_at_early_stop.csv",
        early_stop_centroid_rows(early_rows),
    )
    write_csv(table_dir / "early_stop_summary.csv", early_summary)

    artifact = {
        "artifact_version": 1,
        "artifact_name": "table_scan_amplitude_phase_matern52",
        "artifact_type": "shared_gp_kernel_hyperparameters",
        "contains_fitted_weights": False,
        "training": {
            "scan_count": len(records),
            "available_complete_scan_count": len(all_records),
            "quality_excluded_scan_count": len(quality_excluded),
            "quality_exclusion_manifest": (
                None
                if exclusion_manifest_path is None
                else str(exclusion_manifest_path)
            ),
            "quality_excluded_scan_ids": [
                f"{row['source_group']}/{row['scan_id']}"
                for row in quality_excluded
            ],
            "input_groups": [str(path) for path in input_dirs],
            "preprocessing_order": (
                "raw_waveform_spatial_interpolation_then_original_client_features"
            ),
            "surface_grid_spacing_mm": args.surface_grid_spacing_mm,
            "training_route_pitch_mm": args.pitch_mm,
            "training_route_spacing_mm": args.route_spacing_mm,
            "training_max_observations": args.max_observations,
            "kernel": "isotropic_matern_5_2",
            "known_measured_tilt_direction": "image_-Y_only",
            "rotation_augmentation_deg": [0, 90, 180, 270],
            "rotation_copy_count_per_scan": 4,
            "rotation_augmentation_note": (
                "Deterministic symmetry augmentation; not independent "
                "physical acquisitions"
            ),
            "optimize_kernel": True,
            "optimizer_maxiter": args.optimizer_maxiter,
            "optimizer_restarts": max(args.optimizer_restarts, 3),
            "validation": "leave_one_scan_out",
            "force_prior_strength": args.force_prior_strength,
            "force_prior_training_scan_ids": [
                f"{record.source_group}/{record.scan_id}"
                for record in force_prior_records
            ],
        },
        "features": {
            "amplitude_error_log": (
                "log(sqrt(mean((abs(impedance_response)-1)^2)))"
            ),
            "phase_error_log": "log(sqrt(mean(angle(impedance_response)^2)))",
            "base_threshold": args.base_threshold,
            "air_rule": (
                "amplitude_error_log <= base_threshold OR "
                "phase_error_log <= base_threshold"
            ),
        },
        "kernels": final_parameters,
        "online_prediction": {
            "optimize_kernel_online": False,
            "pitch_mm": args.pitch_mm,
            "route": "continuous_rectangular_outer_in",
            "route_spacing_mm": args.route_spacing_mm,
            "checkpoint_step_mm": args.checkpoint_step_mm,
            "max_observations": args.max_observations,
            "air_probability": "1-(1-P_amplitude_air)*(1-P_phase_air)",
            "feature_gp_independence_assumption": True,
            "primary_output": (
                "continuous centroid and signed offset from complete-surface "
                "original-client centroid"
            ),
        },
        "research_status": "retrospective_table_scan_replay_not_robot_validated",
    }
    (output_dir / "trained_table_gp_kernel.json").write_text(
        json.dumps(artifact, indent=2) + "\n"
    )

    balanced_rows = {
        (row["scan_id"], row["method"]): row
        for row in early_rows
        if row["policy"] == "balanced"
    }
    for record in records:
        selected = balanced_rows[(record.scan_id, "tuned")]
        selected_index = int(selected["selected_checkpoint_index"])
        payload = all_payloads[(record.scan_id, "tuned", selected_index)]
        context = contexts[record.scan_id]
        np.savez_compressed(
            posterior_dir / f"{record.source_group}__{record.scan_id}__selected.npz",
            x_axis=record.x_axis.astype(np.float32),
            y_axis=record.y_axis.astype(np.float32),
            true_amplitude_error_log=context["true_amplitude"].reshape(
                record.amplitude_error_log.shape
            ).astype(np.float32),
            true_phase_error_log=context["true_phase"].reshape(
                record.phase_error_log.shape
            ).astype(np.float32),
            true_air_mask=context["true_mask"].reshape(record.air_mask.shape).astype(
                np.uint8
            ),
            predicted_amplitude_mean=payload["amplitude_mean"].reshape(
                record.amplitude_error_log.shape
            ).astype(np.float32),
            predicted_amplitude_std=payload["amplitude_std"].reshape(
                record.amplitude_error_log.shape
            ).astype(np.float32),
            predicted_phase_mean=payload["phase_mean"].reshape(
                record.phase_error_log.shape
            ).astype(np.float32),
            predicted_phase_std=payload["phase_std"].reshape(
                record.phase_error_log.shape
            ).astype(np.float32),
            predicted_air_probability=payload["air_probability"].reshape(
                record.air_mask.shape
            ).astype(np.float32),
            selected_distance_mm=np.float32(selected["selected_distance_mm"]),
            original_client_centroid_xy_mm=np.asarray(
                [
                    np.nan
                    if selected["reference_centroid_x_mm"] == ""
                    else selected["reference_centroid_x_mm"],
                    np.nan
                    if selected["reference_centroid_y_mm"] == ""
                    else selected["reference_centroid_y_mm"],
                ],
                dtype=np.float32,
            ),
            gp_centroid_xy_mm=np.asarray(
                [
                    np.nan
                    if selected["gp_centroid_x_mm"] == ""
                    else selected["gp_centroid_x_mm"],
                    np.nan
                    if selected["gp_centroid_y_mm"] == ""
                    else selected["gp_centroid_y_mm"],
                ],
                dtype=np.float32,
            ),
            centroid_offset_xy_mm=np.asarray(
                [
                    np.nan
                    if selected["centroid_offset_x_mm"] == ""
                    else selected["centroid_offset_x_mm"],
                    np.nan
                    if selected["centroid_offset_y_mm"] == ""
                    else selected["centroid_offset_y_mm"],
                ],
                dtype=np.float32,
            ),
            centroid_offset_distance_mm=np.float32(
                np.nan
                if selected["centroid_offset_distance_mm"] == ""
                else selected["centroid_offset_distance_mm"]
            ),
            reference_label=np.asarray(selected["reference_label"]),
            selected_label=np.asarray(selected["selected_label"]),
        )
        if not args.no_figures:
            tuned_checkpoint_rows = [
                row
                for row in checkpoint_rows
                if row["scan_id"] == record.scan_id and row["method"] == "tuned"
            ]
            plot_scan_prediction(
                record,
                context,
                selected,
                payload,
                tuned_checkpoint_rows,
                figure_dir
                / "per_scan"
                / f"{record.source_group}__{record.scan_id}__prediction.png",
            )

    route_length = float(next(iter(contexts.values()))["cumulative_distance"][-1])
    if not args.no_figures:
        plot_kernel_parameters(
            fold_kernel_rows, final_parameters, figure_dir / "kernel_parameters.png"
        )
        plot_checkpoint_summary(
            checkpoint_summary, figure_dir / "checkpoint_performance.png"
        )
        plot_early_stop_summary(
            early_summary, figure_dir / "early_stop_tradeoff.png"
        )
    write_reports(
        output_dir,
        records,
        skipped,
        quality_excluded,
        final_parameters,
        checkpoint_summary,
        early_summary,
        route_length,
    )
    metadata = {
        "complete_scan_count": len(records),
        "available_complete_scan_count": len(all_records),
        "quality_excluded_scan_count": len(quality_excluded),
        "quality_exclusion_manifest": (
            None
            if exclusion_manifest_path is None
            else str(exclusion_manifest_path)
        ),
        "skipped_scan_count": len(skipped),
        "source_group_counts": {
            group: sum(record.source_group == group for record in records)
            for group in sorted({record.source_group for record in records})
        },
        "surface_grid_spacing_mm": args.surface_grid_spacing_mm,
        "surface_shape": list(records[0].air_mask.shape),
        "preprocessing_order": (
            "raw_waveform_interpolation_then_original_client_feature_extraction"
        ),
        "kernel_optimization_enabled": True,
        "kernel": "isotropic_matern_5_2",
        "known_measured_tilt_direction": "image_-Y_only",
        "rotation_augmentation_deg": [0, 90, 180, 270],
        "validation": "leave_one_scan_out",
        "pitch_mm": args.pitch_mm,
        "route_length_mm": route_length,
        "checkpoint_step_mm": args.checkpoint_step_mm,
        "base_threshold": args.base_threshold,
    }
    (output_dir / "run_metadata.json").write_text(
        json.dumps(metadata, indent=2) + "\n"
    )
    print(f"Results written to {output_dir}")


if __name__ == "__main__":
    main()
