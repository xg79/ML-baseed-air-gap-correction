#!/usr/bin/env python3
"""Plot hospital severity, p2p amplitude, and original-client centroids.

The waveform processing and air/no-air decision reproduce the method in
``air_gap_client_original.py``.  A single air reference and time axis from the
T076 calibration scan are used for every compatible hospital scan so that the
continuous severity values are calculated against the same reference.
"""

import argparse
import csv
import json
from pathlib import Path

import matplotlib

matplotlib.use("Agg")
import matplotlib.pyplot as plt
from matplotlib.colors import ListedColormap
from matplotlib.lines import Line2D
from matplotlib.patches import Rectangle
import numpy as np


PROJECT_ROOT = Path(__file__).resolve().parents[2]
DEFAULT_MANIFEST = (
    PROJECT_ROOT
    / "analysis"
    / "hospital_data"
    / "hospital_final_labels_grid11_curated.csv"
)
DEFAULT_REFERENCE = (
    PROJECT_ROOT / "21.03.26" / "T076" / "calibration_1774087768.npz"
)
DEFAULT_OUTPUT_DIR = (
    PROJECT_ROOT
    / "hospital_airgap_gp"
    / "results"
    / "hospital_original_client_comparison"
)

ORIGINAL_BASE_THRESHOLD = -1.5
FREQUENCY_LOW_THZ = 0.1
FREQUENCY_HIGH_THZ = 1.0
GRID_X = ["left", "center", "right"]
GRID_Y = ["bottom", "middle", "top"]


def load_manifest(path):
    with Path(path).open(newline="") as stream:
        rows = list(csv.DictReader(stream))
    # The excised tissue scans are deliberately and strictly excluded.
    return [row for row in rows if row.get("region_type") in {"control", "ROI"}]


def load_shared_reference(path):
    with np.load(path, allow_pickle=True) as data:
        if "ref" in data.files:
            reference_key = "ref"
        elif "ref_start" in data.files:
            reference_key = "ref_start"
        else:
            raise KeyError(f"No ref or ref_start array in {path}")
        if "time" not in data.files:
            raise KeyError(f"No time array in {path}")
        reference = np.asarray(data[reference_key], dtype=np.float64).reshape(-1)
        time_axis = np.asarray(data["time"], dtype=np.float64).reshape(-1)
    if len(reference) != len(time_axis):
        raise ValueError(
            f"Reference/time length mismatch: {len(reference)} != {len(time_axis)}"
        )
    return reference, time_axis, reference_key


def load_scan(path, waveform_length):
    with np.load(path, allow_pickle=True) as data:
        if "wfs" not in data.files:
            raise ValueError("missing_wfs")
        if "coords" not in data.files:
            raise ValueError("missing_coords")
        waveforms = np.asarray(data["wfs"], dtype=np.float64)
        coords = np.asarray(data["coords"], dtype=np.float64)

    if waveforms.ndim == 1:
        if waveforms.size % waveform_length:
            raise ValueError(f"bad_flat_wfs_size_{waveforms.size}")
        waveforms = waveforms.reshape(-1, waveform_length)
    elif waveforms.ndim == 2 and waveforms.shape[0] == waveform_length:
        if waveforms.shape[1] != waveform_length:
            waveforms = waveforms.T
    if waveforms.ndim != 2:
        raise ValueError(f"bad_wfs_shape_{waveforms.shape}")
    if waveforms.shape[1] != waveform_length:
        raise ValueError(
            f"reference_wfs_length_mismatch_{waveform_length}_{waveforms.shape[1]}"
        )
    if coords.ndim != 2 or coords.shape[1] < 2:
        raise ValueError(f"bad_coords_shape_{coords.shape}")
    if len(coords) != len(waveforms):
        raise ValueError(
            f"coords_wfs_length_mismatch_{len(coords)}_{len(waveforms)}"
        )
    return waveforms, coords[:, :2]


