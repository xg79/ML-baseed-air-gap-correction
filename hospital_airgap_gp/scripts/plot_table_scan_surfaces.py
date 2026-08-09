#!/usr/bin/env python3
"""Plot interpolated amplitude, phase, severity, and original-client outputs.

Each valid table scan is processed with the frequency-domain equations from
``air_gap_client_original.py``. The amplitude and phase log-RMSE values are
interpolated onto a complete regular 2D grid. Severity and the original
threshold rule are then evaluated on that full grid, followed by the original
largest-cluster centroid calculation.
"""

import argparse
import csv
import json
import sys
from pathlib import Path

import matplotlib

matplotlib.use("Agg")
import matplotlib.pyplot as plt
from matplotlib.colors import ListedColormap, Normalize
from matplotlib.lines import Line2D
import numpy as np
from scipy.interpolate import LinearNDInterpolator, NearestNDInterpolator


PROJECT_ROOT = Path(__file__).resolve().parents[2]
SCRIPT_DIR = Path(__file__).resolve().parent
if str(SCRIPT_DIR) not in sys.path:
    sys.path.insert(0, str(SCRIPT_DIR))

from plot_hospital_original_client_comparison import (  # noqa: E402
    ORIGINAL_BASE_THRESHOLD,
    compute_waveform_maps,
    original_largest_cluster,
)


DEFAULT_INPUT_DIR = PROJECT_ROOT / "table_scan"
DEFAULT_OUTPUT_DIR = DEFAULT_INPUT_DIR / "_surface_analysis"
REQUIRED_KEYS = {"time", "ref_start", "coords", "wfs"}
SUMMARY_FIELDS = [
    "file_name",
    "status",
    "error",
    "angle_deg",
    "acquisition_complete",
    "measured_samples",
    "grid_resolution",
    "x_min_mm",
    "x_max_mm",
    "y_min_mm",
    "y_max_mm",
    "interpolation",
    "linear_valid_fraction",
    "base_threshold",
    "severity_threshold",
    "measured_air_fraction",
    "surface_air_fraction",
    "measured_centroid_x_mm",
    "measured_centroid_y_mm",
    "surface_centroid_x_mm",
    "surface_centroid_y_mm",
    "surface_cluster_pixels",
    "surface_dbscan_eps_mm",
    "surface_severity_median",
    "surface_severity_p95",
    "surface_path",
    "figure_path",
]


def scalar(data, key, default=""):
    if key not in data.files:
        return default
    value = np.asarray(data[key])
    return value.item() if value.shape == () else value


def load_table_scan(path):
    path = Path(path)
    with np.load(path, allow_pickle=True) as data:
        missing = sorted(REQUIRED_KEYS - set(data.files))
        metadata = {
            "angle_deg": scalar(data, "angle_deg", ""),
            "acquisition_complete": scalar(data, "acquisition_complete", ""),
            "missing_keys": missing,
            "available_keys": list(data.files),
        }
        if missing:
            return None, metadata

        time_axis = np.asarray(data["time"], dtype=np.float64).reshape(-1)
        reference = np.asarray(data["ref_start"], dtype=np.float64).reshape(-1)
        coords = np.asarray(data["coords"], dtype=np.float64)
        waveforms = np.asarray(data["wfs"], dtype=np.float64)
        requested_path = (
            np.asarray(data["requested_stage_path_mm"], dtype=np.float64)
            if "requested_stage_path_mm" in data.files
            else np.empty((0, 2), dtype=np.float64)
        )

    if coords.ndim != 2 or coords.shape[1] < 2:
        raise ValueError(f"invalid coords shape: {coords.shape}")
    coords = coords[:, :2]
    if waveforms.ndim != 2:
        raise ValueError(f"invalid wfs shape: {waveforms.shape}")
    if waveforms.shape == (len(time_axis), len(coords)):
        waveforms = waveforms.T
    if waveforms.shape != (len(coords), len(time_axis)):
        raise ValueError(
            "coords/wfs/time mismatch: "
            f"coords={coords.shape}, wfs={waveforms.shape}, time={time_axis.shape}"
        )
    if len(reference) != len(time_axis):
        raise ValueError(
            f"reference/time mismatch: {len(reference)} != {len(time_axis)}"
        )
    if not (
        np.isfinite(coords).all()
        and np.isfinite(waveforms).all()
        and np.isfinite(reference).all()
        and np.isfinite(time_axis).all()
    ):
        raise ValueError("scan contains non-finite coordinates, waveforms, or reference")

    return {
        "path": path,
        "time": time_axis,
        "reference": reference,
        "coords": coords,
        "waveforms": waveforms,
        "requested_path": requested_path,
        **metadata,
    }, metadata


