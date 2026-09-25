#!/usr/bin/env python3
from pathlib import Path

import matplotlib

matplotlib.use("Agg")
import matplotlib.pyplot as plt
from matplotlib.collections import LineCollection
import numpy as np


ROUTE_LABELS = {
    "zigzag_12": "Zig-zag 12 (full coverage)",
    "zigzag_8": "Zig-zag 8 (aggressive)",
    "spiral_overlap": "Outer-in spiral (overlap)",
    "spiral_3mm": "Outer-in spiral (3 mm)",
    "hybrid_perimeter_zigzag": "Perimeter + interior zig-zag",
}


def plot_route_geometry(dataset, routes, output_path):
    column_count = 3
    row_count = int(np.ceil(len(routes) / column_count))
    figure, axes = plt.subplots(
        row_count,
        column_count,
        figsize=(5.5 * column_count, 5.2 * row_count),
        constrained_layout=True,
        squeeze=False,
    )
    coords = dataset["coords"]
    severity = dataset["severity"]
    low, high = np.quantile(severity, [0.01, 0.99])
    for axis, route_name in zip(axes.ravel(), routes):
        route = routes[route_name]
        background = axis.scatter(
            coords[:, 0],
            coords[:, 1],
            c=severity,
            cmap="magma",
            vmin=low,
            vmax=high,
            s=6,
            alpha=0.45,
            linewidths=0,
        )
        segments = np.stack(
            [route.points[:-1], route.points[1:]], axis=1
        )
        collection = LineCollection(
            segments,
            cmap="viridis",
            linewidths=2.0,
        )
        collection.set_array(route.cumulative_distance[:-1])
        axis.add_collection(collection)
        axis.scatter(
            route.points[0, 0],
            route.points[0, 1],
            marker="o",
            color="lime",
            edgecolor="black",
            s=80,
            label="start",
            zorder=5,
        )
        axis.scatter(
            route.points[-1, 0],
            route.points[-1, 1],
            marker="X",
            color="cyan",
            edgecolor="black",
            s=90,
            label="end",
            zorder=5,
        )
        figure.colorbar(
            collection,
            ax=axis,
            fraction=0.046,
            pad=0.04,
            label="Cumulative stage distance (mm)",
        )
        axis.set(
            title=(
                f"{ROUTE_LABELS[route_name]}\n"
                f"length={route.length_mm:.1f} mm, "
                f"pitch={route.nominal_pitch_mm:.2f} mm"
            ),
            xlabel="x (mm)",
            ylabel="y (mm)",
            aspect="equal",
        )
        axis.legend(loc="best", fontsize=8)
    for axis in axes.ravel()[len(routes):]:
        axis.set_visible(False)
    figure.suptitle(
        f"{dataset['scan_id']}: simulated continuous route replay",
        fontsize=13,
    )
    output_path = Path(output_path)
    output_path.parent.mkdir(parents=True, exist_ok=True)
    figure.savefig(output_path, dpi=170)
    plt.close(figure)
    return output_path


def _group_gp_summary(summary_rows):
    grouped = {}
    for row in summary_rows:
        if row["method"] != "gp":
            continue
        grouped.setdefault(row["route"], []).append(row)
    for route_name, rows in list(grouped.items()):
        maximum_n = max(int(row["n_scans"]) for row in rows)
        grouped[route_name] = [
            row
            for row in rows
            if int(row["n_scans"]) >= 0.95 * maximum_n
        ]
        grouped[route_name].sort(
            key=lambda row: float(row["mean_actual_distance_mm"])
        )
    return grouped


def plot_route_progress_summary(summary_rows, output_path):
    grouped = _group_gp_summary(summary_rows)
    figure, axes = plt.subplots(
        2, 2, figsize=(13, 10), constrained_layout=True
    )
    panels = [
        (
            "mean_spot_coverage_fraction",
            "Physical spot coverage",
            "Coverage fraction",
        ),
        (
            "mean_full_field_rmse",
            "GP full-field reconstruction",
            "RMSE",
        ),
        (
            "mean_centroid_error_mm",
            "Gap centroid",
            "Mean error (mm)",
        ),
        (
            "direction_agreement",
            "Full-reference direction",
            "Exact agreement",
        ),
    ]
    for axis, (field, title, ylabel) in zip(axes.ravel(), panels):
        for route_name, rows in grouped.items():
            x_values = []
            y_values = []
            for row in rows:
                value = row.get(field, "")
                if value in {"", None}:
                    continue
                x_values.append(float(row["mean_actual_distance_mm"]))
                y_values.append(float(value))
            axis.plot(
                x_values,
                y_values,
                marker="o",
                linewidth=1.8,
                label=ROUTE_LABELS.get(route_name, route_name),
            )
        axis.set(
            title=title,
            xlabel="Cumulative stage distance (mm)",
            ylabel=ylabel,
        )
        axis.grid(alpha=0.25)
    axes[0, 0].legend(loc="best", fontsize=8)
    output_path = Path(output_path)
    output_path.parent.mkdir(parents=True, exist_ok=True)
    figure.savefig(output_path, dpi=170)
    plt.close(figure)
    return output_path


def plot_positive_stop_summary(policy_summary, output_path):
    rows = sorted(
        policy_summary, key=lambda row: (row["route"], row["method"])
    )
    def numeric(row, field):
        value = row.get(field, "")
        return np.nan if value in {"", None} else float(value)

    labels = [
        f"{ROUTE_LABELS.get(row['route'], row['route'])}\n{row['method']}"
        for row in rows
    ]
    distances = [float(row["mean_selected_distance_mm"]) for row in rows]
    early_rates = [float(row["early_positive_stop_rate"]) for row in rows]
    correct_rates = [
        numeric(row, "correct_early_action_rate_among_actions")
        for row in rows
    ]
    wrong_rates = [
        numeric(row, "wrong_early_action_rate_among_actions")
        for row in rows
    ]

    figure, axes = plt.subplots(
        1, 2, figsize=(14, 5.5), constrained_layout=True
    )
    positions = np.arange(len(rows))
    axes[0].bar(positions, distances, color="steelblue")
    axes[0].set(
        title="Conservative positive-stop policy",
        ylabel="Mean selected path distance (mm)",
        xticks=positions,
        xticklabels=labels,
    )
    axes[0].tick_params(axis="x", rotation=20)

    width = 0.25
    axes[1].bar(
        positions - width,
        early_rates,
        width,
        label="Any early positive stop",
    )
    axes[1].bar(
        positions,
        correct_rates,
        width,
        label="Correct early action / action scans",
    )
    axes[1].bar(
        positions + width,
        wrong_rates,
        width,
        label="Wrong early action / action scans",
    )
    axes[1].set(
        title="Early-stop outcomes",
        ylabel="Rate",
        ylim=(0.0, 1.0),
        xticks=positions,
        xticklabels=labels,
    )
    axes[1].tick_params(axis="x", rotation=20)
    axes[1].legend(loc="best", fontsize=8)
    output_path = Path(output_path)
    output_path.parent.mkdir(parents=True, exist_ok=True)
    figure.savefig(output_path, dpi=170)
    plt.close(figure)
    return output_path