def compute_waveform_maps(
    waveforms,
    reference,
    time_axis,
    base_threshold=ORIGINAL_BASE_THRESHOLD,
    chunk_size=256,
):
    """Reproduce the original frequency-domain errors and decision rule."""
    waveforms = np.asarray(waveforms, dtype=np.float64)
    reference = np.asarray(reference, dtype=np.float64)
    half = waveforms.shape[1] // 2
    if half < 2 or len(reference) != waveforms.shape[1]:
        raise ValueError("Waveforms and reference must have equal, usable lengths")

    dt = float(time_axis[1] - time_axis[0])
    frequency = np.fft.rfftfreq(half, dt)
    band = (frequency > FREQUENCY_LOW_THZ) & (
        frequency < FREQUENCY_HIGH_THZ
    )
    if not np.any(band):
        raise ValueError("The 0.1-1.0 THz FFT band is empty")

    with np.errstate(divide="ignore", invalid="ignore", over="ignore"):
        reference_first = np.fft.rfft(reference[:half], n=half)
        reference_second = np.fft.rfft(reference[half : 2 * half], n=half)
        reference_ratio = reference_second / reference_first

    count = len(waveforms)
    amplitude_error_log = np.empty(count, dtype=np.float64)
    phase_error_log = np.empty(count, dtype=np.float64)
    p2p = np.ptp(waveforms[:, half : 2 * half], axis=1)

    for start in range(0, count, chunk_size):
        stop = min(count, start + chunk_size)
        batch = waveforms[start:stop]
        with np.errstate(divide="ignore", invalid="ignore", over="ignore"):
            sample_first = np.fft.rfft(batch[:, :half], n=half, axis=1)
            sample_second = np.fft.rfft(
                batch[:, half : 2 * half], n=half, axis=1
            )
            sample_ratio = sample_second / sample_first
            impedance = sample_ratio / reference_ratio[None, :]
            impedance = impedance[:, band]
            amplitude = np.abs(impedance)
            phase = np.angle(impedance)
            amplitude_error_log[start:stop] = np.log(
                np.sqrt(np.mean((amplitude - 1.0) ** 2, axis=1))
            )
            phase_error_log[start:stop] = np.log(
                np.sqrt(np.mean(phase**2, axis=1))
            )

    # Original code: good only when both log-RMSE values are above -1.5.
    good_flags = (amplitude_error_log > base_threshold) & (
        phase_error_log > base_threshold
    )
    air_flags = ~good_flags
    severity = np.maximum(-amplitude_error_log, -phase_error_log)
    return {
        "p2p": p2p,
        "amplitude_error_log": amplitude_error_log,
        "phase_error_log": phase_error_log,
        "severity": severity,
        "air_flags": air_flags,
    }


def _largest_radius_component(points, radius):
    """Return DBSCAN(min_samples=2)'s largest cluster without sklearn.

    With min_samples=2 every point having at least one radius-neighbour is a
    core point, so DBSCAN clusters are exactly the connected components of the
    radius graph.  Isolated points remain noise.
    """
    points = np.asarray(points, dtype=np.float64)
    count = len(points)
    if count == 0:
        return np.empty(0, dtype=np.int64)

    parents = np.arange(count, dtype=np.int64)
    ranks = np.zeros(count, dtype=np.int8)
    has_neighbour = np.zeros(count, dtype=bool)
    buckets = {}

    def find(index):
        while parents[index] != index:
            parents[index] = parents[parents[index]]
            index = parents[index]
        return index

    def union(left, right):
        left_root = find(left)
        right_root = find(right)
        if left_root == right_root:
            return
        if ranks[left_root] < ranks[right_root]:
            left_root, right_root = right_root, left_root
        parents[right_root] = left_root
        if ranks[left_root] == ranks[right_root]:
            ranks[left_root] += 1

    radius_squared = radius * radius
    for index, point in enumerate(points):
        cell = tuple(np.floor(point / radius).astype(np.int64))
        for x_offset in (-1, 0, 1):
            for y_offset in (-1, 0, 1):
                neighbour_cell = (cell[0] + x_offset, cell[1] + y_offset)
                for neighbour in buckets.get(neighbour_cell, ()):
                    delta = point - points[neighbour]
                    if float(delta @ delta) <= radius_squared:
                        union(index, neighbour)
                        has_neighbour[index] = True
                        has_neighbour[neighbour] = True
        buckets.setdefault(cell, []).append(index)

    components = {}
    for index in np.flatnonzero(has_neighbour):
        components.setdefault(find(int(index)), []).append(int(index))
    if not components:
        return np.empty(0, dtype=np.int64)

    # sklearn numbers clusters in first-encounter order; preserve its tie rule.
    ordered = sorted(components.values(), key=lambda indices: indices[0])
    return np.asarray(max(ordered, key=len), dtype=np.int64)