def intended_bounds(coords, requested_path):
    source = np.asarray(requested_path, dtype=np.float64)
    if source.ndim != 2 or source.shape[1] < 2 or len(source) < 2:
        source = np.asarray(coords, dtype=np.float64)
    xmin, ymin = np.min(source[:, :2], axis=0)
    xmax, ymax = np.max(source[:, :2], axis=0)
    if xmax <= xmin or ymax <= ymin:
        raise ValueError(f"invalid surface bounds: {(xmin, xmax, ymin, ymax)}")
    return float(xmin), float(xmax), float(ymin), float(ymax)


def regular_grid(bounds, resolution):
    xmin, xmax, ymin, ymax = bounds
    x_axis = np.linspace(xmin, xmax, resolution)
    y_axis = np.linspace(ymin, ymax, resolution)
    xx, yy = np.meshgrid(x_axis, y_axis)
    query = np.column_stack([xx.ravel(), yy.ravel()])
    return x_axis, y_axis, xx, yy, query


def _average_duplicate_points(points, values):
    unique, inverse = np.unique(points, axis=0, return_inverse=True)
    if len(unique) == len(points):
        return points, values
    sums = np.zeros((len(unique), values.shape[1]), dtype=np.float64)
    counts = np.zeros(len(unique), dtype=np.int64)
    np.add.at(sums, inverse, values)
    np.add.at(counts, inverse, 1)
    return unique, sums / counts[:, None]


def interpolate_feature_surfaces(coords, values, query, shape):
    """Linear interpolation with nearest fill outside the convex hull."""
    coords = np.asarray(coords, dtype=np.float64)
    values = np.asarray(values, dtype=np.float64)
    finite = np.isfinite(coords).all(axis=1) & np.isfinite(values).all(axis=1)
    points, values = _average_duplicate_points(coords[finite], values[finite])
    if len(points) < 4:
        raise ValueError(f"too few finite spatial samples: {len(points)}")

    try:
        linear = LinearNDInterpolator(points, values, fill_value=np.nan)
        interpolated = np.asarray(linear(query), dtype=np.float64)
        linear_valid = np.isfinite(interpolated).all(axis=1)
        method = "linear_with_nearest_boundary_fill"
    except Exception:
        interpolated = np.full((len(query), values.shape[1]), np.nan)
        linear_valid = np.zeros(len(query), dtype=bool)
        method = "nearest_fallback"

    if not np.all(linear_valid):
        nearest = NearestNDInterpolator(points, values)
        interpolated[~linear_valid] = nearest(query[~linear_valid])
    if not np.isfinite(interpolated).all():
        raise ValueError("interpolation produced non-finite values after nearest fill")

    height, width = shape
    surfaces = np.moveaxis(
        interpolated.reshape(height, width, values.shape[1]), -1, 0
    )
    return surfaces, linear_valid.reshape(shape), method


def centroid_fields(centroid):
    if centroid is None:
        return "", ""
    return float(centroid[0]), float(centroid[1])


def derive_evidence_maps(amplitude_error_log, phase_error_log, base_threshold):
    amplitude_error_log = np.asarray(amplitude_error_log, dtype=np.float64)
    phase_error_log = np.asarray(phase_error_log, dtype=np.float64)
    if amplitude_error_log.shape != phase_error_log.shape:
        raise ValueError(
            "amplitude and phase surfaces must have matching shapes: "
            f"{amplitude_error_log.shape} != {phase_error_log.shape}"
        )
    amplitude_evidence = -amplitude_error_log
    phase_evidence = -phase_error_log
    severity = np.maximum(amplitude_evidence, phase_evidence)
    air_mask = (amplitude_error_log <= base_threshold) | (
        phase_error_log <= base_threshold
    )
    return amplitude_evidence, phase_evidence, severity, air_mask


