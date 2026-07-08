import argparse
import csv
from pathlib import Path

import numpy as np
from scipy.interpolate import LinearNDInterpolator, NearestNDInterpolator, Rbf


GRID11_CLASS_NAMES = np.asarray(
    [
        "good_contact",
        "global_gap",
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
)

DEFAULT_FEATURES = [
    "p2p",
    "peak_amp",
    "peak_delay",
    "energy",
    "amp_rmse",
    "phase_rmse",
]


def truthy(value):
    return str(value).strip().lower() in {"1", "true", "yes", "y"}


def read_csv(path):
    with open(path, newline="") as f:
        return list(csv.DictReader(f))


def write_csv(path, rows, fieldnames):
    path = Path(path)
    path.parent.mkdir(parents=True, exist_ok=True)
    with path.open("w", newline="") as f:
        writer = csv.DictWriter(f, fieldnames=fieldnames)
        writer.writeheader()
        writer.writerows(rows)


def parse_csv_ints(value):
    if not value:
        return []
    return [int(part.strip()) for part in value.split(",") if part.strip()]


def select_feature_indices(feature_names, requested):
    feature_names = [str(name) for name in feature_names]
    if requested == ["all"]:
        return list(range(len(feature_names))), feature_names
    missing = [name for name in requested if name not in feature_names]
    if missing:
        raise ValueError(f"Missing feature(s): {missing}; available={feature_names}")
    return [feature_names.index(name) for name in requested], requested


def interpolate_surface(points, values, x_axis, y_axis, method, rbf_smooth, max_rbf_points):
    points = np.asarray(points, dtype=np.float64)
    values = np.asarray(values, dtype=np.float64)
    finite = np.isfinite(points).all(axis=1) & np.isfinite(values).all(axis=1)
    points = points[finite]
    values = values[finite]
    xx, yy = np.meshgrid(x_axis, y_axis)
    grid_points = np.column_stack([xx.ravel(), yy.ravel()])
    height = len(y_axis)
    width = len(x_axis)

    if len(points) < 4:
        raise ValueError(f"too_few_points_for_surface:{len(points)}")

    if method == "nearest":
        nearest = NearestNDInterpolator(points, values)
        surface = nearest(grid_points).reshape(height, width, values.shape[1])
        valid_mask = np.ones((height, width), dtype=bool)
        return np.moveaxis(surface.astype(np.float32), -1, 0), valid_mask

    if method == "gaussian_rbf":
        if len(points) > max_rbf_points:
            rng = np.random.default_rng(0)
            keep = np.sort(rng.choice(len(points), size=max_rbf_points, replace=False))
            rbf_points = points[keep]
            rbf_values = values[keep]
        else:
            rbf_points = points
            rbf_values = values

        channels = []
        for feature_idx in range(rbf_values.shape[1]):
            rbf = Rbf(
                rbf_points[:, 0],
                rbf_points[:, 1],
                rbf_values[:, feature_idx],
                function="gaussian",
                smooth=rbf_smooth,
            )
            channels.append(rbf(xx, yy).astype(np.float32))
        valid_mask = np.ones((height, width), dtype=bool)
        return np.stack(channels, axis=0), valid_mask

    if method != "linear":
        raise ValueError(f"unknown_method:{method}")

    try:
        linear = LinearNDInterpolator(points, values, fill_value=np.nan)
        surface_hwc = linear(grid_points).reshape(height, width, values.shape[1])
        valid_mask = np.isfinite(surface_hwc).all(axis=2)
        if not np.all(valid_mask):
            nearest = NearestNDInterpolator(points, values)
            nearest_hwc = nearest(grid_points).reshape(height, width, values.shape[1])
            surface_hwc[~valid_mask] = nearest_hwc[~valid_mask]
        return np.moveaxis(surface_hwc.astype(np.float32), -1, 0), valid_mask
    except Exception:
        nearest = NearestNDInterpolator(points, values)
        surface_hwc = nearest(grid_points).reshape(height, width, values.shape[1])
        valid_mask = np.ones((height, width), dtype=bool)
        return np.moveaxis(surface_hwc.astype(np.float32), -1, 0), valid_mask


def bilinear_sample(surface, x_axis, y_axis, sample_xy):
    surface = np.asarray(surface, dtype=np.float32)
    sample_xy = np.asarray(sample_xy, dtype=np.float64)
    x_axis = np.asarray(x_axis, dtype=np.float64)
    y_axis = np.asarray(y_axis, dtype=np.float64)

    x_pos = (sample_xy[:, 0] - x_axis[0]) / (x_axis[-1] - x_axis[0]) * (len(x_axis) - 1)
    y_pos = (sample_xy[:, 1] - y_axis[0]) / (y_axis[-1] - y_axis[0]) * (len(y_axis) - 1)
    x_pos = np.clip(x_pos, 0, len(x_axis) - 1)
    y_pos = np.clip(y_pos, 0, len(y_axis) - 1)

    x0 = np.floor(x_pos).astype(np.int64)
    y0 = np.floor(y_pos).astype(np.int64)
    x1 = np.clip(x0 + 1, 0, len(x_axis) - 1)
    y1 = np.clip(y0 + 1, 0, len(y_axis) - 1)
    wx = (x_pos - x0).astype(np.float32)
    wy = (y_pos - y0).astype(np.float32)

    v00 = surface[:, y0, x0]
    v01 = surface[:, y1, x0]
    v10 = surface[:, y0, x1]
    v11 = surface[:, y1, x1]
    return (
        v00 * (1 - wx) * (1 - wy)
        + v10 * wx * (1 - wy)
        + v01 * (1 - wx) * wy
        + v11 * wx * wy
    ).astype(np.float32)


def make_grid_pattern(surface, x_axis, y_axis, grid_size):
    xs = np.linspace(x_axis[0], x_axis[-1], grid_size)
    ys = np.linspace(y_axis[0], y_axis[-1], grid_size)
    xx, yy = np.meshgrid(xs, ys)
    sampled = bilinear_sample(surface, x_axis, y_axis, np.column_stack([xx.ravel(), yy.ravel()]))
    return sampled.reshape(surface.shape[0], grid_size, grid_size), np.column_stack([xx.ravel(), yy.ravel()])


def make_line_pattern(surface, x_axis, y_axis, line_summary, n_lines, points_per_line):
    n_available = min(n_lines, len(line_summary))
    if n_available == 0:
        raise ValueError("no_line_summary")

    xs_forward = np.linspace(x_axis[0], x_axis[-1], points_per_line)
    all_xy = []
    for idx in range(n_available):
        y = float(line_summary[idx, 1])
        xs = xs_forward if idx % 2 == 0 else xs_forward[::-1]
        ys = np.full(points_per_line, y, dtype=np.float64)
        all_xy.append(np.column_stack([xs, ys]))
    sample_xy = np.vstack(all_xy)
    sampled = bilinear_sample(surface, x_axis, y_axis, sample_xy)
    return sampled.reshape(surface.shape[0], n_available, points_per_line), sample_xy


def make_fixed_zigzag_pattern(surface, x_axis, y_axis, total_lines, prefix_lines, points_per_line, margin_fraction):
    if total_lines <= 0:
        raise ValueError("fixed_zigzag_total_lines_must_be_positive")
    n_available = min(prefix_lines, total_lines)
    if n_available <= 0:
        raise ValueError("fixed_zigzag_prefix_lines_must_be_positive")

    x_span = float(x_axis[-1] - x_axis[0])
    y_span = float(y_axis[-1] - y_axis[0])
    x_start = float(x_axis[0] + x_span * margin_fraction)
    x_end = float(x_axis[-1] - x_span * margin_fraction)
    y_start = float(y_axis[0] + y_span * margin_fraction)
    y_end = float(y_axis[-1] - y_span * margin_fraction)

    xs_forward = np.linspace(x_start, x_end, points_per_line)
    y_levels = np.linspace(y_start, y_end, total_lines)
    all_xy = []
    for idx, y in enumerate(y_levels[:n_available]):
        xs = xs_forward if idx % 2 == 0 else xs_forward[::-1]
        ys = np.full(points_per_line, y, dtype=np.float64)
        all_xy.append(np.column_stack([xs, ys]))
    sample_xy = np.vstack(all_xy)
    sampled = bilinear_sample(surface, x_axis, y_axis, sample_xy)
    return sampled.reshape(surface.shape[0], n_available, points_per_line), sample_xy


def unique_average(x, values):
    order = np.argsort(x)
    x_sorted = np.asarray(x[order], dtype=np.float64)
    values_sorted = np.asarray(values[order], dtype=np.float32)
    unique_x, inverse = np.unique(x_sorted, return_inverse=True)
    if len(unique_x) == len(x_sorted):
        return unique_x, values_sorted
    averaged = np.zeros((len(unique_x), values_sorted.shape[1]), dtype=np.float32)
    counts = np.zeros(len(unique_x), dtype=np.float32)
    for idx, inv in enumerate(inverse):
        averaged[inv] += values_sorted[idx]
        counts[inv] += 1.0
    averaged /= counts[:, None]
    return unique_x, averaged


def make_measured_line_pattern(coords, features, line_id, line_summary, n_lines, points_per_line):
    n_available = min(n_lines, len(line_summary))
    if n_available == 0:
        raise ValueError("no_line_summary")

    x_min = float(np.nanmin(coords[:, 0]))
    x_max = float(np.nanmax(coords[:, 0]))
    xs_forward = np.linspace(x_min, x_max, points_per_line)
    channels = []
    all_xy = []
    for idx in range(n_available):
        mask = line_id == idx
        if not np.any(mask):
            line_values = np.full((points_per_line, features.shape[1]), np.nan, dtype=np.float32)
            y = float(line_summary[idx, 1])
        else:
            line_coords = coords[mask]
            line_features = features[mask]
            unique_x, averaged = unique_average(line_coords[:, 0], line_features)
            if len(unique_x) == 1:
                line_values = np.repeat(averaged, points_per_line, axis=0)
            else:
                interpolated = [
                    np.interp(xs_forward, unique_x, averaged[:, feature_idx])
                    for feature_idx in range(averaged.shape[1])
                ]
                line_values = np.stack(interpolated, axis=1).astype(np.float32)
            y = float(np.nanmedian(line_coords[:, 1]))

        xs = xs_forward
        if idx % 2 == 1:
            xs = xs_forward[::-1]
            line_values = line_values[::-1]
        channels.append(line_values)
        all_xy.append(np.column_stack([xs, np.full(points_per_line, y, dtype=np.float64)]))

    sampled = np.concatenate(channels, axis=0).T
    sample_xy = np.vstack(all_xy)
    return sampled.reshape(features.shape[1], n_available, points_per_line), sample_xy


def process_scan(row, label_dir, out_dir, args, requested_features):
    scan_id = row["scan_id"]
    label_path = Path(label_dir) / f"{scan_id}_airgap.npz"
    if not label_path.exists():
        return None, f"missing_label_npz:{label_path}"

    data = np.load(label_path, allow_pickle=True)
    coords = np.asarray(data["coords"], dtype=np.float64)
    line_id = np.asarray(data["line_id_per_sample"], dtype=np.int64)
    features = np.asarray(data["features"], dtype=np.float32)
    feature_names = [str(name) for name in data["feature_names"]]
    indices, selected_feature_names = select_feature_indices(feature_names, requested_features)
    selected_features = features[:, indices]

    pad_x = (float(np.nanmax(coords[:, 0])) - float(np.nanmin(coords[:, 0]))) * args.padding_fraction
    pad_y = (float(np.nanmax(coords[:, 1])) - float(np.nanmin(coords[:, 1]))) * args.padding_fraction
    x_axis = np.linspace(float(np.nanmin(coords[:, 0])) - pad_x, float(np.nanmax(coords[:, 0])) + pad_x, args.grid_size)
    y_axis = np.linspace(float(np.nanmin(coords[:, 1])) - pad_y, float(np.nanmax(coords[:, 1])) + pad_y, args.grid_size)

    surface, valid_mask = interpolate_surface(
        coords,
        selected_features,
        x_axis,
        y_axis,
        args.method,
        args.rbf_smooth,
        args.max_rbf_points,
    )

    output = {
        "scan_id": scan_id,
        "source_label_npz": str(label_path),
        "source_file": str(data["source_file"]),
        "x_axis": x_axis.astype(np.float32),
        "y_axis": y_axis.astype(np.float32),
        "surface": surface.astype(np.float32),
        "valid_mask": valid_mask.astype(bool),
        "feature_names": np.asarray(selected_feature_names),
        "final_label_11class": row["final_label_11class"],
        "robot_action_label": row.get("robot_action_label", row["final_label_11class"]),
        "label_source": row["final_label_source"],
        "class_names": GRID11_CLASS_NAMES,
        "class_index": int(np.where(GRID11_CLASS_NAMES == row["final_label_11class"])[0][0]),
        "line_summary": np.asarray(data["line_summary"], dtype=np.float32),
        "interpolation_method": args.method,
    }

    for grid_size in args.grid_patterns:
        pattern, xy = make_grid_pattern(surface, x_axis, y_axis, grid_size)
        output[f"pattern_grid_{grid_size}"] = pattern
        output[f"pattern_grid_{grid_size}_xy"] = xy.astype(np.float32)

    for total_lines in args.fixed_zigzag_patterns:
        for n_lines in range(1, total_lines + 1):
            pattern, xy = make_fixed_zigzag_pattern(
                surface,
                x_axis,
                y_axis,
                total_lines,
                n_lines,
                args.points_per_line,
                args.fixed_zigzag_margin_fraction,
            )
            output[f"pattern_zigzag{total_lines}_first_{n_lines}_lines"] = pattern.astype(np.float32)
            output[f"pattern_zigzag{total_lines}_first_{n_lines}_lines_xy"] = xy.astype(np.float32)

    line_summary = np.asarray(data["line_summary"], dtype=np.float64)
    for n_lines in args.line_patterns:
        pattern, xy = make_line_pattern(surface, x_axis, y_axis, line_summary, n_lines, args.points_per_line)
        output[f"pattern_first_{n_lines}_lines"] = pattern
        output[f"pattern_first_{n_lines}_lines_xy"] = xy.astype(np.float32)
        measured_pattern, measured_xy = make_measured_line_pattern(
            coords,
            selected_features,
            line_id,
            line_summary,
            n_lines,
            args.points_per_line,
        )
        output[f"measured_first_{n_lines}_lines"] = measured_pattern.astype(np.float32)
        output[f"measured_first_{n_lines}_lines_xy"] = measured_xy.astype(np.float32)

    out_path = Path(out_dir) / f"{scan_id}_surface_patterns.npz"
    out_path.parent.mkdir(parents=True, exist_ok=True)
    np.savez_compressed(out_path, **output)
    return out_path, ""


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("--labels", default="analysis/hospital_data/hospital_training_labels_grid11_curated.csv")
    parser.add_argument("--label-dir", default="data/hospital_processed/airgap_labels")
    parser.add_argument("--out-dir", default="data/hospital_processed/surface_patterns")
    parser.add_argument("--index", default="analysis/hospital_data/surface_pattern_index.csv")
    parser.add_argument("--grid-size", type=int, default=64)
    parser.add_argument("--padding-fraction", type=float, default=0.0)
    parser.add_argument("--method", choices=["linear", "nearest", "gaussian_rbf"], default="linear")
    parser.add_argument("--rbf-smooth", type=float, default=0.1)
    parser.add_argument("--max-rbf-points", type=int, default=1200)
    parser.add_argument("--features", default=",".join(DEFAULT_FEATURES))
    parser.add_argument("--grid-patterns", default="16,32")
    parser.add_argument("--line-patterns", default="1,2,4,8")
    parser.add_argument("--fixed-zigzag-patterns", default="8")
    parser.add_argument("--fixed-zigzag-margin-fraction", type=float, default=0.0)
    parser.add_argument("--points-per-line", type=int, default=128)
    parser.add_argument("--max-scans", type=int, default=None)
    args = parser.parse_args()

    requested_features = [part.strip() for part in args.features.split(",") if part.strip()]
    args.grid_patterns = parse_csv_ints(args.grid_patterns)
    args.line_patterns = parse_csv_ints(args.line_patterns)
    args.fixed_zigzag_patterns = parse_csv_ints(args.fixed_zigzag_patterns)

    rows = [row for row in read_csv(args.labels) if truthy(row.get("training_use", "true"))]
    if args.max_scans:
        rows = rows[: args.max_scans]

    index_rows = []
    for idx, row in enumerate(rows, start=1):
        out_path, error = process_scan(row, args.label_dir, args.out_dir, args, requested_features)
        index_row = {
            "scan_id": row["scan_id"],
            "relative_path": row.get("relative_path", ""),
            "region_type": row.get("region_type", ""),
            "patient_id": row.get("patient_id", ""),
            "final_label_11class": row.get("final_label_11class", ""),
            "robot_action_label": row.get("robot_action_label", ""),
            "label_source": row.get("final_label_source", ""),
            "manual_artifact_type": row.get("manual_artifact_type", ""),
            "surface_pattern_path": str(out_path) if out_path else "",
            "error": error,
        }
        index_rows.append(index_row)
        status = "ok" if out_path else error
        print(f"[{idx}/{len(rows)}] {row['scan_id']} -> {status}")

    write_csv(args.index, index_rows, list(index_rows[0].keys()) if index_rows else [])
    print(f"wrote {args.index}")
    print(f"processed: {sum(1 for row in index_rows if row['surface_pattern_path'])}")
    print(f"errors: {sum(1 for row in index_rows if row['error'])}")


if __name__ == "__main__":
    main()
