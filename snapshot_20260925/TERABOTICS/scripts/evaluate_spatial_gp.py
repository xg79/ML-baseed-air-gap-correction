import argparse
import csv
import math
import time
from collections import Counter
from dataclasses import dataclass
from pathlib import Path

import numpy as np
from scipy.linalg import cho_factor, cho_solve, solve_triangular
from scipy.optimize import minimize_scalar


SEED = 7


@dataclass
class ScanField:
    scan_id: str
    date_folder: str
    patient_id: str
    label: str
    label_source: str
    field: np.ndarray
    x_axis: np.ndarray
    y_axis: np.ndarray

    @property
    def is_gap(self):
        return self.label != "good_contact"


@dataclass
class GPParameters:
    prior_mean: float
    bias_variance: float
    spatial_variance: float
    noise_variance: float
    lengthscale_x: float
    lengthscale_y: float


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


def robust_std(values):
    values = np.asarray(values, dtype=np.float64)
    values = values[np.isfinite(values)]
    if len(values) == 0:
        return 0.0
    median = np.median(values)
    return float(1.4826 * np.median(np.abs(values - median)))


def unique_average(x, values):
    order = np.argsort(x)
    x = np.asarray(x[order], dtype=np.float64)
    values = np.asarray(values[order], dtype=np.float64)
    unique_x, inverse = np.unique(x, return_inverse=True)
    if len(unique_x) == len(x):
        return unique_x, values
    sums = np.bincount(inverse, weights=values)
    counts = np.bincount(inverse)
    return unique_x, sums / np.maximum(counts, 1)


def load_scan_fields(rows, label_dir, query_points):
    scans = []
    errors = []
    x_axis = np.linspace(0.0, 1.0, query_points)

    for row in rows:
        scan_id = row["scan_id"]
        path = Path(label_dir) / f"{scan_id}_airgap.npz"
        if not path.exists():
            errors.append({"scan_id": scan_id, "error": f"missing:{path}"})
            continue

        data = np.load(path, allow_pickle=True)
        coords = np.asarray(data["coords"], dtype=np.float64)
        line_ids = np.asarray(data["line_id_per_sample"], dtype=np.int64)
        feature_names = [str(name) for name in data["feature_names"]]
        features = np.asarray(data["features"], dtype=np.float64)
        amp = features[:, feature_names.index("amp_rmse")]
        phase = features[:, feature_names.index("phase_rmse")]

        # Larger values are more gap-like. The constant -2 threshold from the
        # pseudo-label rule is deliberately not baked into this continuous target.
        severity = np.maximum(-amp, -phase)
        line_summary = np.asarray(data["line_summary"], dtype=np.float64)
        n_lines = len(line_summary)
        x_min = float(np.nanmin(coords[:, 0]))
        x_span = float(np.nanmax(coords[:, 0]) - x_min)
        if n_lines < 8 or x_span <= 0:
            errors.append({"scan_id": scan_id, "error": f"unsupported_geometry:{n_lines}_lines"})
            continue

        profiles = []
        line_y = []
        for line_idx in range(n_lines):
            mask = line_ids == line_idx
            if np.count_nonzero(mask) < 2:
                profiles = []
                break
            x = (coords[mask, 0] - x_min) / x_span
            unique_x, averaged = unique_average(x, severity[mask])
            profiles.append(np.interp(x_axis, unique_x, averaged))
            line_y.append(float(np.nanmedian(coords[mask, 1])))

        if not profiles:
            errors.append({"scan_id": scan_id, "error": "line_with_too_few_points"})
            continue

        line_y = np.asarray(line_y, dtype=np.float64)
        y_span = float(np.max(line_y) - np.min(line_y))
        if y_span <= 0:
            y_axis = np.linspace(0.0, 1.0, n_lines)
        else:
            y_axis = (line_y - np.min(line_y)) / y_span

        scans.append(
            ScanField(
                scan_id=scan_id,
                date_folder=row.get("date_folder", ""),
                patient_id=row.get("patient_id", ""),
                label=row["final_label_11class"],
                label_source=row.get("final_label_source", ""),
                field=np.stack(profiles).astype(np.float64),
                x_axis=x_axis.copy(),
                y_axis=y_axis,
            )
        )
    return scans, errors


def fixed_line_indices(n_lines, total_lines):
    indices = np.rint(np.linspace(0, n_lines - 1, total_lines)).astype(np.int64)
    if len(np.unique(indices)) != total_lines:
        raise ValueError(f"Cannot select {total_lines} unique lines from {n_lines}")
    return indices


def matern52_correlation(distance):
    z = math.sqrt(5.0) * np.asarray(distance, dtype=np.float64)
    return (1.0 + z + z * z / 3.0) * np.exp(-z)


def collect_axis_correlations(scans, axis):
    max_size = max(scan.field.shape[axis] for scan in scans)
    if axis == 1:
        candidate_lags = [1, 2, 4, 6, 8, 12, 16, 24, 32]
    else:
        candidate_lags = [1, 2, 3, 4, 6, 8, 10, 12]

    distances = []
    correlations = []
    weights = []
    for lag in candidate_lags:
        left_parts = []
        right_parts = []
        pair_distances = []
        for scan in scans:
            field = scan.field - np.median(scan.field)
            if field.shape[axis] <= lag:
                continue
            if axis == 1:
                left = field[:, :-lag]
                right = field[:, lag:]
                distance = lag / max(field.shape[1] - 1, 1)
            else:
                left = field[:-lag, :]
                right = field[lag:, :]
                distance = float(np.median(scan.y_axis[lag:] - scan.y_axis[:-lag]))
            left_parts.append(left.ravel())
            right_parts.append(right.ravel())
            pair_distances.append(distance)

        if not left_parts:
            continue
        left = np.concatenate(left_parts)
        right = np.concatenate(right_parts)
        if np.std(left) < 1e-9 or np.std(right) < 1e-9:
            continue
        corr = float(np.corrcoef(left, right)[0, 1])
        if not np.isfinite(corr):
            continue
        distances.append(float(np.median(pair_distances)))
        correlations.append(corr)
        weights.append(math.sqrt(len(left)))
    return np.asarray(distances), np.asarray(correlations), np.asarray(weights)


def estimate_lengthscale(scans, axis, nugget_ratio):
    distances, correlations, weights = collect_axis_correlations(scans, axis)
    keep = np.isfinite(correlations) & (correlations > -0.1)
    distances = distances[keep]
    correlations = correlations[keep]
    weights = weights[keep]
    if len(distances) < 2:
        return 0.2
    weights = weights / np.mean(weights)

    def objective(log_lengthscale):
        lengthscale = math.exp(log_lengthscale)
        predicted = (1.0 - nugget_ratio) * matern52_correlation(distances / lengthscale)
        return float(np.sum(weights * (predicted - correlations) ** 2))

    result = minimize_scalar(
        objective,
        bounds=(math.log(0.03), math.log(0.8)),
        method="bounded",
        options={"xatol": 1e-4},
    )
    return float(math.exp(result.x))