def process_scan(scan, resolution, base_threshold):
    measured = compute_waveform_maps(
        scan["waveforms"], scan["reference"], scan["time"]
    )
    bounds = intended_bounds(scan["coords"], scan["requested_path"])
    x_axis, y_axis, xx, yy, query = regular_grid(bounds, resolution)
    feature_values = np.column_stack(
        [measured["amplitude_error_log"], measured["phase_error_log"]]
    )
    feature_surfaces, linear_valid, interpolation = interpolate_feature_surfaces(
        scan["coords"], feature_values, query, xx.shape
    )
    amplitude_error_log, phase_error_log = feature_surfaces
    (
        amplitude_evidence,
        phase_evidence,
        severity,
        air_mask,
    ) = derive_evidence_maps(
        amplitude_error_log, phase_error_log, base_threshold
    )
    grid_centroid, grid_cluster, grid_eps = original_largest_cluster(
        query, air_mask.ravel()
    )
    measured_centroid, measured_cluster, measured_eps = original_largest_cluster(
        scan["coords"], measured["air_flags"]
    )
    cluster_mask = np.zeros(xx.size, dtype=bool)
    if len(grid_cluster):
        x_indices = np.rint(
            (grid_cluster[:, 0] - x_axis[0])
            / (x_axis[-1] - x_axis[0])
            * (len(x_axis) - 1)
        ).astype(int)
        y_indices = np.rint(
            (grid_cluster[:, 1] - y_axis[0])
            / (y_axis[-1] - y_axis[0])
            * (len(y_axis) - 1)
        ).astype(int)
        x_indices = np.clip(x_indices, 0, len(x_axis) - 1)
        y_indices = np.clip(y_indices, 0, len(y_axis) - 1)
        cluster_mask.reshape(xx.shape)[y_indices, x_indices] = True

    return {
        "scan": scan,
        "measured": measured,
        "bounds": bounds,
        "x_axis": x_axis,
        "y_axis": y_axis,
        "xx": xx,
        "yy": yy,
        "amplitude_error_log": amplitude_error_log,
        "phase_error_log": phase_error_log,
        "amplitude_evidence": amplitude_evidence,
        "phase_evidence": phase_evidence,
        "severity": severity,
        "air_mask": air_mask,
        "linear_valid_mask": linear_valid,
        "interpolation": interpolation,
        "centroid": grid_centroid,
        "cluster": grid_cluster,
        "cluster_mask": cluster_mask.reshape(xx.shape),
        "dbscan_eps_mm": grid_eps,
        "measured_centroid": measured_centroid,
        "measured_cluster": measured_cluster,
        "measured_dbscan_eps_mm": measured_eps,
        "base_threshold": base_threshold,
    }


def evidence_limits(records, severity_threshold):
    values = np.concatenate(
        [
            np.concatenate(
                [
                    record["amplitude_evidence"].ravel(),
                    record["phase_evidence"].ravel(),
                    record["severity"].ravel(),
                ]
            )
            for record in records
        ]
    )
    finite = values[np.isfinite(values)]
    low, high = np.percentile(finite, [1.0, 99.0])
    return min(float(low), 0.0), max(float(high), severity_threshold + 0.5)


def _threshold_contour(axis, record, values, threshold):
    if float(np.min(values)) <= threshold <= float(np.max(values)):
        axis.contour(
            record["xx"],
            record["yy"],
            values,
            levels=[threshold],
            colors="white",
            linewidths=1.2,
        )


