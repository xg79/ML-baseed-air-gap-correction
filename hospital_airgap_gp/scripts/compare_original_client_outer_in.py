#!/usr/bin/env python3
"""Compare full 22-line scans with a no-surface 4 mm outer-in replay.

The original-client point decisions were computed from real hospital
waveforms using the shared T076 reference. Because the hospital stage did not
physically acquire an outer-in path, planned route samples are snapped to the
nearest real measured point within the 1.5 mm sensor radius. No GP, waveform
interpolation, severity interpolation, or reconstructed 2D surface is used.
"""

import argparse
import csv
import hashlib
import json
import math
import sys
from collections import defaultdict
from pathlib import Path

import matplotlib

matplotlib.use("Agg")
import matplotlib.pyplot as plt
from matplotlib.lines import Line2D
import numpy as np
from scipy.spatial import cKDTree


PROJECT_ROOT = Path(__file__).resolve().parents[2]
ROOT_SCRIPTS = PROJECT_ROOT / "scripts"
LOCAL_SCRIPTS = Path(__file__).resolve().parent
for scripts_dir in (ROOT_SCRIPTS, LOCAL_SCRIPTS):
    if str(scripts_dir) not in sys.path:
        sys.path.insert(0, str(scripts_dir))

from hospital_airgap_utils import segment_zigzag_lines  # noqa: E402
from plot_hospital_original_client_comparison import (  # noqa: E402
    draw_scan_label,
    original_largest_cluster,
)


DEFAULT_INPUT_DIR = (
    PROJECT_ROOT
    / "hospital_airgap_gp"
    / "results"
    / "hospital_original_client_comparison"
)
DEFAULT_OUTPUT_DIR = (
    PROJECT_ROOT
    / "hospital_airgap_gp"
    / "results"
    / "original_client_outer_in_4mm"
)
ROUTE_FULL = "full_22_line"
ROUTE_OUTER = "outer_in_4mm"
GRID_X = ["left", "center", "right"]
GRID_Y = ["bottom", "middle", "top"]
BOOTSTRAP_METRICS = [
    "binary_accuracy",
    "balanced_accuracy",
    "gap_recall",
    "good_specificity",
    "exact_11class_accuracy",
    "localized_end_to_end_accuracy",
]


def read_csv(path):
    with Path(path).open(newline="") as stream:
        return list(csv.DictReader(stream))


def write_csv(path, rows, fieldnames=None):
    path = Path(path)
    path.parent.mkdir(parents=True, exist_ok=True)
    if fieldnames is None:
        fieldnames = list(rows[0]) if rows else []
    with path.open("w", newline="") as stream:
        writer = csv.DictWriter(stream, fieldnames=fieldnames)
        writer.writeheader()
        writer.writerows(rows)


def rectangular_spiral_vertices(bounds, pitch_mm):
    left, right, bottom, top = [float(value) for value in bounds]
    center = np.asarray([(left + right) / 2.0, (bottom + top) / 2.0])
    vertices = [(left, top)]
    tolerance = 1e-9
    while right - left > tolerance and top - bottom > tolerance:
        vertices.append((right, top))
        top -= pitch_mm
        if top < bottom - tolerance:
            break
        vertices.append((right, bottom))
        right -= pitch_mm
        if right < left - tolerance:
            break
        vertices.append((left, bottom))
        bottom += pitch_mm
        if bottom > top + tolerance:
            break
        vertices.append((left, top))
        left += pitch_mm
        if left > right + tolerance:
            break
    if np.linalg.norm(np.asarray(vertices[-1]) - center) > tolerance:
        vertices.append(tuple(center))
    return np.asarray(vertices, dtype=np.float64)


def sample_polyline(vertices, spacing_mm):
    vertices = np.asarray(vertices, dtype=np.float64)
    points = [vertices[0]]
    for start, end in zip(vertices[:-1], vertices[1:]):
        length = float(np.linalg.norm(end - start))
        if length < 1e-12:
            continue
        sample_count = max(1, int(math.ceil(length / spacing_mm)))
        for fraction in np.linspace(0.0, 1.0, sample_count + 1)[1:]:
            points.append(start + fraction * (end - start))
    points = np.asarray(points, dtype=np.float64)
    cumulative = np.concatenate(
        [[0.0], np.cumsum(np.linalg.norm(np.diff(points, axis=0), axis=1))]
    )
    return points, cumulative


def median_sampling_spacing(coords):
    differences = np.linalg.norm(np.diff(coords, axis=0), axis=1)
    positive = differences[differences > 1e-6]
    return float(np.median(positive)) if len(positive) else 0.3


def snap_route_to_measured_points(
    coords, route_points, maximum_distance_mm
):
    distances, indices = cKDTree(coords).query(route_points)
    matched = distances <= maximum_distance_mm
    selected_indices = []
    selected_distances = []
    seen = set()
    for index, distance in zip(indices[matched], distances[matched]):
        index = int(index)
        if index in seen:
            continue
        seen.add(index)
        selected_indices.append(index)
        selected_distances.append(float(distance))
    return (
        np.asarray(selected_indices, dtype=np.int64),
        np.asarray(selected_distances, dtype=np.float64),
        int(np.sum(~matched)),
        int(len(route_points)),
    )


def spot_coverage_fraction(query_coords, route_points, spot_diameter_mm):
    distances, _ = cKDTree(route_points).query(query_coords)
    return float(np.mean(distances <= spot_diameter_mm / 2.0)), float(
        np.max(distances)
    )


def content_hash(data):
    digest = hashlib.sha256()
    digest.update(np.asarray(data["coords"]).tobytes())
    digest.update(np.asarray(data["p2p"]).tobytes())
    return digest.hexdigest()