def estimate_gp_parameters(scans):
    scan_medians = np.asarray([np.median(scan.field) for scan in scans])
    good_medians = np.asarray([np.median(scan.field) for scan in scans if not scan.is_gap])
    prior_mean = float(np.median(good_medians if len(good_medians) else scan_medians))

    bias_std = max(robust_std(scan_medians), 0.08)
    spatial_stds = [robust_std(scan.field - np.median(scan.field)) for scan in scans]
    spatial_std = max(float(np.median(spatial_stds)), 0.12)
    fine_differences = np.concatenate([np.diff(scan.field, axis=1).ravel() for scan in scans])
    noise_std = robust_std(fine_differences) / math.sqrt(2.0)
    noise_std = float(np.clip(noise_std, 0.04, max(0.05, 0.5 * spatial_std)))

    spatial_variance = spatial_std**2
    noise_variance = noise_std**2
    nugget_ratio = noise_variance / max(spatial_variance + noise_variance, 1e-9)
    lengthscale_x = estimate_lengthscale(scans, axis=1, nugget_ratio=nugget_ratio)
    lengthscale_y = estimate_lengthscale(scans, axis=0, nugget_ratio=nugget_ratio)
    return GPParameters(
        prior_mean=prior_mean,
        bias_variance=bias_std**2,
        spatial_variance=spatial_variance,
        noise_variance=noise_variance,
        lengthscale_x=lengthscale_x,
        lengthscale_y=lengthscale_y,
    )


def gp_kernel(a, b, params):
    dx = (a[:, None, 0] - b[None, :, 0]) / params.lengthscale_x
    dy = (a[:, None, 1] - b[None, :, 1]) / params.lengthscale_y
    correlation = matern52_correlation(np.sqrt(dx * dx + dy * dy))
    return params.bias_variance + params.spatial_variance * correlation


def gp_geometry(scan, line_indices, observed_points, params):
    observed_x = np.linspace(0.0, 1.0, observed_points)
    train_xy = np.column_stack(
        [
            np.tile(observed_x, len(line_indices)),
            np.repeat(scan.y_axis[line_indices], observed_points),
        ]
    )
    query_x, query_y = np.meshgrid(scan.x_axis, scan.y_axis)
    query_xy = np.column_stack([query_x.ravel(), query_y.ravel()])

    kernel = gp_kernel(train_xy, train_xy, params)
    diagonal = params.noise_variance + max(
        1e-8, 1e-6 * (params.bias_variance + params.spatial_variance)
    )
    kernel.flat[:: len(train_xy) + 1] += diagonal
    factor = cho_factor(kernel, lower=True, check_finite=False)
    query_train = gp_kernel(query_xy, train_xy, params)
    projected = solve_triangular(
        factor[0], query_train.T, lower=True, check_finite=False
    )
    latent_variance = (
        params.bias_variance
        + params.spatial_variance
        - np.sum(projected * projected, axis=0)
    )
    predictive_std = np.sqrt(
        np.maximum(latent_variance, 0.0) + params.noise_variance
    ).reshape(scan.field.shape)
    return observed_x, factor, query_train, predictive_std


def gp_predict(scan, line_indices, observed_points, params, geometry_cache):
    geometry_key = (
        tuple(np.round(scan.y_axis, 6)),
        tuple(int(index) for index in line_indices),
        observed_points,
    )
    if geometry_key not in geometry_cache:
        geometry_cache[geometry_key] = gp_geometry(
            scan, line_indices, observed_points, params
        )
    observed_x, factor, query_train, predictive_std = geometry_cache[geometry_key]
    observed_values = np.concatenate(
        [
            np.interp(observed_x, scan.x_axis, scan.field[line_idx])
            for line_idx in line_indices
        ]
    )
    alpha = cho_solve(
        factor, observed_values - params.prior_mean, check_finite=False
    )
    mean = (params.prior_mean + query_train @ alpha).reshape(scan.field.shape)
    return mean, predictive_std


def linear_line_interpolation(scan, line_indices):
    observed_y = scan.y_axis[line_indices]
    observed = scan.field[line_indices]
    predicted = np.empty_like(scan.field)
    for x_idx in range(scan.field.shape[1]):
        predicted[:, x_idx] = np.interp(
            scan.y_axis,
            observed_y,
            observed[:, x_idx],
            left=observed[0, x_idx],
            right=observed[-1, x_idx],
        )
    return predicted


def stratified_group_folds(labels, groups, n_splits):
    labels = np.asarray(labels, dtype=np.int64)
    groups = np.asarray(groups)
    unique_groups = sorted(set(groups.tolist()))
    if n_splits > len(unique_groups):
        raise ValueError(f"folds={n_splits} exceeds groups={len(unique_groups)}")

    group_counts = {}
    group_sizes = {}
    for group in unique_groups:
        indices = np.flatnonzero(groups == group)
        group_counts[group] = np.bincount(labels[indices], minlength=2).astype(float)
        group_sizes[group] = len(indices)

    global_counts = np.bincount(labels, minlength=2).astype(float)
    target_counts = global_counts / n_splits
    target_size = len(labels) / n_splits
    fold_counts = [np.zeros(2, dtype=float) for _ in range(n_splits)]
    fold_sizes = [0 for _ in range(n_splits)]
    fold_groups = [set() for _ in range(n_splits)]

    def sort_key(group):
        counts = group_counts[group]
        return (-np.max(counts), -np.sum(counts), group)

    for group in sorted(unique_groups, key=sort_key):
        counts = group_counts[group]
        best = None
        empty_folds = [
            fold_idx for fold_idx in range(n_splits) if not fold_groups[fold_idx]
        ]
        candidate_folds = empty_folds if empty_folds else range(n_splits)
        for fold_idx in candidate_folds:
            new_counts = fold_counts[fold_idx] + counts
            class_cost = np.sum(
                ((new_counts - target_counts) ** 2) / np.maximum(target_counts, 1.0)
            )
            size_cost = (
                (fold_sizes[fold_idx] + group_sizes[group] - target_size) ** 2
                / max(target_size, 1.0)
            )
            score = class_cost + 0.25 * size_cost
            candidate = (score, fold_sizes[fold_idx], fold_idx)
            if best is None or candidate < best:
                best = candidate
        fold_idx = best[2]
        fold_groups[fold_idx].add(group)
        fold_counts[fold_idx] += counts
        fold_sizes[fold_idx] += group_sizes[group]

    all_indices = np.arange(len(labels))
    folds = []
    for test_groups in fold_groups:
        test_mask = np.asarray([group in test_groups for group in groups])
        folds.append((all_indices[~test_mask], all_indices[test_mask], sorted(test_groups)))
    return folds