def original_largest_cluster(coords, air_flags):
    air_points = np.asarray(coords, dtype=np.float64)[air_flags]
    if len(air_points) == 0:
        return None, np.empty((0, 2), dtype=np.float64), 0.0

    differences = np.linalg.norm(np.diff(coords, axis=0), axis=1)
    nonzero = differences[differences > 1e-6]
    spacing = float(np.median(nonzero)) if len(nonzero) else 1.0
    eps = max(spacing * 3.0, 1e-6)
    indices = _largest_radius_component(air_points, eps)
    # This is the original client's fallback when DBSCAN finds only noise.
    cluster = air_points if len(indices) == 0 else air_points[indices]
    centroid = np.mean(cluster, axis=0)
    return centroid, cluster, eps


def label_cell_bounds(label, bounds):
    if not label or label in {"good_contact", "global_gap"}:
        return None
    base = label[:-4] if label.endswith("_gap") else label
    parts = base.split("_")
    if len(parts) != 2 or parts[0] not in GRID_Y or parts[1] not in GRID_X:
        return None
    xmin, xmax, ymin, ymax = bounds
    x_edges = np.linspace(xmin, xmax, 4)
    y_edges = np.linspace(ymin, ymax, 4)
    x_index = GRID_X.index(parts[1])
    y_index = GRID_Y.index(parts[0])
    return (
        float(x_edges[x_index]),
        float(x_edges[x_index + 1]),
        float(y_edges[y_index]),
        float(y_edges[y_index + 1]),
    )


def draw_scan_label(axis, row, bounds):
    if str(row.get("final_label_valid", "")).lower() != "true":
        return
    label = row.get("final_label_11class", "")
    xmin, xmax, ymin, ymax = bounds
    if label == "good_contact":
        axis.add_patch(
            Rectangle(
                (xmin, ymin),
                xmax - xmin,
                ymax - ymin,
                fill=False,
                edgecolor="#00b050",
                linewidth=1.6,
                linestyle="--",
            )
        )
    elif label == "global_gap":
        axis.add_patch(
            Rectangle(
                (xmin, ymin),
                xmax - xmin,
                ymax - ymin,
                fill=False,
                edgecolor="#00e5ff",
                linewidth=2.2,
                linestyle="--",
            )
        )
    else:
        cell = label_cell_bounds(label, bounds)
        if cell is not None:
            x0, x1, y0, y1 = cell
            axis.add_patch(
                Rectangle(
                    (x0, y0),
                    x1 - x0,
                    y1 - y0,
                    fill=False,
                    edgecolor="#00e5ff",
                    linewidth=2.2,
                    linestyle="--",
                )
            )


def _finite_limits(values, fallback=(0.0, 1.0)):
    values = np.asarray(values, dtype=np.float64)
    finite = values[np.isfinite(values)]
    if not len(finite):
        return fallback
    low, high = np.percentile(finite, [1.0, 99.0])
    if high <= low:
        high = low + 1.0
    return float(low), float(high)