def plot_record(record, output_path, color_limits, dpi):
    scan = record["scan"]
    threshold = -record["base_threshold"]
    norm = Normalize(vmin=color_limits[0], vmax=color_limits[1])
    figure, axes = plt.subplots(2, 2, figsize=(15, 12.5), constrained_layout=True)
    amplitude_axis, phase_axis, severity_axis, output_axis = axes.ravel()
    evidence_panels = [
        (
            amplitude_axis,
            record["amplitude_evidence"],
            "Amplitude evidence\n-log RMSE(|Z|, 1)",
        ),
        (
            phase_axis,
            record["phase_evidence"],
            "Phase evidence\n-log RMSE(angle(Z), 0)",
        ),
        (
            severity_axis,
            record["severity"],
            "Combined severity\nmax(amplitude evidence, phase evidence)",
        ),
    ]
    image = None
    for axis, values, title in evidence_panels:
        image = axis.pcolormesh(
            record["xx"],
            record["yy"],
            values,
            shading="auto",
            cmap="magma",
            norm=norm,
            rasterized=True,
        )
        _threshold_contour(axis, record, values, threshold)
        axis.set_title(title)

    colorbar = figure.colorbar(
        image,
        ax=[amplitude_axis, phase_axis, severity_axis],
        label="Gap evidence (larger is more air-like)",
        shrink=0.88,
    )
    colorbar.ax.axhline(threshold, color="#00e5ff", linewidth=2.0)

    output_axis.pcolormesh(
        record["xx"],
        record["yy"],
        record["air_mask"].astype(float),
        shading="auto",
        cmap=ListedColormap(["#2ca02c", "#d62728"]),
        vmin=0.0,
        vmax=1.0,
        rasterized=True,
    )
    if np.any(record["cluster_mask"]):
        output_axis.contour(
            record["xx"],
            record["yy"],
            record["cluster_mask"].astype(float),
            levels=[0.5],
            colors="#ffd400",
            linewidths=1.8,
        )
    if record["centroid"] is not None:
        output_axis.scatter(
            record["centroid"][0],
            record["centroid"][1],
            marker="*",
            s=210,
            c="black",
            edgecolors="white",
            linewidths=0.9,
            zorder=6,
        )
    if record["measured_centroid"] is not None:
        output_axis.scatter(
            record["measured_centroid"][0],
            record["measured_centroid"][1],
            marker="x",
            s=100,
            c="#00e5ff",
            linewidths=2.2,
            zorder=6,
        )
    output_axis.set_title(
        "air_gap_client_original rule on full interpolated plane\n"
        f"severity >= {threshold:g}; largest-cluster centroid"
    )
    output_axis.legend(
        handles=[
            Line2D([], [], marker="s", linestyle="", color="#2ca02c", label="good"),
            Line2D([], [], marker="s", linestyle="", color="#d62728", label="air"),
            Line2D([], [], color="#ffd400", linewidth=2, label="largest cluster"),
            Line2D([], [], marker="*", linestyle="", color="black", label="surface centroid"),
            Line2D([], [], marker="x", linestyle="", color="#00e5ff", label="measured-point centroid"),
        ],
        loc="best",
        fontsize=8,
    )

    xmin, xmax, ymin, ymax = record["bounds"]
    for axis in axes.ravel():
        axis.set_xlim(xmin, xmax)
        axis.set_ylim(ymin, ymax)
        axis.set_aspect("equal", adjustable="box")
        axis.set_xlabel("THz X (mm, +right)")
        axis.set_ylabel("THz Y (mm, +up)")

    angle = scan["angle_deg"]
    angle_text = "unknown" if angle == "" else f"{float(angle):g} deg"
    centroid_text = (
        "none"
        if record["centroid"] is None
        else f"({record['centroid'][0]:.2f}, {record['centroid'][1]:.2f}) mm"
    )
    figure.suptitle(
        f"{scan['path'].name} | angle={angle_text}\n"
        f"N={len(scan['coords'])}; linear coverage={np.mean(record['linear_valid_mask']):.1%}; "
        f"surface air={np.mean(record['air_mask']):.1%}; centroid={centroid_text}",
        fontsize=13,
    )
    output_path = Path(output_path)
    output_path.parent.mkdir(parents=True, exist_ok=True)
    figure.savefig(output_path, dpi=dpi, bbox_inches="tight")
    plt.close(figure)