def select_unique_22_line_scans(input_dir):
    input_dir = Path(input_dir)
    summary_rows = {
        row["scan_id"]: row
        for row in read_csv(input_dir / "comparison_summary.csv")
    }
    candidates = []
    excluded = []
    for map_path in sorted((input_dir / "maps").glob("*_comparison.npz")):
        scan_id = map_path.name[: -len("_comparison.npz")]
        with np.load(map_path) as data:
            coords = np.asarray(data["coords"], dtype=np.float64)
            line_count = len(segment_zigzag_lines(coords)[3])
            scan_hash = content_hash(data)
        row = summary_rows[scan_id]
        if line_count != 22:
            excluded.append(
                {
                    "scan_id": scan_id,
                    "patient_id": row.get("patient_id", ""),
                    "region_type": row.get("region_type", ""),
                    "reason": f"not_22_lines_{line_count}",
                    "kept_scan_id": "",
                }
            )
            continue
        candidates.append(
            {
                "scan_id": scan_id,
                "map_path": map_path,
                "row": row,
                "content_hash": scan_hash,
            }
        )

    groups = defaultdict(list)
    for candidate in candidates:
        groups[candidate["content_hash"]].append(candidate)
    source_rank = {"manual": 0, "pseudo_ok": 1, "unresolved": 2}
    selected = []
    duplicates = []
    for group in groups.values():
        group.sort(
            key=lambda item: (
                source_rank.get(item["row"].get("final_label_source", ""), 9),
                "_22" in item["scan_id"],
                len(item["scan_id"]),
                item["scan_id"],
            )
        )
        kept = group[0]
        selected.append(kept)
        for duplicate in group[1:]:
            duplicate_row = {
                "scan_id": duplicate["scan_id"],
                "patient_id": duplicate["row"].get("patient_id", ""),
                "region_type": duplicate["row"].get("region_type", ""),
                "reason": "exact_duplicate_coords_and_p2p",
                "kept_scan_id": kept["scan_id"],
            }
            duplicates.append(duplicate_row)
            excluded.append(duplicate_row)

    skipped_path = input_dir / "skipped_scans.csv"
    if skipped_path.exists():
        for row in read_csv(skipped_path):
            excluded.append(
                {
                    "scan_id": row.get("scan_id", ""),
                    "patient_id": row.get("patient_id", ""),
                    "region_type": row.get("region_type", ""),
                    "reason": "point_only_missing_wfs",
                    "kept_scan_id": "",
                }
            )
    selected.sort(key=lambda item: item["scan_id"])
    return selected, duplicates, excluded


def centroid_to_grid_label(centroid, coords):
    if centroid is None:
        return "good_contact"
    minimum = np.min(coords, axis=0)
    span = np.maximum(np.ptp(coords, axis=0), 1e-9)
    normalized = np.clip((centroid - minimum) / span, 0.0, 1.0 - 1e-12)
    x_index = min(2, int(normalized[0] * 3.0))
    y_index = min(2, int(normalized[1] * 3.0))
    return f"{GRID_Y[y_index]}_{GRID_X[x_index]}_gap"


def coordinate_text(centroid):
    if centroid is None:
        return "none"
    return f"({centroid[0]:.2f}, {centroid[1]:.2f}) mm"