def plot_scan(record, output_path, p2p_limits, severity_limits, base_threshold):
    row = record["row"]
    coords = record["coords"]
    maps = record["maps"]
    centroid = record["centroid"]
    cluster = record["cluster"]
    air_flags = maps["air_flags"]
    bounds = (
        float(np.min(coords[:, 0])),
        float(np.max(coords[:, 0])),
        float(np.min(coords[:, 1])),
        float(np.max(coords[:, 1])),
    )

    figure, axes = plt.subplots(1, 3, figsize=(18, 5.8), constrained_layout=True)
    severity_axis, p2p_axis, original_axis = axes

    severity_plot = severity_axis.scatter(
        coords[:, 0],
        coords[:, 1],
        c=maps["severity"],
        s=9,
        linewidths=0,
        cmap="magma",
        vmin=severity_limits[0],
        vmax=severity_limits[1],
        rasterized=True,
    )
    severity_colorbar = figure.colorbar(
        severity_plot, ax=severity_axis, label="Combined severity"
    )
    severity_threshold = -base_threshold
    severity_colorbar.ax.axhline(severity_threshold, color="#00e5ff", linewidth=2)
    severity_axis.set_title(
        "Severity map\nmax(-log amplitude RMSE, -log phase RMSE)"
    )

    p2p_plot = p2p_axis.scatter(
        coords[:, 0],
        coords[:, 1],
        c=maps["p2p"],
        s=9,
        linewidths=0,
        cmap="viridis",
        vmin=p2p_limits[0],
        vmax=p2p_limits[1],
        rasterized=True,
    )
    figure.colorbar(p2p_plot, ax=p2p_axis, label="Second-pulse p2p (raw units)")
    p2p_axis.set_title("Measured amplitude map\nsecond-pulse peak-to-peak")

    original_axis.scatter(
        coords[~air_flags, 0],
        coords[~air_flags, 1],
        c="#2ca02c",
        s=8,
        linewidths=0,
        rasterized=True,
    )
    original_axis.scatter(
        coords[air_flags, 0],
        coords[air_flags, 1],
        c="#d62728",
        s=8,
        linewidths=0,
        rasterized=True,
    )
    if len(cluster):
        original_axis.scatter(
            cluster[:, 0],
            cluster[:, 1],
            facecolors="none",
            edgecolors="#ffd400",
            s=23,
            linewidths=0.65,
            rasterized=True,
        )
    if centroid is not None:
        original_axis.scatter(
            centroid[0],
            centroid[1],
            c="black",
            edgecolors="white",
            marker="*",
            s=190,
            linewidths=0.8,
            zorder=6,
        )
    legend_handles = [
        Line2D([], [], marker="o", linestyle="", color="#2ca02c", label="good"),
        Line2D([], [], marker="o", linestyle="", color="#d62728", label="air"),
        Line2D(
            [],
            [],
            marker="o",
            linestyle="",
            markerfacecolor="none",
            markeredgecolor="#ffd400",
            label="largest cluster",
        ),
        Line2D([], [], marker="*", linestyle="", color="black", label="centroid"),
    ]
    original_axis.legend(handles=legend_handles, loc="best", fontsize=8)
    original_axis.set_title(
        f"air_gap_client_original output\nbase threshold = {base_threshold:g}"
    )

    for axis in axes:
        draw_scan_label(axis, row, bounds)
        axis.set_xlim(bounds[0], bounds[1])
        axis.set_ylim(bounds[2], bounds[3])
        axis.set_aspect("equal", adjustable="box")
        axis.set_xlabel("Stage x (mm)")
        axis.set_ylabel("Stage y (mm)")

    label_valid = str(row.get("final_label_valid", "")).lower() == "true"
    accepted_label = row.get("final_label_11class", "") if label_valid else "unresolved"
    label_source = row.get("final_label_source", "") or "none"
    if centroid is None:
        centroid_text = "none"
    else:
        centroid_text = f"({centroid[0]:.2f}, {centroid[1]:.2f}) mm"
    figure.suptitle(
        f"{row['scan_id']} | accepted scan label: {accepted_label} "
        f"[{label_source}] | original centroid: {centroid_text}\n"
        "Dashed outline is scan-level only; waveform maps use the shared "
        "T076 calibration air reference",
        fontsize=13,
    )
    output_path = Path(output_path)
    output_path.parent.mkdir(parents=True, exist_ok=True)
    figure.savefig(output_path, dpi=160, bbox_inches="tight")
    plt.close(figure)