def plot_skipped(path, metadata, output_path, dpi):
    missing = ", ".join(metadata.get("missing_keys", [])) or "unknown"
    figure, axis = plt.subplots(figsize=(10, 5.5), constrained_layout=True)
    axis.axis("off")
    axis.text(
        0.5,
        0.62,
        "No spatial surface can be generated",
        ha="center",
        va="center",
        fontsize=18,
        weight="bold",
    )
    axis.text(
        0.5,
        0.42,
        f"{Path(path).name}\nMissing required arrays: {missing}\n"
        "A full-plane plot requires matching coords and wfs arrays.",
        ha="center",
        va="center",
        fontsize=12,
    )
    output_path = Path(output_path)
    output_path.parent.mkdir(parents=True, exist_ok=True)
    figure.savefig(output_path, dpi=dpi, bbox_inches="tight")
    plt.close(figure)


def save_surface(record, output_path):
    centroid = (
        np.asarray([], dtype=np.float64)
        if record["centroid"] is None
        else np.asarray(record["centroid"], dtype=np.float64)
    )
    measured_centroid = (
        np.asarray([], dtype=np.float64)
        if record["measured_centroid"] is None
        else np.asarray(record["measured_centroid"], dtype=np.float64)
    )
    metadata = {
        "source_file": str(record["scan"]["path"]),
        "interpolation": record["interpolation"],
        "base_threshold": record["base_threshold"],
        "severity_threshold": -record["base_threshold"],
        "classification": (
            "air if interpolated amplitude_error_log <= base_threshold OR "
            "interpolated phase_error_log <= base_threshold"
        ),
        "severity": "max(-amplitude_error_log, -phase_error_log)",
        "reference": "per-file ref_start",
    }
    output_path = Path(output_path)
    output_path.parent.mkdir(parents=True, exist_ok=True)
    np.savez_compressed(
        output_path,
        x_axis=record["x_axis"].astype(np.float32),
        y_axis=record["y_axis"].astype(np.float32),
        amplitude_error_log=record["amplitude_error_log"].astype(np.float32),
        phase_error_log=record["phase_error_log"].astype(np.float32),
        amplitude_evidence=record["amplitude_evidence"].astype(np.float32),
        phase_evidence=record["phase_evidence"].astype(np.float32),
        severity=record["severity"].astype(np.float32),
        air_mask=record["air_mask"].astype(np.uint8),
        largest_cluster_mask=record["cluster_mask"].astype(np.uint8),
        linear_valid_mask=record["linear_valid_mask"].astype(np.uint8),
        centroid=centroid,
        measured_point_centroid=measured_centroid,
        metadata=np.asarray(json.dumps(metadata)),
    )


def summary_row(record, surface_path, figure_path, resolution):
    scan = record["scan"]
    measured_x, measured_y = centroid_fields(record["measured_centroid"])
    surface_x, surface_y = centroid_fields(record["centroid"])
    xmin, xmax, ymin, ymax = record["bounds"]
    return {
        "file_name": scan["path"].name,
        "status": "processed",
        "error": "",
        "angle_deg": scan["angle_deg"],
        "acquisition_complete": scan["acquisition_complete"],
        "measured_samples": len(scan["coords"]),
        "grid_resolution": f"{resolution}x{resolution}",
        "x_min_mm": xmin,
        "x_max_mm": xmax,
        "y_min_mm": ymin,
        "y_max_mm": ymax,
        "interpolation": record["interpolation"],
        "linear_valid_fraction": float(np.mean(record["linear_valid_mask"])),
        "base_threshold": record["base_threshold"],
        "severity_threshold": -record["base_threshold"],
        "measured_air_fraction": float(np.mean(record["measured"]["air_flags"])),
        "surface_air_fraction": float(np.mean(record["air_mask"])),
        "measured_centroid_x_mm": measured_x,
        "measured_centroid_y_mm": measured_y,
        "surface_centroid_x_mm": surface_x,
        "surface_centroid_y_mm": surface_y,
        "surface_cluster_pixels": len(record["cluster"]),
        "surface_dbscan_eps_mm": record["dbscan_eps_mm"],
        "surface_severity_median": float(np.median(record["severity"])),
        "surface_severity_p95": float(np.percentile(record["severity"], 95)),
        "surface_path": str(surface_path),
        "figure_path": str(figure_path),
    }


def skipped_row(path, metadata, figure_path):
    missing = metadata.get("missing_keys", [])
    return {
        **{field: "" for field in SUMMARY_FIELDS},
        "file_name": Path(path).name,
        "status": "skipped",
        "error": "missing_required_arrays:" + ",".join(missing),
        "angle_deg": metadata.get("angle_deg", ""),
        "acquisition_complete": metadata.get("acquisition_complete", ""),
        "figure_path": str(figure_path),
    }


