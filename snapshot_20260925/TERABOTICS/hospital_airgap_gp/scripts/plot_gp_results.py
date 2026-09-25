#!/usr/bin/env python3
import argparse
from pathlib import Path

import matplotlib

matplotlib.use("Agg")
import matplotlib.pyplot as plt
import numpy as np

from gp_common import (
    describe_predicted_field,
    describe_reference_field,
    descriptor_comparison,
    load_config,
    load_severity_dataset,
    make_sparse_selection,
    reconstruct_methods,
    severity_probability,
)


DEFAULT_CONFIG = Path(__file__).resolve().parents[1] / "configs" / "gp_config.yaml"


def _colored_points(figure, axis, coords, values, title, cmap, vmin=None, vmax=None):
    points = axis.scatter(
        coords[:, 0],
        coords[:, 1],
        c=values,
        cmap=cmap,
        vmin=vmin,
        vmax=vmax,
        s=8,
        linewidths=0,
    )
    figure.colorbar(points, ax=axis, fraction=0.046, pad=0.04)
    axis.set_title(title)


def _mark_centroid(axis, centroid, marker, color, label):
    if centroid is None:
        return
    axis.scatter(
        centroid[0],
        centroid[1],
        marker=marker,
        color=color,
        edgecolor="black",
        linewidth=0.8,
        s=110,
        label=label,
        zorder=5,
    )


def plot_gp_result(
    dataset,
    selection,
    gp_reconstruction,
    evaluation_config,
    output_path,
):
    coords = dataset["coords"]
    severity = dataset["severity"]
    mean = gp_reconstruction["mean"]
    std = gp_reconstruction["std"]
    probability = severity_probability(
        mean, std, float(evaluation_config["severity_threshold"])
    )
    reference = describe_reference_field(coords, severity, evaluation_config)
    predicted = describe_predicted_field(
        coords, mean, std, evaluation_config
    )
    comparison = descriptor_comparison(reference, predicted)

    finite_values = np.concatenate([severity[np.isfinite(severity)], mean])
    severity_min, severity_max = np.quantile(finite_values, [0.01, 0.99])
    heldout = selection["heldout_indices"]
    absolute_error = np.abs(mean[heldout] - severity[heldout])

    figure, axes = plt.subplots(
        2, 3, figsize=(16, 10), constrained_layout=True
    )
    axes = axes.ravel()

    axes[0].plot(coords[:, 0], coords[:, 1], color="0.85", linewidth=0.5)
    _colored_points(
        figure,
        axes[0],
        coords,
        severity,
        "Full measured severity reference",
        "magma",
        severity_min,
        severity_max,
    )
    _mark_centroid(
        axes[0], reference["centroid"], "X", "cyan", "Full reference centroid"
    )
    if reference["centroid"] is not None:
        axes[0].legend(loc="best", fontsize=8)

    axes[1].plot(coords[:, 0], coords[:, 1], color="0.88", linewidth=0.5)
    for line_id in selection["selected_line_ids"]:
        indices = np.flatnonzero(dataset["line_ids"] == line_id)
        axes[1].plot(
            coords[indices, 0],
            coords[indices, 1],
            linewidth=2.0,
            label=f"line {int(line_id)}",
        )
    train = selection["selected_indices"]
    axes[1].scatter(
        coords[train, 0],
        coords[train, 1],
        color="black",
        s=7,
        zorder=4,
        label="GP observations",
    )
    axes[1].set_title(
        f"Sparse input: {selection['num_selected_lines']} measured lines"
    )
    axes[1].legend(loc="best", fontsize=7, ncol=2)

    _colored_points(
        figure,
        axes[2],
        coords,
        mean,
        "GP posterior mean",
        "magma",
        severity_min,
        severity_max,
    )
    _mark_centroid(
        axes[2], reference["centroid"], "X", "cyan", "Full reference"
    )
    _mark_centroid(
        axes[2], predicted["centroid"], "P", "lime", "GP predicted"
    )
    if reference["centroid"] is not None or predicted["centroid"] is not None:
        axes[2].legend(loc="best", fontsize=8)

    _colored_points(
        figure,
        axes[3],
        coords,
        std,
        "GP posterior predictive std",
        "viridis",
        0.0,
        float(np.quantile(std, 0.99)),
    )

    _colored_points(
        figure,
        axes[4],
        coords,
        probability,
        "Posterior gap probability",
        "plasma",
        0.0,
        1.0,
    )
    _mark_centroid(
        axes[4], reference["centroid"], "X", "cyan", "Full reference"
    )
    _mark_centroid(
        axes[4], predicted["centroid"], "P", "lime", "GP predicted"
    )
    if reference["centroid"] is not None or predicted["centroid"] is not None:
        axes[4].legend(loc="best", fontsize=8)

    axes[5].scatter(coords[:, 0], coords[:, 1], color="0.9", s=4)
    _colored_points(
        figure,
        axes[5],
        coords[heldout],
        absolute_error,
        "Absolute error on held-out measured lines",
        "inferno",
        0.0,
        float(np.quantile(absolute_error, 0.99)),
    )

    for axis in axes:
        axis.set_xlabel("x (mm)")
        axis.set_ylabel("y (mm)")
        axis.set_aspect("equal", adjustable="box")

    parameters = gp_reconstruction["parameters"]
    centroid_error = comparison["centroid_error_mm"]
    error_text = (
        "undefined"
        if centroid_error == ""
        else f"{float(centroid_error):.2f} mm"
    )
    figure.suptitle(
        (
            f"{dataset['scan_id']} | target={dataset['target']} | "
            f"{selection['pattern_name']} {selection['num_selected_lines']} lines\n"
            f"Matérn-5/2 lx={parameters['lengthscale_x']:.3f}, "
            f"ly={parameters['lengthscale_y']:.3f} | "
            f"centroid error={error_text} | "
            f"direction={reference['direction']} -> {predicted['direction']}"
        ),
        fontsize=12,
    )
    output_path = Path(output_path)
    output_path.parent.mkdir(parents=True, exist_ok=True)
    figure.savefig(output_path, dpi=170)
    plt.close(figure)
    return output_path


def main():
    parser = argparse.ArgumentParser(
        description="Plot one sparse-line GP reconstruction."
    )
    parser.add_argument("--input", required=True)
    parser.add_argument(
        "--pattern",
        required=True,
        choices=["prefix", "uniform", "progressive"],
    )
    parser.add_argument("--line-count", "--line_count", type=int, required=True)
    parser.add_argument("--target", default="combined_severity")
    parser.add_argument("--config", default=str(DEFAULT_CONFIG))
    parser.add_argument("--points-per-line", type=int)
    parser.add_argument("--output", required=True)
    args = parser.parse_args()

    config = load_config(args.config)
    points_per_line = (
        args.points_per_line
        if args.points_per_line is not None
        else int(config["selection"]["points_per_line"])
    )
    dataset = load_severity_dataset(args.input, args.target)
    selection = make_sparse_selection(
        dataset, args.pattern, args.line_count, points_per_line
    )
    gp_result = reconstruct_methods(dataset, selection, config)["gp"]
    output = plot_gp_result(
        dataset,
        selection,
        gp_result,
        config["evaluation"],
        args.output,
    )
    print(f"Saved figure: {output}")


if __name__ == "__main__":
    main()