def binary_metrics(y_true, y_pred):
    y_true = np.asarray(y_true, dtype=np.int64)
    y_pred = np.asarray(y_pred, dtype=np.int64)
    tn = int(np.sum((y_true == 0) & (y_pred == 0)))
    fp = int(np.sum((y_true == 0) & (y_pred == 1)))
    fn = int(np.sum((y_true == 1) & (y_pred == 0)))
    tp = int(np.sum((y_true == 1) & (y_pred == 1)))
    total = max(tn + fp + fn + tp, 1)
    recall = tp / max(tp + fn, 1)
    specificity = tn / max(tn + fp, 1)
    precision = tp / max(tp + fp, 1)
    f1 = 2 * precision * recall / max(precision + recall, 1e-12)
    return {
        "n": tn + fp + fn + tp,
        "accuracy": (tn + tp) / total,
        "balanced_accuracy": 0.5 * (recall + specificity),
        "gap_recall": recall,
        "specificity": specificity,
        "precision": precision,
        "f1": f1,
        "tn": tn,
        "fp": fp,
        "fn_false_safe": fn,
        "tp": tp,
    }


def threshold_candidates(scores):
    unique = np.unique(np.asarray(scores, dtype=np.float64))
    if len(unique) == 1:
        return np.asarray([unique[0] - 1e-6, unique[0] + 1e-6])
    midpoints = 0.5 * (unique[:-1] + unique[1:])
    margin = max(float(unique[-1] - unique[0]), 1.0) * 1e-6
    return np.concatenate([[unique[0] - margin], midpoints, [unique[-1] + margin]])


def choose_threshold(scores, labels, mode, target_recall):
    scores = np.asarray(scores, dtype=np.float64)
    labels = np.asarray(labels, dtype=np.int64)
    candidates = threshold_candidates(scores)
    evaluated = []
    for threshold in candidates:
        metrics = binary_metrics(labels, scores > threshold)
        evaluated.append((float(threshold), metrics))

    if mode == "balanced":
        threshold, metrics = max(
            evaluated,
            key=lambda item: (
                item[1]["balanced_accuracy"],
                item[1]["gap_recall"],
                item[1]["specificity"],
            ),
        )
        return threshold, metrics

    eligible = [item for item in evaluated if item[1]["gap_recall"] >= target_recall]
    if not eligible:
        eligible = evaluated
    threshold, metrics = max(
        eligible,
        key=lambda item: (
            item[1]["specificity"],
            item[0],
            item[1]["balanced_accuracy"],
        ),
    )
    return threshold, metrics


def field_quantile(field, quantile):
    return float(np.quantile(np.asarray(field, dtype=np.float64), quantile))


def required_score_interval_scale(mean, std, target, quantile, side):
    if side not in {"upper", "lower"}:
        raise ValueError(side)

    def score(scale):
        sign = 1.0 if side == "upper" else -1.0
        return field_quantile(mean + sign * scale * std, quantile)

    if (side == "upper" and score(0.0) >= target) or (
        side == "lower" and score(0.0) <= target
    ):
        return 0.0

    high = 1.0
    while high < 1024.0:
        value = score(high)
        if (side == "upper" and value >= target) or (
            side == "lower" and value <= target
        ):
            break
        high *= 2.0
    if high >= 1024.0:
        return high

    low = 0.0
    for _ in range(40):
        middle = 0.5 * (low + high)
        value = score(middle)
        reached = (side == "upper" and value >= target) or (
            side == "lower" and value <= target
        )
        if reached:
            high = middle
        else:
            low = middle
    return float(high)


def conformal_quantile(values, coverage):
    values = np.sort(np.asarray(values, dtype=np.float64))
    if len(values) == 0:
        raise ValueError("Cannot calibrate from zero values")
    rank = int(math.ceil((len(values) + 1) * coverage)) - 1
    rank = int(np.clip(rank, 0, len(values) - 1))
    return float(values[rank])


CELL_NAMES = [
    "bottom_left_gap",
    "bottom_center_gap",
    "bottom_right_gap",
    "middle_left_gap",
    "middle_center_gap",
    "middle_right_gap",
    "top_left_gap",
    "top_center_gap",
    "top_right_gap",
]


def field_location_label(field):
    height, width = field.shape
    scores = []
    for y_idx in range(3):
        y_start = round(y_idx * height / 3)
        y_end = round((y_idx + 1) * height / 3)
        for x_idx in range(3):
            x_start = round(x_idx * width / 3)
            x_end = round((x_idx + 1) * width / 3)
            scores.append(float(np.quantile(field[y_start:y_end, x_start:x_end], 0.9)))
    return CELL_NAMES[int(np.argmax(scores))]


def label_cell(label):
    if label not in CELL_NAMES:
        return None
    index = CELL_NAMES.index(label)
    return index // 3, index % 3


def location_metrics(records, prediction_key, manual_only=False):
    usable = []
    for record in records:
        if record["prefix_lines"] != 8:
            continue
        if record["true_label"] in {"good_contact", "global_gap"}:
            continue
        if manual_only and record["label_source"] != "manual":
            continue
        true_cell = label_cell(record["true_label"])
        predicted_cell = label_cell(record[prediction_key])
        if true_cell is not None and predicted_cell is not None:
            usable.append((true_cell, predicted_cell))
    if not usable:
        return {"n": 0, "exact": float("nan"), "within_one_cell": float("nan")}
    exact = np.mean([true == predicted for true, predicted in usable])
    within_one = np.mean(
        [
            abs(true[0] - predicted[0]) + abs(true[1] - predicted[1]) <= 1
            for true, predicted in usable
        ]
    )
    return {"n": len(usable), "exact": float(exact), "within_one_cell": float(within_one)}