def write_csv(path, rows, fieldnames=None):
    path = Path(path)
    path.parent.mkdir(parents=True, exist_ok=True)
    if fieldnames is None:
        fieldnames = list(rows[0]) if rows else []
    with path.open("w", newline="") as stream:
        writer = csv.DictWriter(stream, fieldnames=fieldnames)
        writer.writeheader()
        writer.writerows(rows)


def write_readme(
    path,
    processed_count,
    skipped_count,
    manual_count,
    pseudo_count,
    unresolved_count,
    reference_path,
    reference_key,
    base_threshold,
    p2p_limits,
    severity_limits,
):
    severity_threshold = -base_threshold
    text = f"""# Hospital Severity and Original-Client Comparison

## Summary

- Full control/ROI scans plotted: `{processed_count}`
- Point-only or unusable control/ROI records skipped: `{skipped_count}`
- Excised ROI scans included: `0`
- Manually labelled scans: `{manual_count}`
- Accepted pseudo-labelled scans: `{pseudo_count}`
- Unresolved full scans shown for inspection: `{unresolved_count}`
- Shared air reference: `{reference_path}` (array `{reference_key}`)
- Original client base threshold: `{base_threshold:g}`

Every full scan has one three-panel figure containing the continuous severity
map, the measured second-pulse peak-to-peak amplitude, and the air/no-air map
plus largest-cluster centroid produced by the original client rule.

No GP, interpolation, or fitted kernel is used in these figures. Every plotted
point comes from a measured hospital waveform. This is the deterministic
baseline against which a trained GP should be evaluated.

## Method

For each measured waveform, the first and second temporal halves are Fourier
transformed. The sample transfer ratio is divided by the corresponding ratio
from the shared T076 calibration reference over `0.1 < f < 1.0 THz`:

```text
M_sample(f) = FFT(sample_second) / FFT(sample_first)
M_ref(f)    = FFT(ref_second) / FFT(ref_first)
Z(f)        = M_sample(f) / M_ref(f)

e_amp   = log(sqrt(mean((abs(Z) - 1)^2)))
e_phase = log(sqrt(mean(angle(Z)^2)))
severity = max(-e_amp, -e_phase)
```

The original code calls a point air-like unless **both** `e_amp` and
`e_phase` are greater than `{base_threshold:g}`. This is equivalent to
`severity >= {severity_threshold:g}`. Air-like points are clustered with the
original DBSCAN settings (`eps = 3 x median consecutive coordinate spacing`,
`min_samples = 2`), and the output is the centroid of the largest cluster.

The p2p map is independent of the reference:

```text
p2p = max(sample_second) - min(sample_second)
```

## Plot Scales

- Severity colour range: `{severity_limits[0]:g}` to `{severity_limits[1]:g}`
- Shared p2p colour range (1st-99th percentile): `{p2p_limits[0]:.6g}` to
  `{p2p_limits[1]:.6g}` raw waveform units

Using shared colour limits makes patient-to-patient visual comparison valid.
Values outside the p2p percentile range are colour-clipped but remain unchanged
in the saved NPZ arrays and CSV statistics.

## Label Limitation

The dashed overlay and title show the accepted scan-level label. These labels
are not registered pixel-level air-gap masks. In particular, they cannot prove
that each severity pixel is spatially correct. Rows marked `pseudo_ok` are also
not independent manual ground truth. This output is therefore a diagnostic
comparison to use before fitting and validating GP kernel hyperparameters.

## Outputs

- `figures/<date>/<patient>/`: one three-panel PNG per full control/ROI scan
- `maps/`: computed severity, p2p, original flags, cluster, and centroid arrays
- `comparison_summary.csv`: one metrics row per plotted scan
- `skipped_scans.csv`: records that could not be plotted and the reason
- `run_metadata.json`: reference, thresholds, counts, and global plot scales

## Reproduce

```bash
python hospital_airgap_gp/scripts/plot_hospital_original_client_comparison.py
python -m unittest discover -s hospital_airgap_gp/tests \\
  -p 'test_original_client_comparison.py' -v
```
"""
    Path(path).write_text(text)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--manifest", default=str(DEFAULT_MANIFEST))
    parser.add_argument("--reference", default=str(DEFAULT_REFERENCE))
    parser.add_argument("--output-dir", default=str(DEFAULT_OUTPUT_DIR))
    parser.add_argument(
        "--base-threshold", type=float, default=ORIGINAL_BASE_THRESHOLD
    )
    parser.add_argument("--severity-min", type=float, default=0.0)
    parser.add_argument("--severity-max", type=float, default=4.0)
    parser.add_argument("--chunk-size", type=int, default=256)
    parser.add_argument("--max-scans", type=int)
    args = parser.parse_args()

    manifest_path = Path(args.manifest).resolve()
    reference_path = Path(args.reference).resolve()
    output_dir = Path(args.output_dir).resolve()
    map_dir = output_dir / "maps"
    figure_dir = output_dir / "figures"
    map_dir.mkdir(parents=True, exist_ok=True)
    figure_dir.mkdir(parents=True, exist_ok=True)

    reference, time_axis, reference_key = load_shared_reference(reference_path)
    rows = load_manifest(manifest_path)
    if args.max_scans is not None:
        rows = rows[: max(0, args.max_scans)]

    records = []
    skipped = []
    for index, row in enumerate(rows, start=1):
        source_path = Path(row["raw_file_path"])
        try:
            waveforms, coords = load_scan(source_path, len(reference))
            maps = compute_waveform_maps(
                waveforms,
                reference,
                time_axis,
                base_threshold=args.base_threshold,
                chunk_size=args.chunk_size,
            )
            centroid, cluster, dbscan_eps = original_largest_cluster(
                coords, maps["air_flags"]
            )
        except Exception as exc:
            skipped.append(
                {
                    "scan_id": row.get("scan_id", ""),
                    "patient_id": row.get("patient_id", ""),
                    "region_type": row.get("region_type", ""),
                    "raw_file_path": str(source_path),
                    "reason": str(exc),
                }
            )
            print(f"[{index}/{len(rows)}] skipped {row['scan_id']}: {exc}")
            continue

        map_path = map_dir / f"{row['scan_id']}_comparison.npz"
        np.savez_compressed(
            map_path,
            coords=coords.astype(np.float32),
            p2p=maps["p2p"].astype(np.float32),
            amplitude_error_log=maps["amplitude_error_log"].astype(np.float32),
            phase_error_log=maps["phase_error_log"].astype(np.float32),
            severity=maps["severity"].astype(np.float32),
            original_air_flags=maps["air_flags"].astype(bool),
            original_largest_cluster=cluster.astype(np.float32),
            original_centroid=np.asarray(
                [np.nan, np.nan] if centroid is None else centroid,
                dtype=np.float32,
            ),
            original_dbscan_eps_mm=np.float32(dbscan_eps),
            original_base_threshold=np.float32(args.base_threshold),
            shared_reference_path=np.asarray(str(reference_path)),
            source_file=np.asarray(str(source_path.resolve())),
        )
        records.append(
            {
                "row": row,
                "coords": coords,
                "maps": maps,
                "centroid": centroid,
                "cluster": cluster,
                "dbscan_eps": dbscan_eps,
                "map_path": map_path,
            }
        )
        print(f"[{index}/{len(rows)}] processed {row['scan_id']}")

    all_p2p = np.concatenate([record["maps"]["p2p"] for record in records])
    p2p_limits = _finite_limits(all_p2p)
    severity_limits = (float(args.severity_min), float(args.severity_max))
    summary_rows = []
    for index, record in enumerate(records, start=1):
        row = record["row"]
        maps = record["maps"]
        centroid = record["centroid"]
        figure_path = (
            figure_dir
            / row["date_folder"]
            / row["patient_id"]
            / f"{row['scan_id']}.png"
        )
        plot_scan(
            record,
            figure_path,
            p2p_limits,
            severity_limits,
            args.base_threshold,
        )
        finite_severity = maps["severity"][np.isfinite(maps["severity"])]
        summary_rows.append(
            {
                "scan_id": row["scan_id"],
                "date_folder": row["date_folder"],
                "patient_id": row["patient_id"],
                "region_type": row["region_type"],
                "final_label_11class": row.get("final_label_11class", ""),
                "final_label_source": row.get("final_label_source", ""),
                "final_label_valid": row.get("final_label_valid", ""),
                "total_points": str(len(record["coords"])),
                "original_air_points": str(int(np.sum(maps["air_flags"]))),
                "original_air_fraction": f"{float(np.mean(maps['air_flags'])):.8f}",
                "original_cluster_points": str(len(record["cluster"])),
                "original_centroid_x_mm": ""
                if centroid is None
                else f"{centroid[0]:.8f}",
                "original_centroid_y_mm": ""
                if centroid is None
                else f"{centroid[1]:.8f}",
                "original_dbscan_eps_mm": f"{record['dbscan_eps']:.8f}",
                "severity_min": ""
                if not len(finite_severity)
                else f"{np.min(finite_severity):.8f}",
                "severity_median": ""
                if not len(finite_severity)
                else f"{np.median(finite_severity):.8f}",
                "severity_max": ""
                if not len(finite_severity)
                else f"{np.max(finite_severity):.8f}",
                "severity_nonfinite_points": str(
                    int(np.sum(~np.isfinite(maps["severity"])))
                ),
                "p2p_min": f"{np.min(maps['p2p']):.8f}",
                "p2p_median": f"{np.median(maps['p2p']):.8f}",
                "p2p_max": f"{np.max(maps['p2p']):.8f}",
                "raw_file_path": str(Path(row["raw_file_path"]).resolve()),
                "map_path": str(record["map_path"]),
                "figure_path": str(figure_path),
            }
        )
        if index % 10 == 0 or index == len(records):
            print(f"[{index}/{len(records)}] figures written")

    write_csv(output_dir / "comparison_summary.csv", summary_rows)
    write_csv(
        output_dir / "skipped_scans.csv",
        skipped,
        ["scan_id", "patient_id", "region_type", "raw_file_path", "reason"],
    )

    source_counts = {}
    for record in records:
        source = record["row"].get("final_label_source", "") or "unresolved"
        source_counts[source] = source_counts.get(source, 0) + 1
    metadata = {
        "manifest": str(manifest_path),
        "shared_reference": str(reference_path),
        "shared_reference_key": reference_key,
        "waveform_length": int(len(reference)),
        "time_step": float(time_axis[1] - time_axis[0]),
        "frequency_band_thz": [FREQUENCY_LOW_THZ, FREQUENCY_HIGH_THZ],
        "original_base_threshold": float(args.base_threshold),
        "equivalent_severity_threshold": float(-args.base_threshold),
        "region_filter": ["control", "ROI"],
        "excised_roi_included": 0,
        "manifest_rows_considered": len(rows),
        "processed_scans": len(records),
        "skipped_records": len(skipped),
        "label_source_counts": source_counts,
        "severity_plot_limits": list(severity_limits),
        "p2p_plot_limits": list(p2p_limits),
    }
    (output_dir / "run_metadata.json").write_text(
        json.dumps(metadata, indent=2) + "\n"
    )
    write_readme(
        output_dir / "README.md",
        len(records),
        len(skipped),
        source_counts.get("manual", 0),
        source_counts.get("pseudo_ok", 0),
        source_counts.get("unresolved", 0),
        reference_path,
        reference_key,
        args.base_threshold,
        p2p_limits,
        severity_limits,
    )
    print(f"Wrote {len(records)} comparisons to {output_dir}")
    print(f"Skipped {len(skipped)} records; excised_ROI included: 0")


if __name__ == "__main__":
    main()