def write_summary(path, rows):
    with Path(path).open("w", newline="") as stream:
        writer = csv.DictWriter(stream, fieldnames=SUMMARY_FIELDS)
        writer.writeheader()
        writer.writerows(rows)


def plot_angle_summary(rows, output_path, dpi):
    processed = [row for row in rows if row["status"] == "processed"]
    if not processed:
        return
    processed.sort(key=lambda row: float(row["angle_deg"]))
    angles = np.asarray([float(row["angle_deg"]) for row in processed])
    measured_air = np.asarray([float(row["measured_air_fraction"]) for row in processed])
    surface_air = np.asarray([float(row["surface_air_fraction"]) for row in processed])
    severity = np.asarray([float(row["surface_severity_median"]) for row in processed])

    figure, axes = plt.subplots(1, 2, figsize=(12, 4.8), constrained_layout=True)
    axes[0].plot(angles, measured_air, "o-", label="measured points")
    axes[0].plot(angles, surface_air, "s-", label="interpolated full plane")
    axes[0].set_xlabel("Table angle (deg)")
    axes[0].set_ylabel("Air-like fraction")
    axes[0].set_ylim(-0.03, 1.03)
    axes[0].grid(alpha=0.25)
    axes[0].legend()
    axes[0].set_title("Original-client air fraction")

    axes[1].plot(angles, severity, "o-", color="#d95f02")
    axes[1].axhline(1.5, color="black", linestyle="--", label="severity threshold")
    axes[1].set_xlabel("Table angle (deg)")
    axes[1].set_ylabel("Median full-plane severity")
    axes[1].grid(alpha=0.25)
    axes[1].legend()
    axes[1].set_title("Severity versus angle")
    figure.suptitle("Table-scan full-plane summary")
    figure.savefig(output_path, dpi=dpi, bbox_inches="tight")
    plt.close(figure)