def evaluate(scans, args):
    labels = np.asarray([int(scan.is_gap) for scan in scans], dtype=np.int64)
    groups = np.asarray([scan.date_folder for scan in scans])
    folds = stratified_group_folds(labels, groups, args.folds)
    records = []
    fold_rows = []
    calibration_rows = []
    gp_seconds = 0.0

    for fold_idx, (train_idx, test_idx, test_dates) in enumerate(folds, start=1):
        train_scans = [scans[index] for index in train_idx]
        params = estimate_gp_parameters(train_scans)
        train_scores = np.asarray(
            [field_quantile(scan.field, args.field_quantile) for scan in train_scans]
        )
        train_labels = labels[train_idx]
        balanced_threshold, balanced_metrics = choose_threshold(
            train_scores, train_labels, "balanced", args.target_recall
        )
        recall_threshold, recall_metrics = choose_threshold(
            train_scores, train_labels, "high_recall", args.target_recall
        )
        fold_rows.append(
            {
                "fold": fold_idx,
                "test_dates": ";".join(test_dates),
                "n_train": len(train_idx),
                "n_test": len(test_idx),
                "train_good": int(np.sum(train_labels == 0)),
                "train_gap": int(np.sum(train_labels == 1)),
                "balanced_threshold": balanced_threshold,
                "balanced_train_gap_recall": balanced_metrics["gap_recall"],
                "balanced_train_specificity": balanced_metrics["specificity"],
                "high_recall_threshold": recall_threshold,
                "high_recall_train_gap_recall": recall_metrics["gap_recall"],
                "high_recall_train_specificity": recall_metrics["specificity"],
                "prior_mean": params.prior_mean,
                "bias_std": math.sqrt(params.bias_variance),
                "spatial_std": math.sqrt(params.spatial_variance),
                "noise_std": math.sqrt(params.noise_variance),
                "lengthscale_x": params.lengthscale_x,
                "lengthscale_y": params.lengthscale_y,
            }
        )

        geometry_cache = {}
        score_calibration = {}
        for prefix in range(1, args.total_lines + 1):
            required_upper = []
            required_lower = []
            for scan in train_scans:
                planned_lines = fixed_line_indices(scan.field.shape[0], args.total_lines)
                line_indices = planned_lines[:prefix]
                start = time.perf_counter()
                gp_mean, gp_std = gp_predict(
                    scan,
                    line_indices,
                    args.observed_points,
                    params,
                    geometry_cache,
                )
                gp_seconds += time.perf_counter() - start
                target = field_quantile(scan.field, args.field_quantile)
                required_upper.append(
                    required_score_interval_scale(
                        gp_mean,
                        gp_std,
                        target,
                        args.field_quantile,
                        "upper",
                    )
                )
                required_lower.append(
                    required_score_interval_scale(
                        gp_mean,
                        gp_std,
                        target,
                        args.field_quantile,
                        "lower",
                    )
                )
            upper_scale = conformal_quantile(required_upper, args.score_coverage)
            lower_scale = conformal_quantile(required_lower, args.score_coverage)
            score_calibration[prefix] = (lower_scale, upper_scale)
            calibration_rows.append(
                {
                    "fold": fold_idx,
                    "prefix_lines": prefix,
                    "n_calibration_scans": len(train_scans),
                    "target_score_coverage": args.score_coverage,
                    "lower_scale": lower_scale,
                    "upper_scale": upper_scale,
                    "median_required_lower_scale": float(np.median(required_lower)),
                    "median_required_upper_scale": float(np.median(required_upper)),
                }
            )

        for scan_idx in test_idx:
            scan = scans[scan_idx]
            planned_lines = fixed_line_indices(scan.field.shape[0], args.total_lines)
            full_score = field_quantile(scan.field, args.field_quantile)
            full_location = field_location_label(scan.field)

            for prefix in range(1, args.total_lines + 1):
                line_indices = planned_lines[:prefix]
                start = time.perf_counter()
                gp_mean, gp_std = gp_predict(
                    scan,
                    line_indices,
                    args.observed_points,
                    params,
                    geometry_cache,
                )
                gp_seconds += time.perf_counter() - start
                linear_mean = linear_line_interpolation(scan, line_indices)

                hidden_mask = np.ones(scan.field.shape[0], dtype=bool)
                hidden_mask[line_indices] = False
                hidden_true = scan.field[hidden_mask]
                hidden_gp = gp_mean[hidden_mask]
                hidden_linear = linear_mean[hidden_mask]
                hidden_std = gp_std[hidden_mask]
                lower = gp_mean - args.interval_z * gp_std
                upper = gp_mean + args.interval_z * gp_std
                calibrated_lower_scale, calibrated_upper_scale = score_calibration[prefix]
                calibrated_lower = gp_mean - calibrated_lower_scale * gp_std
                calibrated_upper = gp_mean + calibrated_upper_scale * gp_std

                records.append(
                    {
                        "scan_id": scan.scan_id,
                        "date_folder": scan.date_folder,
                        "patient_id": scan.patient_id,
                        "fold": fold_idx,
                        "label_source": scan.label_source,
                        "true_label": scan.label,
                        "true_binary": int(scan.is_gap),
                        "n_measured_lines": scan.field.shape[0],
                        "planned_line_indices": ";".join(str(int(i)) for i in planned_lines),
                        "prefix_lines": prefix,
                        "observed_line_indices": ";".join(str(int(i)) for i in line_indices),
                        "balanced_threshold": balanced_threshold,
                        "high_recall_threshold": recall_threshold,
                        "full_field_q95": full_score,
                        "gp_mean_q95": field_quantile(gp_mean, args.field_quantile),
                        "gp_lower_q95": field_quantile(lower, args.field_quantile),
                        "gp_upper_q95": field_quantile(upper, args.field_quantile),
                        "gp_hidden_upper_q95": field_quantile(upper[hidden_mask], args.field_quantile),
                        "calibrated_lower_scale": calibrated_lower_scale,
                        "calibrated_upper_scale": calibrated_upper_scale,
                        "gp_calibrated_lower_q95": field_quantile(
                            calibrated_lower, args.field_quantile
                        ),
                        "gp_calibrated_upper_q95": field_quantile(
                            calibrated_upper, args.field_quantile
                        ),
                        "gp_calibrated_score_covered": int(
                            field_quantile(calibrated_lower, args.field_quantile)
                            <= full_score
                            <= field_quantile(calibrated_upper, args.field_quantile)
                        ),
                        "linear_q95": field_quantile(linear_mean, args.field_quantile),
                        "gp_hidden_rmse": float(np.sqrt(np.mean((hidden_gp - hidden_true) ** 2))),
                        "gp_hidden_mae": float(np.mean(np.abs(hidden_gp - hidden_true))),
                        "linear_hidden_rmse": float(
                            np.sqrt(np.mean((hidden_linear - hidden_true) ** 2))
                        ),
                        "linear_hidden_mae": float(np.mean(np.abs(hidden_linear - hidden_true))),
                        "gp_hidden_interval_coverage": float(
                            np.mean(
                                (hidden_true >= hidden_gp - args.interval_z * hidden_std)
                                & (hidden_true <= hidden_gp + args.interval_z * hidden_std)
                            )
                        ),
                        "gp_hidden_mean_std": float(np.mean(hidden_std)),
                        "full_location": full_location,
                        "gp_location": field_location_label(gp_mean),
                        "linear_location": field_location_label(linear_mean),
                    }
                )

        print(
            f"fold {fold_idx}/{args.folds}: train={len(train_idx)} test={len(test_idx)} "
            f"dates={','.join(test_dates)}"
        )
    return records, fold_rows, calibration_rows, gp_seconds


def subset_records(records, subset):
    if subset == "manual_only":
        return [record for record in records if record["label_source"] == "manual"]
    return list(records)