def plot_route_comparison(
    row,
    coords,
    air_flags,
    full_cluster,
    full_centroid,
    outer_route_points,
    selected_indices,
    outer_cluster,
    outer_centroid,
    full_label,
    outer_label,
    output_path,
    pitch_mm,
):
    bounds = (
        float(np.min(coords[:, 0])),
        float(np.max(coords[:, 0])),
        float(np.min(coords[:, 1])),
        float(np.max(coords[:, 1])),
    )
    figure, axes = plt.subplots(1, 2, figsize=(13.5, 6.2), constrained_layout=True)
    full_axis, outer_axis = axes

    full_axis.scatter(
        coords[~air_flags, 0], coords[~air_flags, 1], c="#2ca02c", s=7
    )
    full_axis.scatter(
        coords[air_flags, 0], coords[air_flags, 1], c="#d62728", s=8
    )
    if len(full_cluster):
        full_axis.scatter(
            full_cluster[:, 0],
            full_cluster[:, 1],
            facecolors="none",
            edgecolors="#ffd400",
            s=22,
            linewidths=0.6,
        )
    if full_centroid is not None:
        full_axis.scatter(
            full_centroid[0],
            full_centroid[1],
            marker="*",
            c="black",
            edgecolors="white",
            s=180,
            linewidths=0.8,
            zorder=6,
        )
    full_axis.set_title(
        f"Actual full 22-line acquisition\npredicted={full_label}, "
        f"centroid={coordinate_text(full_centroid)}"
    )

    outer_axis.scatter(coords[:, 0], coords[:, 1], c="0.86", s=5)
    outer_axis.plot(
        outer_route_points[:, 0],
        outer_route_points[:, 1],
        color="#1f77b4",
        linewidth=1.0,
        alpha=0.75,
        label="planned outer-in path",
    )
    selected_coords = coords[selected_indices]
    selected_flags = air_flags[selected_indices]
    outer_axis.scatter(
        selected_coords[~selected_flags, 0],
        selected_coords[~selected_flags, 1],
        c="#2ca02c",
        s=11,
        zorder=3,
    )
    outer_axis.scatter(
        selected_coords[selected_flags, 0],
        selected_coords[selected_flags, 1],
        c="#d62728",
        s=13,
        zorder=4,
    )
    if len(outer_cluster):
        outer_axis.scatter(
            outer_cluster[:, 0],
            outer_cluster[:, 1],
            facecolors="none",
            edgecolors="#ffd400",
            s=27,
            linewidths=0.75,
            zorder=5,
        )
    if outer_centroid is not None:
        outer_axis.scatter(
            outer_centroid[0],
            outer_centroid[1],
            marker="*",
            c="black",
            edgecolors="white",
            s=180,
            linewidths=0.8,
            zorder=6,
        )
    outer_axis.scatter(
        outer_route_points[0, 0],
        outer_route_points[0, 1],
        marker="s",
        c="#1f77b4",
        s=42,
        zorder=6,
    )
    outer_axis.set_title(
        f"No-surface outer-in replay, pitch={pitch_mm:g} mm\n"
        f"predicted={outer_label}, centroid={coordinate_text(outer_centroid)}"
    )

    legend = [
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
    full_axis.legend(handles=legend, loc="best", fontsize=8)
    outer_axis.legend(loc="best", fontsize=8)
    for axis in axes:
        draw_scan_label(axis, row, bounds)
        axis.set_xlim(bounds[0], bounds[1])
        axis.set_ylim(bounds[2], bounds[3])
        axis.set_aspect("equal", adjustable="box")
        axis.set_xlabel("Stage x (mm)")
        axis.set_ylabel("Stage y (mm)")

    label = (
        row.get("final_label_11class", "")
        if row.get("final_label_valid", "").lower() == "true"
        else "unresolved"
    )
    figure.suptitle(
        f"{row['scan_id']} | scan-level label={label} "
        f"[{row.get('final_label_source', '')}]\n"
        "Outer-in values are nearest real measured waveforms; no GP or surface",
        fontsize=13,
    )
    output_path = Path(output_path)
    output_path.parent.mkdir(parents=True, exist_ok=True)
    figure.savefig(output_path, dpi=150, bbox_inches="tight")
    plt.close(figure)


def safe_divide(numerator, denominator):
    return float(numerator / denominator) if denominator else float("nan")


def accuracy_metrics(rows, route):
    truth_gap = np.asarray(
        [row["truth_label"] != "good_contact" for row in rows], dtype=bool
    )
    predicted_gap = np.asarray(
        [row[f"{route}_predicted_label"] != "good_contact" for row in rows],
        dtype=bool,
    )
    true_positive = int(np.sum(truth_gap & predicted_gap))
    true_negative = int(np.sum(~truth_gap & ~predicted_gap))
    false_positive = int(np.sum(~truth_gap & predicted_gap))
    false_negative = int(np.sum(truth_gap & ~predicted_gap))
    gap_recall = safe_divide(true_positive, true_positive + false_negative)
    good_specificity = safe_divide(
        true_negative, true_negative + false_positive
    )
    localized = [
        row
        for row in rows
        if row["truth_label"] not in {"good_contact", "global_gap"}
    ]
    detected_localized = [
        row
        for row in localized
        if row[f"{route}_predicted_label"] != "good_contact"
    ]
    global_rows = [row for row in rows if row["truth_label"] == "global_gap"]
    return {
        "n_scans": len(rows),
        "true_gap_scans": int(np.sum(truth_gap)),
        "true_good_scans": int(np.sum(~truth_gap)),
        "true_positive": true_positive,
        "true_negative": true_negative,
        "false_positive": false_positive,
        "false_negative": false_negative,
        "binary_accuracy": safe_divide(
            true_positive + true_negative, len(rows)
        ),
        "balanced_accuracy": float(
            np.nanmean([gap_recall, good_specificity])
        ),
        "gap_recall": gap_recall,
        "good_specificity": good_specificity,
        "gap_precision": safe_divide(
            true_positive, true_positive + false_positive
        ),
        "exact_11class_accuracy": safe_divide(
            sum(
                row[f"{route}_predicted_label"] == row["truth_label"]
                for row in rows
            ),
            len(rows),
        ),
        "localized_gap_scans": len(localized),
        "localized_end_to_end_accuracy": safe_divide(
            sum(
                row[f"{route}_predicted_label"] == row["truth_label"]
                for row in localized
            ),
            len(localized),
        ),
        "localized_accuracy_when_detected": safe_divide(
            sum(
                row[f"{route}_predicted_label"] == row["truth_label"]
                for row in detected_localized
            ),
            len(detected_localized),
        ),
        "global_gap_scans": len(global_rows),
        "global_binary_detection_recall": safe_divide(
            sum(
                row[f"{route}_predicted_label"] != "good_contact"
                for row in global_rows
            ),
            len(global_rows),
        ),
    }


def bootstrap_accuracy(rows, subset_name, iterations, seed):
    patient_groups = defaultdict(list)
    for row in rows:
        patient_key = row["patient_id"] or row["scan_id"]
        patient_groups[patient_key].append(row)
    patient_keys = sorted(patient_groups)
    rng = np.random.default_rng(seed)
    distributions = {
        route: {metric: [] for metric in BOOTSTRAP_METRICS}
        for route in (ROUTE_FULL, ROUTE_OUTER)
    }
    differences = {metric: [] for metric in BOOTSTRAP_METRICS}
    for _ in range(iterations):
        sampled_keys = rng.choice(patient_keys, size=len(patient_keys), replace=True)
        sample = []
        for key in sampled_keys:
            sample.extend(patient_groups[str(key)])
        full = accuracy_metrics(sample, ROUTE_FULL)
        outer = accuracy_metrics(sample, ROUTE_OUTER)
        for metric in BOOTSTRAP_METRICS:
            distributions[ROUTE_FULL][metric].append(full[metric])
            distributions[ROUTE_OUTER][metric].append(outer[metric])
            differences[metric].append(outer[metric] - full[metric])

    summaries = []
    points = {
        ROUTE_FULL: accuracy_metrics(rows, ROUTE_FULL),
        ROUTE_OUTER: accuracy_metrics(rows, ROUTE_OUTER),
    }
    for route in (ROUTE_FULL, ROUTE_OUTER):
        output = {"subset": subset_name, "route": route, **points[route]}
        for metric in BOOTSTRAP_METRICS:
            values = np.asarray(distributions[route][metric], dtype=np.float64)
            output[f"{metric}_ci_low"] = float(np.nanpercentile(values, 2.5))
            output[f"{metric}_ci_high"] = float(np.nanpercentile(values, 97.5))
        summaries.append(output)

    paired = []
    for metric in BOOTSTRAP_METRICS:
        values = np.asarray(differences[metric], dtype=np.float64)
        paired.append(
            {
                "subset": subset_name,
                "metric": metric,
                "outer_minus_full": points[ROUTE_OUTER][metric]
                - points[ROUTE_FULL][metric],
                "ci_low": float(np.nanpercentile(values, 2.5)),
                "ci_high": float(np.nanpercentile(values, 97.5)),
            }
        )
    return summaries, paired


def mean(rows, field):
    return float(np.mean([float(row[field]) for row in rows]))


def summarize_geometry(rows, pitch_mm, spot_size_mm):
    both_centroids = [
        row for row in rows if row["centroid_distance_mm"] not in {"", None}
    ]
    distances = np.asarray(
        [float(row["centroid_distance_mm"]) for row in both_centroids]
    )
    return {
        "unique_22_line_scans": len(rows),
        "outer_pitch_mm": float(pitch_mm),
        "spot_diameter_mm": float(spot_size_mm),
        "mean_full_path_length_mm": mean(rows, "full_path_length_mm"),
        "mean_outer_path_length_mm": mean(rows, "outer_path_length_mm"),
        "mean_outer_distance_fraction": mean(
            rows, "outer_distance_fraction_of_full"
        ),
        "mean_distance_reduction_fraction": 1.0
        - mean(rows, "outer_distance_fraction_of_full"),
        "mean_outer_spot_coverage_fraction": mean(
            rows, "outer_spot_coverage_fraction"
        ),
        "worst_outer_max_distance_to_path_mm": max(
            float(row["outer_max_distance_to_path_mm"]) for row in rows
        ),
        "mean_selected_waveform_fraction": mean(
            rows, "outer_selected_waveform_fraction"
        ),
        "total_outer_route_samples": sum(
            int(row["outer_route_samples"]) for row in rows
        ),
        "total_unmatched_route_samples": sum(
            int(row["outer_unmatched_route_samples"]) for row in rows
        ),
        "scans_with_unmatched_route_samples": sum(
            int(row["outer_unmatched_route_samples"]) > 0 for row in rows
        ),
        "unmatched_route_sample_fraction": safe_divide(
            sum(int(row["outer_unmatched_route_samples"]) for row in rows),
            sum(int(row["outer_route_samples"]) for row in rows),
        ),
        "mean_snap_distance_mm": mean(rows, "outer_mean_snap_distance_mm"),
        "worst_snap_distance_mm": max(
            float(row["outer_max_snap_distance_mm"]) for row in rows
        ),
        "binary_output_agreement": safe_divide(
            sum(int(row["binary_output_agreement"]) for row in rows), len(rows)
        ),
        "grid_output_agreement": safe_divide(
            sum(int(row["grid_output_agreement"]) for row in rows), len(rows)
        ),
        "both_centroids_present": len(both_centroids),
        "mean_centroid_distance_mm": float(np.mean(distances)),
        "median_centroid_distance_mm": float(np.median(distances)),
        "p95_centroid_distance_mm": float(np.percentile(distances, 95.0)),
    }


def plot_overview(accuracy_rows, geometry, per_scan_rows, output_path):
    lookup = {(row["subset"], row["route"]): row for row in accuracy_rows}
    manual_full = lookup[("manual_only", ROUTE_FULL)]
    manual_outer = lookup[("manual_only", ROUTE_OUTER)]
    figure, axes = plt.subplots(2, 2, figsize=(13, 10), constrained_layout=True)
    distance_axis, binary_axis, location_axis, centroid_axis = axes.ravel()

    route_labels = ["Full 22-line", "Outer-in 4 mm"]
    distances = [
        geometry["mean_full_path_length_mm"],
        geometry["mean_outer_path_length_mm"],
    ]
    bars = distance_axis.bar(route_labels, distances, color=["#4c78a8", "#f58518"])
    for bar, value in zip(bars, distances):
        distance_axis.text(
            bar.get_x() + bar.get_width() / 2,
            value,
            f"{value:.1f} mm",
            ha="center",
            va="bottom",
        )
    distance_axis.set_ylabel("Mean stage path length (mm)")
    distance_axis.set_title(
        f"Distance reduction {geometry['mean_distance_reduction_fraction']:.1%}; "
        f"outer coverage {geometry['mean_outer_spot_coverage_fraction']:.1%}"
    )

    binary_metrics = [
        ("binary_accuracy", "Accuracy"),
        ("balanced_accuracy", "Balanced"),
        ("gap_recall", "Gap recall"),
        ("good_specificity", "Good specificity"),
    ]
    positions = np.arange(len(binary_metrics))
    width = 0.36
    binary_axis.bar(
        positions - width / 2,
        [manual_full[key] for key, _ in binary_metrics],
        width,
        label="Full 22-line",
    )
    binary_axis.bar(
        positions + width / 2,
        [manual_outer[key] for key, _ in binary_metrics],
        width,
        label="Outer-in 4 mm",
    )
    binary_axis.set_xticks(positions, [label for _, label in binary_metrics])
    binary_axis.set_ylim(0.0, 1.05)
    binary_axis.set_ylabel("Manual-only score")
    binary_axis.set_title("Binary gap versus good contact")
    binary_axis.legend()

    location_metrics = [
        ("exact_11class_accuracy", "Exact 11-class"),
        ("localized_end_to_end_accuracy", "Localized gap cell"),
    ]
    positions = np.arange(len(location_metrics))
    location_axis.bar(
        positions - width / 2,
        [manual_full[key] for key, _ in location_metrics],
        width,
        label="Full 22-line",
    )
    location_axis.bar(
        positions + width / 2,
        [manual_outer[key] for key, _ in location_metrics],
        width,
        label="Outer-in 4 mm",
    )
    location_axis.set_xticks(positions, [label for _, label in location_metrics])
    location_axis.set_ylim(0.0, 0.65)
    location_axis.set_ylabel("Manual-only score")
    location_axis.set_title("Centroid-derived location accuracy")
    location_axis.legend()

    centroid_distances = [
        float(row["centroid_distance_mm"])
        for row in per_scan_rows
        if row["centroid_distance_mm"] not in {"", None}
    ]
    centroid_axis.hist(centroid_distances, bins=18, color="#72b7b2", edgecolor="white")
    centroid_axis.axvline(
        geometry["median_centroid_distance_mm"],
        color="black",
        linestyle="--",
        label=f"median={geometry['median_centroid_distance_mm']:.2f} mm",
    )
    centroid_axis.set_xlabel("Outer-in versus full centroid distance (mm)")
    centroid_axis.set_ylabel("Scans")
    centroid_axis.set_title(
        f"Grid output agreement {geometry['grid_output_agreement']:.1%}"
    )
    centroid_axis.legend()

    figure.suptitle(
        "Original client: full 22-line versus no-surface outer-in 4 mm\n"
        f"Manual-only n={manual_full['n_scans']}; no GP or reconstructed surface",
        fontsize=15,
    )
    output_path = Path(output_path)
    output_path.parent.mkdir(parents=True, exist_ok=True)
    figure.savefig(output_path, dpi=160, bbox_inches="tight")
    plt.close(figure)


def percent(value):
    return f"{float(value):.1%}"


def report_table_row(summary):
    return (
        f"| `{summary['route']}` | {summary['n_scans']} | "
        f"{percent(summary['binary_accuracy'])} | "
        f"{percent(summary['balanced_accuracy'])} | "
        f"{percent(summary['gap_recall'])} | "
        f"{percent(summary['good_specificity'])} | "
        f"{percent(summary['exact_11class_accuracy'])} | "
        f"{percent(summary['localized_end_to_end_accuracy'])} |"
    )


def write_reports(output_dir, accuracy_rows, paired_rows, geometry, counts):
    lookup = {(row["subset"], row["route"]): row for row in accuracy_rows}
    manual_full = lookup[("manual_only", ROUTE_FULL)]
    manual_outer = lookup[("manual_only", ROUTE_OUTER)]
    valid_full = lookup[("all_valid", ROUTE_FULL)]
    valid_outer = lookup[("all_valid", ROUTE_OUTER)]
    distance_reduction = geometry["mean_distance_reduction_fraction"]
    coverage = geometry["mean_outer_spot_coverage_fraction"]
    location_drop = (
        manual_outer["localized_end_to_end_accuracy"]
        - manual_full["localized_end_to_end_accuracy"]
    )
    binary_change = (
        manual_outer["binary_accuracy"] - manual_full["binary_accuracy"]
    )
    paired_lookup = {
        (row["subset"], row["metric"]): row for row in paired_rows
    }
    binary_pair = paired_lookup[("manual_only", "binary_accuracy")]
    location_pair = paired_lookup[
        ("manual_only", "localized_end_to_end_accuracy")
    ]

    english = f"""# Original Client: Full 22-Line vs Outer-In 4 mm

## One-Minute Conclusion

The no-surface 4 mm outer-in replay reduces mean geometric stage travel from
`{geometry['mean_full_path_length_mm']:.1f} mm` to
`{geometry['mean_outer_path_length_mm']:.1f} mm` (`{distance_reduction:.1%}`),
but its mean 3 mm-spot coverage is only `{coverage:.1%}`. On the primary
manual-only subset, binary accuracy changes by only `{binary_change:+.1%}`
while localized 3x3 position accuracy changes by `{location_drop:+.1%}`
(`{manual_full['localized_end_to_end_accuracy']:.1%}` to
`{manual_outer['localized_end_to_end_accuracy']:.1%}`). It is therefore not a
validated replacement for the full 22-line route when an accurate correction
point is required.

The patient-level paired bootstrap interval is
`[{float(binary_pair['ci_low']):+.1%}, {float(binary_pair['ci_high']):+.1%}]`
for the binary-accuracy change and
`[{float(location_pair['ci_low']):+.1%}, {float(location_pair['ci_high']):+.1%}]`
for the localized-position change. The binary improvement is not robust,
whereas the position loss remains below zero across the interval.

The original rule itself is the main limitation: both routes achieve
`100%` manual gap recall, but good-contact specificity is only
`{manual_full['good_specificity']:.1%}` for full 22-line and
`{manual_outer['good_specificity']:.1%}` for outer-in. In this rule, even one
air-like point can produce a centroid, causing many false robot triggers.

## Does Outer-In Need a 2D Surface?

No, not during real acquisition. The original client classifies each waveform
independently, then clusters only the measured air-like points. A physically
acquired outer-in scan can therefore operate directly on its waveform stream.

For this retrospective hospital test, outer-in waveforms do not exist. This
experiment avoids a reconstructed surface by snapping each planned route
sample to the nearest real point from the dense 22-line raster, accepting only
matches within the `1.5 mm` spot radius. Mean snap distance is
`{geometry['mean_snap_distance_mm']:.3f} mm`; the worst is
`{geometry['worst_snap_distance_mm']:.3f} mm`. This is less assumption-heavy
than interpolation, but it remains a route replay and must not be presented as
a physically acquired outer-in validation. Only
`{geometry['total_unmatched_route_samples']}` of
`{geometry['total_outer_route_samples']}` planned route samples
(`{geometry['unmatched_route_sample_fraction']:.3%}`) were outside the matching
radius, across `{geometry['scans_with_unmatched_route_samples']}` scans.

## Dataset

- Full control/ROI maps available: `{counts['input_maps']}`
- Unique 22-line acquisitions analysed: `{counts['unique_22_line']}`
- Exact duplicate acquisitions removed: `{counts['duplicates']}`
- Non-22-line scans excluded: `{counts['non_22']}`
- Point-only records without scan waveforms excluded: `{counts['point_only']}`
- Manual-only primary subset: `{counts['manual']}`
- All valid-label secondary subset: `{counts['valid']}`
- Excised ROI scans: `0`

All point decisions use the original client threshold `-1.5` and the shared
T076 calibration reference used in the preceding hospital comparison.

## Manual-Only Accuracy

| Route | n | Binary accuracy | Balanced accuracy | Gap recall | Good specificity | Exact 11-class | Localized gap cell |
|---|---:|---:|---:|---:|---:|---:|---:|
{report_table_row(manual_full)}
{report_table_row(manual_outer)}

Confusion counts for full 22-line are TP/TN/FP/FN =
`{manual_full['true_positive']}/{manual_full['true_negative']}/`
`{manual_full['false_positive']}/{manual_full['false_negative']}`. For outer-in
they are `{manual_outer['true_positive']}/{manual_outer['true_negative']}/`
`{manual_outer['false_positive']}/{manual_outer['false_negative']}`.

## All Valid Labels (Secondary)

This subset includes accepted pseudo labels and is not independent manual
ground truth.

| Route | n | Binary accuracy | Balanced accuracy | Gap recall | Good specificity | Exact 11-class | Localized gap cell |
|---|---:|---:|---:|---:|---:|---:|---:|
{report_table_row(valid_full)}
{report_table_row(valid_outer)}

## Route Fidelity

- Outer-in mean distance fraction of full 22-line: `{geometry['mean_outer_distance_fraction']:.1%}`
- Outer-in mean 3 mm-spot coverage: `{coverage:.1%}`
- Mean selected real-waveform fraction: `{geometry['mean_selected_waveform_fraction']:.1%}`
- Planned samples outside the 1.5 mm matching radius: `{geometry['total_unmatched_route_samples']}/{geometry['total_outer_route_samples']}`
- Worst full-raster distance to the outer route: `{geometry['worst_outer_max_distance_to_path_mm']:.2f} mm`
- Binary output agreement with full 22-line: `{geometry['binary_output_agreement']:.1%}`
- Exact centroid-derived grid agreement: `{geometry['grid_output_agreement']:.1%}`
- Median centroid displacement: `{geometry['median_centroid_distance_mm']:.2f} mm`
- 95th-percentile centroid displacement: `{geometry['p95_centroid_distance_mm']:.2f} mm`

The outer route usually preserves the overly sensitive gap/no-gap trigger, but
does not preserve the correction location reliably.

## Accuracy Definitions

- Binary truth: accepted label is `good_contact` versus any gap label.
- Predicted gap: the unmodified original client returns any centroid.
- Exact 11-class: `good_contact`, `global_gap`, or one of nine 3x3 cells.
- Localized gap cell: exact 3x3 match among non-global manually labelled gaps.
- The original client cannot output `global_gap`; global labels contribute only
  to binary detection and count as incorrect for exact 11-class accuracy.
- Confidence intervals in `accuracy_summary.csv` use patient-level bootstrap.

The manual label is scan-level, not a registered pixel mask or exact centroid.
Distance reduction is geometric and is not measured stage wall-clock time.

## Outputs

- `route_accuracy_overview.png`: aggregate comparison
- `figures/<date>/<patient>/`: per-scan full versus outer-in plots
- `route_replays/`: route points, selected measured indices, and centroids
- `per_scan_results.csv`: all route, prediction, and label results
- `accuracy_summary.csv`: point estimates and patient-bootstrap intervals
- `paired_accuracy_difference.csv`: outer-minus-full paired differences
- `route_geometry_summary.csv`: distance, coverage, and replay fidelity
- `excluded_records.csv`: point-only, non-22-line, and duplicate exclusions
"""

    chinese = f"""# Original Client：完整 22 线与 4 mm Outer-In 对比

## 一眼结论

无 surface 的 4 mm outer-in 回放把平均几何移动距离从
`{geometry['mean_full_path_length_mm']:.1f} mm` 降到
`{geometry['mean_outer_path_length_mm']:.1f} mm`，理论减少
`{distance_reduction:.1%}`；但在 3 mm spot 下平均只覆盖 `{coverage:.1%}`。
在主要的 manual-only 数据上，binary accuracy 只变化
`{binary_change:+.1%}`，而局部 air-gap 的 3x3 位置准确率从
`{manual_full['localized_end_to_end_accuracy']:.1%}` 降到
`{manual_outer['localized_end_to_end_accuracy']:.1%}`。因此，如果机器人需要
可靠的修正点，目前结果不支持用 4 mm outer-in 直接替代完整 22 条线。

Patient-level 配对 bootstrap 中，binary accuracy 变化的 95% 区间为
`[{float(binary_pair['ci_low']):+.1%}, {float(binary_pair['ci_high']):+.1%}]`，
局部位置准确率变化区间为
`[{float(location_pair['ci_low']):+.1%}, {float(location_pair['ci_high']):+.1%}]`。
前者不能证明稳定改善，后者在整个区间内都低于零。

更主要的问题其实是 original rule 本身：两条路线对人工 gap 的 recall 都是
`100%`，但 good-contact specificity 只有
`{manual_full['good_specificity']:.1%}`（22 线）和
`{manual_outer['good_specificity']:.1%}`（outer-in）。因为原算法只要存在一个
air-like 点就可能输出 centroid，所以会产生大量错误触发。

## Outer-In 是否需要先重建 2D Surface？

真实采集时**不需要**。Original client 对每个实际测得的 waveform 独立分类，
然后只对测得的 air-like 点聚类；因此 stage 真正按 outer-in 行走时，可以边扫
边处理原始波形，不需要 GP 或完整 surface。

但医院历史数据并没有实际采集 outer-in 波形。这里没有插值 surface，而是把
4 mm 规划路线按真实采样间距离散化，再匹配到 22-line raster 中最近的真实
测量点，并且只接受距离小于 1.5 mm spot 半径的匹配。平均匹配距离为
`{geometry['mean_snap_distance_mm']:.3f} mm`，最差为
`{geometry['worst_snap_distance_mm']:.3f} mm`。这比先插值更少引入模型假设，
但仍然只是 retrospective route replay，不能当作真实 outer-in 临床验证。
全部 `{geometry['total_outer_route_samples']}` 个规划采样中，只有
`{geometry['total_unmatched_route_samples']}` 个
（`{geometry['unmatched_route_sample_fraction']:.3%}`）超出匹配半径，分布在
`{geometry['scans_with_unmatched_route_samples']}` 个扫描里。

## 数据筛选

- 输入 full control/ROI maps：`{counts['input_maps']}`
- 去重后的独立 22-line acquisition：`{counts['unique_22_line']}`
- 删除完全重复 acquisition：`{counts['duplicates']}`
- 排除非 22-line scan：`{counts['non_22']}`
- 排除没有扫描 waveform 的 point-only 文件：`{counts['point_only']}`
- 主要 manual-only 子集：`{counts['manual']}`
- 次要 all-valid-label 子集：`{counts['valid']}`
- Excised ROI：`0`

所有点都沿用 original client 的 `-1.5` 阈值和上一项实验中的 T076 calibration
公共 reference。

## Manual-Only 准确度

| 路线 | n | Binary accuracy | Balanced accuracy | Gap recall | Good specificity | Exact 11-class | 局部 gap 位置 |
|---|---:|---:|---:|---:|---:|---:|---:|
{report_table_row(manual_full)}
{report_table_row(manual_outer)}

完整 22-line 的 TP/TN/FP/FN 为
`{manual_full['true_positive']}/{manual_full['true_negative']}/`
`{manual_full['false_positive']}/{manual_full['false_negative']}`；outer-in 为
`{manual_outer['true_positive']}/{manual_outer['true_negative']}/`
`{manual_outer['false_positive']}/{manual_outer['false_negative']}`。

## All Valid Labels（次要结果）

这里包含 accepted pseudo label，并不是独立人工 ground truth。

| 路线 | n | Binary accuracy | Balanced accuracy | Gap recall | Good specificity | Exact 11-class | 局部 gap 位置 |
|---|---:|---:|---:|---:|---:|---:|---:|
{report_table_row(valid_full)}
{report_table_row(valid_outer)}

## 路线保真度

- Outer-in 平均距离是完整 22-line 的 `{geometry['mean_outer_distance_fraction']:.1%}`
- 3 mm spot 平均覆盖率：`{coverage:.1%}`
- 实际选中的 waveform 比例：`{geometry['mean_selected_waveform_fraction']:.1%}`
- 超出 1.5 mm 匹配半径的规划采样：`{geometry['total_unmatched_route_samples']}/{geometry['total_outer_route_samples']}`
- 完整 raster 中距离 outer 路线最远的点：`{geometry['worst_outer_max_distance_to_path_mm']:.2f} mm`
- 与完整 22-line 的 binary 输出一致率：`{geometry['binary_output_agreement']:.1%}`
- centroid 所在 3x3 格完全一致率：`{geometry['grid_output_agreement']:.1%}`
- centroid 位移中位数：`{geometry['median_centroid_distance_mm']:.2f} mm`
- centroid 位移第 95 百分位：`{geometry['p95_centroid_distance_mm']:.2f} mm`

也就是说，outer-in 往往保留了 original client 过于敏感的“有 gap”触发，
但没有可靠保留机器人需要的位置。

## Accuracy 的定义

- Binary truth：人工/accepted label 是 `good_contact` 还是任意 gap。
- Predicted gap：保持 original client 不变，只要返回 centroid 就算 gap。
- Exact 11-class：good、global 或九宫格位置必须完全一致。
- 局部 gap 位置：在非 global 人工 gap 中，预测 centroid 必须落入正确九宫格。
- Original client 本身不能输出 `global_gap`，所以 global 只参与 binary recall，
  在 exact 11-class 中算错误。
- `accuracy_summary.csv` 中的区间是 patient-level bootstrap 95% CI。

人工标签只是 scan-level label，不是配准后的逐像素 mask 或精确 centroid。
距离减少是几何估算，不是实际 stage wall-clock time。

## 输出

- `route_accuracy_overview.png`：汇总图
- `figures/<date>/<patient>/`：每个扫描的 full 与 outer-in 对照
- `route_replays/`：规划路线、真实点索引和两个 centroid
- `per_scan_results.csv`：逐扫描结果
- `accuracy_summary.csv`：准确率和 bootstrap 区间
- `paired_accuracy_difference.csv`：outer 减 full 的配对差值
- `route_geometry_summary.csv`：距离、覆盖率和路线保真度
- `excluded_records.csv`：point-only、非 22-line 和重复文件
"""
    output_dir = Path(output_dir)
    (output_dir / "README.md").write_text(english)
    (output_dir / "README_ZH.md").write_text(chinese)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--input-dir", default=str(DEFAULT_INPUT_DIR))
    parser.add_argument("--output-dir", default=str(DEFAULT_OUTPUT_DIR))
    parser.add_argument("--pitch-mm", type=float, default=4.0)
    parser.add_argument("--spot-size-mm", type=float, default=3.0)
    parser.add_argument("--bootstrap-iterations", type=int, default=2000)
    parser.add_argument("--bootstrap-seed", type=int, default=20260804)
    parser.add_argument("--max-scans", type=int)
    parser.add_argument("--no-scan-figures", action="store_true")
    args = parser.parse_args()

    input_dir = Path(args.input_dir).resolve()
    output_dir = Path(args.output_dir).resolve()
    replay_dir = output_dir / "route_replays"
    figure_dir = output_dir / "figures"
    replay_dir.mkdir(parents=True, exist_ok=True)
    figure_dir.mkdir(parents=True, exist_ok=True)

    selected, duplicates, excluded = select_unique_22_line_scans(input_dir)
    if args.max_scans is not None:
        selected = selected[: max(0, args.max_scans)]
    per_scan_rows = []
    for index, item in enumerate(selected, start=1):
        row = item["row"]
        with np.load(item["map_path"]) as data:
            coords = np.asarray(data["coords"], dtype=np.float64)
            air_flags = np.asarray(data["original_air_flags"], dtype=bool)

        full_centroid, full_cluster, full_eps = original_largest_cluster(
            coords, air_flags
        )
        bounds = (
            float(np.min(coords[:, 0])),
            float(np.max(coords[:, 0])),
            float(np.min(coords[:, 1])),
            float(np.max(coords[:, 1])),
        )
        spacing = median_sampling_spacing(coords)
        vertices = rectangular_spiral_vertices(bounds, args.pitch_mm)
        route_points, cumulative = sample_polyline(vertices, spacing)
        selected_indices, snap_distances, unmatched_count, route_sample_count = (
            snap_route_to_measured_points(
                coords, route_points, args.spot_size_mm / 2.0
            )
        )
        if not len(selected_indices):
            raise RuntimeError(f"No route points matched for {row['scan_id']}")
        outer_coords = coords[selected_indices]
        outer_flags = air_flags[selected_indices]
        outer_centroid, outer_cluster, outer_eps = original_largest_cluster(
            outer_coords, outer_flags
        )
        coverage, maximum_uncovered = spot_coverage_fraction(
            coords, route_points, args.spot_size_mm
        )
        full_label = centroid_to_grid_label(full_centroid, coords)
        outer_label = centroid_to_grid_label(outer_centroid, coords)
        full_path_length = float(
            np.sum(np.linalg.norm(np.diff(coords, axis=0), axis=1))
        )
        outer_path_length = float(cumulative[-1])
        centroid_distance = (
            ""
            if full_centroid is None or outer_centroid is None
            else float(np.linalg.norm(full_centroid - outer_centroid))
        )
        replay_path = replay_dir / f"{row['scan_id']}_outer_in_4mm.npz"
        np.savez_compressed(
            replay_path,
            planned_vertices=vertices.astype(np.float32),
            planned_route_points=route_points.astype(np.float32),
            planned_cumulative_distance_mm=cumulative.astype(np.float32),
            selected_measured_indices=selected_indices,
            selected_measured_coords=outer_coords.astype(np.float32),
            selected_original_air_flags=outer_flags,
            snap_distances_mm=snap_distances.astype(np.float32),
            full_centroid=np.asarray(
                [np.nan, np.nan] if full_centroid is None else full_centroid,
                dtype=np.float32,
            ),
            outer_centroid=np.asarray(
                [np.nan, np.nan] if outer_centroid is None else outer_centroid,
                dtype=np.float32,
            ),
            pitch_mm=np.float32(args.pitch_mm),
            spot_size_mm=np.float32(args.spot_size_mm),
            source_map=np.asarray(str(item["map_path"])),
        )

        figure_path = (
            figure_dir
            / row["date_folder"]
            / row["patient_id"]
            / f"{row['scan_id']}__full22_vs_outer4.png"
        )
        if not args.no_scan_figures:
            plot_route_comparison(
                row,
                coords,
                air_flags,
                full_cluster,
                full_centroid,
                route_points,
                selected_indices,
                outer_cluster,
                outer_centroid,
                full_label,
                outer_label,
                figure_path,
                args.pitch_mm,
            )

        label_valid = row.get("final_label_valid", "").lower() == "true"
        truth_label = row.get("final_label_11class", "") if label_valid else ""
        per_scan_rows.append(
            {
                "scan_id": row["scan_id"],
                "date_folder": row["date_folder"],
                "patient_id": row["patient_id"],
                "region_type": row["region_type"],
                "label_source": row.get("final_label_source", ""),
                "label_valid": str(int(label_valid)),
                "truth_label": truth_label,
                "line_count": "22",
                "total_measured_waveforms": str(len(coords)),
                "full_path_length_mm": full_path_length,
                "full_air_points": str(int(np.sum(air_flags))),
                "full_air_fraction": float(np.mean(air_flags)),
                "full_cluster_points": str(len(full_cluster)),
                "full_centroid_x_mm": ""
                if full_centroid is None
                else float(full_centroid[0]),
                "full_centroid_y_mm": ""
                if full_centroid is None
                else float(full_centroid[1]),
                "full_original_dbscan_eps_mm": full_eps,
                f"{ROUTE_FULL}_predicted_label": full_label,
                "outer_path_length_mm": outer_path_length,
                "outer_distance_fraction_of_full": outer_path_length
                / full_path_length,
                "outer_route_samples": str(route_sample_count),
                "outer_unmatched_route_samples": str(unmatched_count),
                "outer_selected_waveforms": str(len(selected_indices)),
                "outer_selected_waveform_fraction": len(selected_indices)
                / len(coords),
                "outer_mean_snap_distance_mm": float(np.mean(snap_distances)),
                "outer_max_snap_distance_mm": float(np.max(snap_distances)),
                "outer_spot_coverage_fraction": coverage,
                "outer_max_distance_to_path_mm": maximum_uncovered,
                "outer_air_points": str(int(np.sum(outer_flags))),
                "outer_air_fraction": float(np.mean(outer_flags)),
                "outer_cluster_points": str(len(outer_cluster)),
                "outer_centroid_x_mm": ""
                if outer_centroid is None
                else float(outer_centroid[0]),
                "outer_centroid_y_mm": ""
                if outer_centroid is None
                else float(outer_centroid[1]),
                "outer_original_dbscan_eps_mm": outer_eps,
                f"{ROUTE_OUTER}_predicted_label": outer_label,
                "binary_output_agreement": str(
                    int(
                        (full_label == "good_contact")
                        == (outer_label == "good_contact")
                    )
                ),
                "grid_output_agreement": str(int(full_label == outer_label)),
                "centroid_distance_mm": centroid_distance,
                "content_hash": item["content_hash"],
                "source_map": str(item["map_path"]),
                "replay_path": str(replay_path),
                "figure_path": "" if args.no_scan_figures else str(figure_path),
            }
        )
        if index % 10 == 0 or index == len(selected):
            print(f"[{index}/{len(selected)}] route comparisons processed")

    manual_rows = [
        row for row in per_scan_rows if row["label_source"] == "manual"
    ]
    valid_rows = [row for row in per_scan_rows if row["label_valid"] == "1"]
    accuracy_rows = []
    paired_rows = []
    for offset, (name, rows) in enumerate(
        (("manual_only", manual_rows), ("all_valid", valid_rows))
    ):
        summaries, paired = bootstrap_accuracy(
            rows,
            name,
            args.bootstrap_iterations,
            args.bootstrap_seed + offset,
        )
        accuracy_rows.extend(summaries)
        paired_rows.extend(paired)

    geometry = summarize_geometry(
        per_scan_rows, args.pitch_mm, args.spot_size_mm
    )
    non_22_count = sum(row["reason"].startswith("not_22_lines") for row in excluded)
    point_only_count = sum(row["reason"] == "point_only_missing_wfs" for row in excluded)
    counts = {
        "input_maps": len(list((input_dir / "maps").glob("*_comparison.npz"))),
        "unique_22_line": len(per_scan_rows),
        "duplicates": len(duplicates),
        "non_22": non_22_count,
        "point_only": point_only_count,
        "manual": len(manual_rows),
        "valid": len(valid_rows),
    }

    write_csv(output_dir / "per_scan_results.csv", per_scan_rows)
    write_csv(output_dir / "accuracy_summary.csv", accuracy_rows)
    write_csv(output_dir / "paired_accuracy_difference.csv", paired_rows)
    write_csv(output_dir / "duplicate_records.csv", duplicates)
    write_csv(output_dir / "excluded_records.csv", excluded)
    write_csv(output_dir / "route_geometry_summary.csv", [geometry])
    plot_overview(
        accuracy_rows,
        geometry,
        per_scan_rows,
        output_dir / "route_accuracy_overview.png",
    )
    write_reports(output_dir, accuracy_rows, paired_rows, geometry, counts)
    metadata = {
        "input_dir": str(input_dir),
        "output_dir": str(output_dir),
        "pitch_mm": args.pitch_mm,
        "spot_size_mm": args.spot_size_mm,
        "original_base_threshold": -1.5,
        "shared_reference": "T076 calibration ref (in source comparison maps)",
        "surface_reconstruction": False,
        "gp_used": False,
        "interpolation_used": False,
        "route_value_source": "nearest real measured waveform within spot radius",
        "bootstrap_iterations": args.bootstrap_iterations,
        "bootstrap_seed": args.bootstrap_seed,
        "counts": counts,
        "geometry": geometry,
    }
    (output_dir / "run_metadata.json").write_text(
        json.dumps(metadata, indent=2) + "\n"
    )
    print(f"Results written to {output_dir}")
    print(
        f"Unique 22-line scans={len(per_scan_rows)}, manual={len(manual_rows)}, "
        f"valid={len(valid_rows)}, excised=0"
    )


if __name__ == "__main__":
    main()