def write_readme(output_dir, rows, resolution, base_threshold):
    processed = [row for row in rows if row["status"] == "processed"]
    skipped = [row for row in rows if row["status"] != "processed"]
    table_lines = []
    for row in sorted(processed, key=lambda item: float(item["angle_deg"])):
        centroid_text = "none"
        if row["surface_centroid_x_mm"] != "":
            centroid_text = (
                f"({float(row['surface_centroid_x_mm']):.2f}, "
                f"{float(row['surface_centroid_y_mm']):.2f})"
            )
        table_lines.append(
            f"| {row['angle_deg']} | {float(row['measured_air_fraction']):.1%} | "
            f"{float(row['surface_air_fraction']):.1%} | "
            f"{float(row['surface_severity_median']):.3f} | {centroid_text} |"
        )
    table_rows = "\n".join(table_lines)
    readme = f"""# Table Scan Surface Analysis

## Summary

- Input NPZ files: `{len(rows)}`
- Full spatial scans processed: `{len(processed)}`
- Incomplete files given diagnostic figures: `{len(skipped)}`
- Output grid: `{resolution} x {resolution}` over each requested full plane
- Per-file reference: `ref_start`
- Original base threshold: `{base_threshold:g}`
- Coordinate frame: THz front view (`+X` right, `+Y` up)

## Processing

At each real measured coordinate, the frequency-domain impedance ratio from
`air_gap_client_original.py` is converted into amplitude and phase log-RMSE.
Those two scalar maps are linearly interpolated over the full plane; pixels
outside the measured convex hull use nearest-neighbour fill. This does not
interpolate raw waveforms.

The full-plane outputs are then calculated as:

```text
amplitude_evidence = -amplitude_error_log
phase_evidence     = -phase_error_log
severity           = max(amplitude_evidence, phase_evidence)
air                = amplitude_error_log <= {base_threshold:g}
                     OR phase_error_log <= {base_threshold:g}
```

The original largest-cluster rule is applied to every interpolated grid pixel,
not only to a perimeter or sparse route. The black star is that full-plane
centroid; the cyan cross is the centroid from measured points before
interpolation.

Severity is retained only to reproduce and visualize the original-client
threshold rule. It is not an input to the route-only amplitude/phase GPs.

## Angle Summary

| Angle (deg) | Measured air | Surface air | Median severity | Surface centroid (mm) |
|---:|---:|---:|---:|---:|
{table_rows}

## Outputs

- `figures/`: one four-panel result or diagnostic figure per input NPZ
- `surfaces/`: interpolated arrays and masks for every complete scan
- `table_scan_summary.csv`: per-file numerical results
- `table_scan_angle_summary.png`: angle trend overview
"""
    (Path(output_dir) / "README.md").write_text(readme)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--input-dir", default=str(DEFAULT_INPUT_DIR))
    parser.add_argument("--output-dir", default=str(DEFAULT_OUTPUT_DIR))
    parser.add_argument("--resolution", type=int, default=161)
    parser.add_argument("--base-threshold", type=float, default=ORIGINAL_BASE_THRESHOLD)
    parser.add_argument("--dpi", type=int, default=150)
    args = parser.parse_args()
    if args.resolution < 16:
        parser.error("--resolution must be at least 16")

    input_dir = Path(args.input_dir).resolve()
    output_dir = Path(args.output_dir).resolve()
    figure_dir = output_dir / "figures"
    surface_dir = output_dir / "surfaces"
    figure_dir.mkdir(parents=True, exist_ok=True)
    surface_dir.mkdir(parents=True, exist_ok=True)
    paths = sorted(input_dir.glob("*.npz"))
    if not paths:
        raise FileNotFoundError(f"No NPZ files found in {input_dir}")

    records = []
    skipped = []
    for path in paths:
        try:
            scan, metadata = load_table_scan(path)
            if scan is None:
                skipped.append((path, metadata))
                continue
            records.append(process_scan(scan, args.resolution, args.base_threshold))
            print(f"processed features: {path.name}")
        except Exception as exc:
            skipped.append(
                (
                    path,
                    {
                        "angle_deg": "",
                        "acquisition_complete": "",
                        "missing_keys": [],
                        "processing_error": f"{type(exc).__name__}: {exc}",
                    },
                )
            )

    if not records:
        raise RuntimeError("No complete table scans could be processed")
    limits = evidence_limits(records, -args.base_threshold)
    rows = []
    for record in records:
        stem = record["scan"]["path"].stem
        figure_path = figure_dir / f"{stem}_surface_analysis.png"
        surface_path = surface_dir / f"{stem}_surfaces.npz"
        plot_record(record, figure_path, limits, args.dpi)
        save_surface(record, surface_path)
        rows.append(summary_row(record, surface_path, figure_path, args.resolution))
        print(f"wrote figure: {figure_path.name}")

    for path, metadata in skipped:
        figure_path = figure_dir / f"{path.stem}_surface_analysis.png"
        if metadata.get("processing_error"):
            metadata = dict(metadata)
            metadata["missing_keys"] = [metadata["processing_error"]]
        plot_skipped(path, metadata, figure_path, args.dpi)
        rows.append(skipped_row(path, metadata, figure_path))
        print(f"wrote diagnostic: {figure_path.name}")

    rows.sort(key=lambda row: row["file_name"])
    write_summary(output_dir / "table_scan_summary.csv", rows)
    plot_angle_summary(rows, output_dir / "table_scan_angle_summary.png", args.dpi)
    write_readme(output_dir, rows, args.resolution, args.base_threshold)
    run_metadata = {
        "input_dir": str(input_dir),
        "output_dir": str(output_dir),
        "input_files": len(paths),
        "processed_files": len(records),
        "skipped_files": len(skipped),
        "resolution": args.resolution,
        "base_threshold": args.base_threshold,
        "severity_threshold": -args.base_threshold,
        "evidence_color_limits": limits,
        "interpolation": "linear_with_nearest_boundary_fill",
        "raw_waveform_interpolation": False,
        "full_plane_original_rule": True,
    }
    (output_dir / "run_metadata.json").write_text(
        json.dumps(run_metadata, indent=2) + "\n"
    )
    print(f"Results written to {output_dir}")


if __name__ == "__main__":
    main()