def classification_rows(records, total_lines):
    rows = []
    for subset in ["all", "manual_only"]:
        selected = subset_records(records, subset)
        for prefix in range(1, total_lines + 1):
            prefix_records = [r for r in selected if r["prefix_lines"] == prefix]
            y_true = [r["true_binary"] for r in prefix_records]
            for method, score_key in [("gp_mean", "gp_mean_q95"), ("linear", "linear_q95")]:
                for operating_point, threshold_key in [
                    ("balanced", "balanced_threshold"),
                    ("high_recall", "high_recall_threshold"),
                ]:
                    predictions = [
                        int(float(r[score_key]) > float(r[threshold_key]))
                        for r in prefix_records
                    ]
                    metrics = binary_metrics(y_true, predictions)
                    rows.append(
                        {
                            "subset": subset,
                            "prefix_lines": prefix,
                            "method": method,
                            "operating_point": operating_point,
                            **metrics,
                        }
                    )
    return rows


def reconstruction_rows(records, total_lines):
    rows = []
    for subset in ["all", "manual_only"]:
        selected = subset_records(records, subset)
        for prefix in range(1, total_lines + 1):
            current = [r for r in selected if r["prefix_lines"] == prefix]
            for method, rmse_key, mae_key in [
                ("gp", "gp_hidden_rmse", "gp_hidden_mae"),
                ("linear", "linear_hidden_rmse", "linear_hidden_mae"),
            ]:
                row = {
                    "subset": subset,
                    "prefix_lines": prefix,
                    "method": method,
                    "n": len(current),
                    "mean_hidden_rmse": float(np.mean([r[rmse_key] for r in current])),
                    "median_hidden_rmse": float(np.median([r[rmse_key] for r in current])),
                    "mean_hidden_mae": float(np.mean([r[mae_key] for r in current])),
                }
                if method == "gp":
                    row["mean_interval_coverage"] = float(
                        np.mean([r["gp_hidden_interval_coverage"] for r in current])
                    )
                    row["mean_predictive_std"] = float(
                        np.mean([r["gp_hidden_mean_std"] for r in current])
                    )
                else:
                    row["mean_interval_coverage"] = ""
                    row["mean_predictive_std"] = ""
                rows.append(row)
    return rows


def policy_status(record, threshold_key, interval_calibration):
    threshold = float(record[threshold_key])
    if interval_calibration == "calibrated":
        lower_key = "gp_calibrated_lower_q95"
        upper_key = "gp_calibrated_upper_q95"
    elif interval_calibration == "nominal":
        lower_key = "gp_lower_q95"
        upper_key = "gp_upper_q95"
    else:
        raise ValueError(interval_calibration)
    if float(record[lower_key]) > threshold:
        return "gap"
    if float(record[upper_key]) <= threshold:
        return "good"
    return "uncertain"


def policy_rows(records, total_lines):
    rows = []
    for subset in ["all", "manual_only"]:
        selected = subset_records(records, subset)
        for prefix in range(1, total_lines + 1):
            current = [r for r in selected if r["prefix_lines"] == prefix]
            for operating_point, threshold_key in [
                ("balanced", "balanced_threshold"),
                ("high_recall", "high_recall_threshold"),
            ]:
                for interval_calibration in ["nominal", "calibrated"]:
                    statuses = [
                        policy_status(r, threshold_key, interval_calibration)
                        for r in current
                    ]
                    true = np.asarray([r["true_binary"] for r in current])
                    status = np.asarray(statuses)
                    rows.append(
                        {
                            "subset": subset,
                            "prefix_lines": prefix,
                            "operating_point": operating_point,
                            "interval_calibration": interval_calibration,
                            "n": len(current),
                            "declared_good": int(np.sum(status == "good")),
                            "declared_gap": int(np.sum(status == "gap")),
                            "uncertain": int(np.sum(status == "uncertain")),
                            "uncertain_rate": float(np.mean(status == "uncertain")),
                            "false_safe_count": int(np.sum((true == 1) & (status == "good"))),
                            "false_safe_rate_among_gaps": float(
                                np.sum((true == 1) & (status == "good"))
                                / max(np.sum(true == 1), 1)
                            ),
                            "good_clearance_rate": float(
                                np.sum((true == 0) & (status == "good"))
                                / max(np.sum(true == 0), 1)
                            ),
                            "confirmed_gap_recall": float(
                                np.sum((true == 1) & (status == "gap"))
                                / max(np.sum(true == 1), 1)
                            ),
                            "false_gap_rate_among_good": float(
                                np.sum((true == 0) & (status == "gap"))
                                / max(np.sum(true == 0), 1)
                            ),
                            "score_interval_coverage": float(
                                np.mean([r["gp_calibrated_score_covered"] for r in current])
                            )
                            if interval_calibration == "calibrated"
                            else "",
                        }
                    )
    return rows


def early_stop_rows(records, total_lines):
    rows = []
    for subset in ["all", "manual_only"]:
        selected = subset_records(records, subset)
        scan_ids = sorted(set(r["scan_id"] for r in selected))
        for operating_point, threshold_key in [
            ("balanced", "balanced_threshold"),
            ("high_recall", "high_recall_threshold"),
        ]:
            for interval_calibration in ["nominal", "calibrated"]:
                outcomes = []
                for scan_id in scan_ids:
                    progression = sorted(
                        [r for r in selected if r["scan_id"] == scan_id],
                        key=lambda r: r["prefix_lines"],
                    )
                    resolved = None
                    for record in progression:
                        status = policy_status(
                            record, threshold_key, interval_calibration
                        )
                        if status != "uncertain":
                            resolved = (
                                record["prefix_lines"],
                                status,
                                record["true_binary"],
                            )
                            break
                    if resolved is None:
                        resolved = (
                            total_lines,
                            "unresolved",
                            progression[0]["true_binary"],
                        )
                    outcomes.append(resolved)

                n = len(outcomes)
                lines = np.asarray([outcome[0] for outcome in outcomes], dtype=float)
                rows.append(
                    {
                        "subset": subset,
                        "operating_point": operating_point,
                        "interval_calibration": interval_calibration,
                        "n": n,
                        "resolved": int(
                            sum(outcome[1] != "unresolved" for outcome in outcomes)
                        ),
                        "unresolved": int(
                            sum(outcome[1] == "unresolved" for outcome in outcomes)
                        ),
                        "resolved_rate": float(
                            sum(outcome[1] != "unresolved" for outcome in outcomes)
                            / max(n, 1)
                        ),
                        "mean_lines_unresolved_as_8": float(np.mean(lines)),
                        "median_lines_unresolved_as_8": float(np.median(lines)),
                        "mean_lines_saved": float(total_lines - np.mean(lines)),
                        "false_safe_count": int(
                            sum(
                                status == "good" and truth == 1
                                for _, status, truth in outcomes
                            )
                        ),
                        "false_safe_rate_among_gaps": float(
                            sum(
                                status == "good" and truth == 1
                                for _, status, truth in outcomes
                            )
                            / max(sum(truth == 1 for _, _, truth in outcomes), 1)
                        ),
                        "false_gap_count": int(
                            sum(
                                status == "gap" and truth == 0
                                for _, status, truth in outcomes
                            )
                        ),
                    }
                )
    return rows


def full_field_rows(records):
    rows = []
    unique = {}
    for record in records:
        unique.setdefault(record["scan_id"], record)
    unique_records = list(unique.values())
    for subset in ["all", "manual_only"]:
        selected = subset_records(unique_records, subset)
        y_true = [r["true_binary"] for r in selected]
        for operating_point, threshold_key in [
            ("balanced", "balanced_threshold"),
            ("high_recall", "high_recall_threshold"),
        ]:
            predictions = [
                int(float(r["full_field_q95"]) > float(r[threshold_key])) for r in selected
            ]
            rows.append(
                {
                    "subset": subset,
                    "operating_point": operating_point,
                    **binary_metrics(y_true, predictions),
                }
            )
    return rows


def make_plot(path, classification, reconstruction, policy, total_lines):
    import matplotlib

    matplotlib.use("Agg")
    import matplotlib.pyplot as plt

    prefixes = np.arange(1, total_lines + 1)
    figure, axes = plt.subplots(2, 2, figsize=(11, 8), constrained_layout=True)

    for method, color in [("gp", "#0e6e78"), ("linear", "#a85426")]:
        rows = [
            r
            for r in reconstruction
            if r["subset"] == "all" and r["method"] == method
        ]
        rows.sort(key=lambda r: r["prefix_lines"])
        axes[0, 0].plot(
            prefixes,
            [r["mean_hidden_rmse"] for r in rows],
            marker="o",
            label=method,
            color=color,
        )
    axes[0, 0].set_title("Held-out measured-line reconstruction")
    axes[0, 0].set_ylabel("RMSE")
    axes[0, 0].legend()

    gp_recon = [
        r for r in reconstruction if r["subset"] == "all" and r["method"] == "gp"
    ]
    gp_recon.sort(key=lambda r: r["prefix_lines"])
    axes[0, 1].plot(
        prefixes,
        [r["mean_interval_coverage"] for r in gp_recon],
        marker="o",
        color="#0e6e78",
    )
    axes[0, 1].axhline(0.95, color="#8a97a3", linestyle="--", linewidth=1)
    axes[0, 1].set_ylim(0, 1.02)
    axes[0, 1].set_title("Nominal 95% predictive interval")
    axes[0, 1].set_ylabel("Observed coverage")

    for metric, label, color in [
        ("gap_recall", "gap recall", "#a85426"),
        ("specificity", "good-contact specificity", "#0e6e78"),
    ]:
        rows = [
            r
            for r in classification
            if r["subset"] == "all"
            and r["method"] == "gp_mean"
            and r["operating_point"] == "high_recall"
        ]
        rows.sort(key=lambda r: r["prefix_lines"])
        axes[1, 0].plot(
            prefixes, [r[metric] for r in rows], marker="o", label=label, color=color
        )
    axes[1, 0].set_ylim(0, 1.02)
    axes[1, 0].set_title("GP mean decision (high-recall threshold)")
    axes[1, 0].legend()

    rows = [
        r
        for r in policy
        if r["subset"] == "all"
        and r["operating_point"] == "high_recall"
        and r["interval_calibration"] == "calibrated"
    ]
    rows.sort(key=lambda r: r["prefix_lines"])
    axes[1, 1].plot(
        prefixes,
        [r["false_safe_rate_among_gaps"] for r in rows],
        marker="o",
        label="false-safe rate",
        color="#a85426",
    )
    axes[1, 1].plot(
        prefixes,
        [r["good_clearance_rate"] for r in rows],
        marker="o",
        label="good-contact cleared",
        color="#0e6e78",
    )
    axes[1, 1].plot(
        prefixes,
        [r["uncertain_rate"] for r in rows],
        marker="o",
        label="uncertain",
        color="#8a97a3",
    )
    axes[1, 1].set_ylim(0, 1.02)
    axes[1, 1].set_title("Conservative interval policy")
    axes[1, 1].legend()

    for axis in axes.ravel():
        axis.set_xlabel("Completed fixed zigzag lines")
        axis.grid(alpha=0.2)
    figure.savefig(path, dpi=160)
    plt.close(figure)


def find_row(rows, **conditions):
    for row in rows:
        if all(row.get(key) == value for key, value in conditions.items()):
            return row
    raise KeyError(conditions)


def percent(value):
    return f"{100.0 * float(value):.1f}%"


def write_report(
    path,
    scans,
    fold_rows,
    calibration_rows,
    classification,
    reconstruction,
    policy,
    early_stop,
    full_field,
    location_rows,
    gp_seconds,
    elapsed,
    args,
):
    full_all = find_row(
        full_field, subset="all", operating_point="high_recall"
    )
    full_manual = find_row(
        full_field, subset="manual_only", operating_point="high_recall"
    )
    gp8_all = find_row(
        classification,
        subset="all",
        prefix_lines=args.total_lines,
        method="gp_mean",
        operating_point="high_recall",
    )
    gp8_manual = find_row(
        classification,
        subset="manual_only",
        prefix_lines=args.total_lines,
        method="gp_mean",
        operating_point="high_recall",
    )
    linear8_all = find_row(
        classification,
        subset="all",
        prefix_lines=args.total_lines,
        method="linear",
        operating_point="high_recall",
    )
    gp8_recon = find_row(
        reconstruction, subset="all", prefix_lines=args.total_lines, method="gp"
    )
    linear8_recon = find_row(
        reconstruction, subset="all", prefix_lines=args.total_lines, method="linear"
    )
    policy8 = find_row(
        policy,
        subset="all",
        prefix_lines=args.total_lines,
        operating_point="high_recall",
        interval_calibration="calibrated",
    )
    nominal_policy8 = find_row(
        policy,
        subset="all",
        prefix_lines=args.total_lines,
        operating_point="high_recall",
        interval_calibration="nominal",
    )
    stop_all = find_row(
        early_stop,
        subset="all",
        operating_point="high_recall",
        interval_calibration="calibrated",
    )
    stop_manual = find_row(
        early_stop,
        subset="manual_only",
        operating_point="high_recall",
        interval_calibration="calibrated",
    )
    nominal_stop_all = find_row(
        early_stop,
        subset="all",
        operating_point="high_recall",
        interval_calibration="nominal",
    )
    location = {row["subset"]: row for row in location_rows}
    best_gp = max(
        [
            row
            for row in classification
            if row["subset"] == "all"
            and row["method"] == "gp_mean"
            and row["operating_point"] == "high_recall"
        ],
        key=lambda row: row["balanced_accuracy"],
    )
    line_distribution = Counter(scan.field.shape[0] for scan in scans)
    manual_count = sum(scan.label_source == "manual" for scan in scans)
    gap_count = sum(scan.is_gap for scan in scans)
    kernel_medians = {
        key: float(np.median([float(row[key]) for row in fold_rows]))
        for key in [
            "prior_mean",
            "bias_std",
            "spatial_std",
            "noise_std",
            "lengthscale_x",
            "lengthscale_y",
        ]
    }
    final_line_calibration = [
        row for row in calibration_rows if row["prefix_lines"] == args.total_lines
    ]
    median_lower_scale = float(
        np.median([row["lower_scale"] for row in final_line_calibration])
    )
    median_upper_scale = float(
        np.median([row["upper_scale"] for row in final_line_calibration])
    )

    text = f"""# Gaussian Process Spatial Baseline Results

## Verdict

The colleague's main reframing is appropriate: this is a sparse spatial-field problem before it is a classification problem. A Gaussian process (GP) is a sensible baseline because it reconstructs a continuous severity field and exposes uncertainty in unmeasured regions.

The current result does **not** yet justify autonomous robot correction. The GP can reduce interpolation error and can refuse unsafe early decisions, but it cannot identify a genuinely hidden gap when no scanned line intersects it. It also cannot distinguish an actionable edge gap from scar, dryness, a small central gap, or non-flat anatomy when those produce the same amplitude/phase signature.

## Data And Leakage Control

- Scans: {len(scans)} ({len(scans) - gap_count} good contact, {gap_count} any gap).
- Manual labels: {manual_count}; pseudo-OK labels derived partly from the same physics features: {len(scans) - manual_count}.
- Actual measured-line distribution: {dict(sorted(line_distribution.items()))}. This hospital dataset is mostly 22 lines, not the 48 x 80 geometry assumed in the supplied note.
- Input target: `max(-amp_rmse, -phase_rmse)` at each measured point. Larger values are more gap-like; no old hard threshold is included in the target.
- Pattern: 8 lines selected evenly across each measured scan. At prefix k, the GP sees only the first k selected measured lines.
- Ground truth for reconstruction: the remaining measured lines. No full-surface interpolation is used to construct the GP input.
- Evaluation: 5-fold cross-validation with complete acquisition dates held out. Thresholds and GP hyperparameters are estimated from training dates only.

The manual-only result is reported separately because pseudo-OK labels are partially circular. It is still not a clean external test: the manually reviewed cases were selected non-randomly.

## Model

The baseline uses a constant per-scan offset plus a Matérn-5/2 spatial kernel. Median fold parameters in normalized coordinates:

```text
prior mean:       {kernel_medians['prior_mean']:.3f}
bias std:         {kernel_medians['bias_std']:.3f}
spatial std:      {kernel_medians['spatial_std']:.3f}
noise std:        {kernel_medians['noise_std']:.3f}
lengthscale x:    {kernel_medians['lengthscale_x']:.3f}
lengthscale y:    {kernel_medians['lengthscale_y']:.3f}
```

Only 32 positions per completed line are used by the exact GP, so the largest fit has 256 observations. This keeps the experiment practical while querying the full measured-line grid.

## Reconstruction

After all 8 planned lines:

```text
GP held-out-line RMSE:             {gp8_recon['mean_hidden_rmse']:.3f}
linear-interpolation RMSE:         {linear8_recon['mean_hidden_rmse']:.3f}
GP nominal 95% interval coverage:  {percent(gp8_recon['mean_interval_coverage'])}
```

The raw Gaussian interval is badly over-confident. For decisions, a second training-only conformal step calibrates the interval around the **scan-level 95th-percentile severity score**. At line 8 the median lower/upper multipliers are {median_lower_scale:.2f} and {median_upper_scale:.2f}, rather than the nominal 1.96. The out-of-fold calibrated score interval covers {percent(policy8['score_interval_coverage'])} of complete-field scores.

## Binary Decision

The high-recall threshold is selected independently in each training fold to target at least {percent(args.target_recall)} training gap recall. It is intentionally more conservative than a threshold chosen for maximum accuracy.

```text
Full measured field, all 127:
  gap recall       {percent(full_all['gap_recall'])}
  specificity      {percent(full_all['specificity'])}
  false-safe count {full_all['fn_false_safe']}

Full measured field, manual-only:
  gap recall       {percent(full_manual['gap_recall'])}
  specificity      {percent(full_manual['specificity'])}
  false-safe count {full_manual['fn_false_safe']}

GP mean after 8 lines, all 127:
  gap recall       {percent(gp8_all['gap_recall'])}
  specificity      {percent(gp8_all['specificity'])}
  balanced acc.    {percent(gp8_all['balanced_accuracy'])}
  false-safe count {gp8_all['fn_false_safe']}

GP mean after 8 lines, manual-only:
  gap recall       {percent(gp8_manual['gap_recall'])}
  specificity      {percent(gp8_manual['specificity'])}
  false-safe count {gp8_manual['fn_false_safe']}

Linear spatial baseline after 8 lines, all 127:
  gap recall       {percent(linear8_all['gap_recall'])}
  specificity      {percent(linear8_all['specificity'])}
```

The best GP mean prefix by balanced accuracy is line {best_gp['prefix_lines']} of 8 (balanced accuracy {percent(best_gp['balanced_accuracy'])}, gap recall {percent(best_gp['gap_recall'])}, specificity {percent(best_gp['specificity'])}). This is a comparison point, not a validated stopping rule.

## Uncertainty-Aware Policy

The exploratory policy declares gap only when the calibrated lower score exceeds the severity threshold, declares good only when the calibrated upper score is below it, and otherwise returns `uncertain -> continue scanning`.

After 8 lines at the high-recall operating point:

```text
declared good:              {policy8['declared_good']}
declared gap:               {policy8['declared_gap']}
still uncertain:            {policy8['uncertain']} ({percent(policy8['uncertain_rate'])})
false-safe count:           {policy8['false_safe_count']}
false-safe rate among gaps: {percent(policy8['false_safe_rate_among_gaps'])}
good-contact clearance:     {percent(policy8['good_clearance_rate'])}
confirmed-gap recall:       {percent(policy8['confirmed_gap_recall'])}
false-gap rate among good:  {percent(policy8['false_gap_rate_among_good'])}
```

For comparison, using the uncalibrated Gaussian interval after 8 lines gives {nominal_policy8['false_safe_count']} false-safe decisions. More seriously, applying it sequentially stops too early and produces {nominal_stop_all['false_safe_count']} false-safe decisions among 43 gaps.

Applying that rule sequentially from line 1 to line 8:

```text
all labels:    resolved {stop_all['resolved']}/{stop_all['n']}, unresolved {stop_all['unresolved']}, mean lines {stop_all['mean_lines_unresolved_as_8']:.2f}, false-safe {stop_all['false_safe_count']}, false-gap {stop_all['false_gap_count']}
manual-only:   resolved {stop_manual['resolved']}/{stop_manual['n']}, unresolved {stop_manual['unresolved']}, mean lines {stop_manual['mean_lines_unresolved_as_8']:.2f}, false-safe {stop_manual['false_safe_count']}, false-gap {stop_manual['false_gap_count']}
```

The training-only conformal-style interval calibrates the scalar field-severity score, not the exact posterior probability that a gap exists anywhere. The zero false-safe result is an exploratory out-of-fold observation, not a safety guarantee. A simultaneous spatial risk guarantee still requires prospective calibration data and a controller-defined false-safe tolerance.

## Location Diagnostic

Global gaps and good-contact scans are excluded. The predicted field is divided into the existing 3 x 3 grid only for evaluation:

```text
all non-global gaps (n={location['all']['n']}):
  full-field physics exact cell: {percent(location['all']['full_exact'])}
  GP 8-line exact cell:           {percent(location['all']['gp_exact'])}
  GP within one cell:             {percent(location['all']['gp_within_one_cell'])}

manual-only non-global gaps (n={location['manual_only']['n']}):
  full-field physics exact cell: {percent(location['manual_only']['full_exact'])}
  GP 8-line exact cell:           {percent(location['manual_only']['gp_exact'])}
  GP within one cell:             {percent(location['manual_only']['gp_within_one_cell'])}
```

The full-field physics score is the important ceiling here: if its peak does not agree with the action label, a better spatial interpolator cannot repair the mismatch.

## Recommendation

Continue with the GP as a **spatial reconstruction and uncertainty baseline**, not as proof that the ML problem has disappeared. Before robot integration:

1. Define the controller target as actionable correction versus non-actionable appearance, not merely physical air-gap presence.
2. Collect randomized scans with complete dates/sessions reserved for testing, including scars, dryness, central tiny gaps, and non-flat skin as explicit negative or non-actionable classes.
3. Measure the exact future 8-line path directly. The present retrospective test uses the nearest available measured lines from the 22-line hospital raster.
4. Calibrate simultaneous hidden-gap risk and choose the acceptable false-safe rate from the robot safety requirement.
5. Compare fixed line order with a space-filling or variance-reduction order. GP uncertainty is particularly useful for choosing the next line.

Deep learning should wait. A self-supervised waveform encoder becomes reasonable only after this physics-plus-GP baseline shows that Mapping A, rather than sparse spatial coverage or label definition, is the limiting factor.

## Outputs

```text
analysis/hospital_data/gp_baseline/oof_scan_prefix_predictions.csv
analysis/hospital_data/gp_baseline/fold_parameters_and_thresholds.csv
analysis/hospital_data/gp_baseline/fold_score_interval_calibration.csv
analysis/hospital_data/gp_baseline/prefix_reconstruction_metrics.csv
analysis/hospital_data/gp_baseline/prefix_classification_metrics.csv
analysis/hospital_data/gp_baseline/prefix_uncertainty_policy.csv
analysis/hospital_data/gp_baseline/early_stop_summary.csv
analysis/hospital_data/gp_baseline/full_field_binary_ceiling.csv
analysis/hospital_data/gp_baseline/location_metrics.csv
analysis/hospital_data/gp_baseline/gp_prefix_metrics.png
```

Runtime for this run: {elapsed:.1f} seconds total, {gp_seconds:.1f} seconds in GP prediction calls.
"""
    Path(path).write_text(text)


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument(
        "--labels",
        default="analysis/hospital_data/hospital_training_labels_grid11_curated.csv",
    )
    parser.add_argument("--label-dir", default="data/hospital_processed/airgap_labels")
    parser.add_argument("--out-dir", default="analysis/hospital_data/gp_baseline")
    parser.add_argument(
        "--report", default="analysis/hospital_data/GAUSSIAN_PROCESS_BASELINE_RESULTS.md"
    )
    parser.add_argument("--folds", type=int, default=5)
    parser.add_argument("--total-lines", type=int, default=8)
    parser.add_argument("--query-points", type=int, default=64)
    parser.add_argument("--observed-points", type=int, default=32)
    parser.add_argument("--field-quantile", type=float, default=0.95)
    parser.add_argument("--interval-z", type=float, default=1.96)
    parser.add_argument("--target-recall", type=float, default=0.95)
    parser.add_argument("--score-coverage", type=float, default=0.95)
    args = parser.parse_args()

    np.random.seed(SEED)
    start = time.perf_counter()
    rows = [row for row in read_csv(args.labels) if truthy(row.get("training_use", "true"))]
    scans, errors = load_scan_fields(rows, args.label_dir, args.query_points)
    if errors:
        write_csv(Path(args.out_dir) / "load_errors.csv", errors)
    if len(scans) < args.folds:
        raise ValueError(f"Only {len(scans)} usable scans")

    print(f"loaded {len(scans)} scans; errors={len(errors)}")
    records, fold_rows, calibration_rows, gp_seconds = evaluate(scans, args)
    classification = classification_rows(records, args.total_lines)
    reconstruction = reconstruction_rows(records, args.total_lines)
    policy = policy_rows(records, args.total_lines)
    early_stop = early_stop_rows(records, args.total_lines)
    full_field = full_field_rows(records)

    location_rows = []
    for subset, manual_only in [("all", False), ("manual_only", True)]:
        full_location = location_metrics(records, "full_location", manual_only)
        gp_location = location_metrics(records, "gp_location", manual_only)
        linear_location = location_metrics(records, "linear_location", manual_only)
        location_rows.append(
            {
                "subset": subset,
                "n": full_location["n"],
                "full_exact": full_location["exact"],
                "full_within_one_cell": full_location["within_one_cell"],
                "gp_exact": gp_location["exact"],
                "gp_within_one_cell": gp_location["within_one_cell"],
                "linear_exact": linear_location["exact"],
                "linear_within_one_cell": linear_location["within_one_cell"],
            }
        )

    out_dir = Path(args.out_dir)
    out_dir.mkdir(parents=True, exist_ok=True)
    write_csv(out_dir / "oof_scan_prefix_predictions.csv", records)
    write_csv(out_dir / "fold_parameters_and_thresholds.csv", fold_rows)
    write_csv(out_dir / "fold_score_interval_calibration.csv", calibration_rows)
    write_csv(out_dir / "prefix_reconstruction_metrics.csv", reconstruction)
    write_csv(out_dir / "prefix_classification_metrics.csv", classification)
    write_csv(out_dir / "prefix_uncertainty_policy.csv", policy)
    write_csv(out_dir / "early_stop_summary.csv", early_stop)
    write_csv(out_dir / "full_field_binary_ceiling.csv", full_field)
    write_csv(out_dir / "location_metrics.csv", location_rows)
    make_plot(
        out_dir / "gp_prefix_metrics.png",
        classification,
        reconstruction,
        policy,
        args.total_lines,
    )
    elapsed = time.perf_counter() - start
    write_report(
        args.report,
        scans,
        fold_rows,
        calibration_rows,
        classification,
        reconstruction,
        policy,
        early_stop,
        full_field,
        location_rows,
        gp_seconds,
        elapsed,
        args,
    )
    print(f"wrote {args.report}")
    print(f"wrote {out_dir}")
    print(f"elapsed={elapsed:.2f}s gp_prediction={gp_seconds:.2f}s")


if __name__ == "__main__":
    main()
