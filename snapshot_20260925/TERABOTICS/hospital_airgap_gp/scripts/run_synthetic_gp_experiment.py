#!/usr/bin/env python3
import argparse
from collections import defaultdict
import csv
import json
import math
from pathlib import Path
import sys

import matplotlib

matplotlib.use("Agg")
import matplotlib.pyplot as plt
import numpy as np
from scipy.interpolate import RegularGridInterpolator

SCRIPT_DIR = Path(__file__).resolve().parent
if str(SCRIPT_DIR) not in sys.path:
    sys.path.insert(0, str(SCRIPT_DIR))

from gp_common import fit_gp_predict, interpolate_baselines  # noqa: E402
from route_common import (  # noqa: E402
    evenly_subsample,
    rectangular_spiral_vertices,
    sample_polyline,
    zigzag_vertices,
)
from synthetic_thz_common import (  # noqa: E402
    binary_metrics,
    choose_binary_threshold,
    fit_logistic_model,
    load_config,
    roc_auc,
)


METHODS = ("direct", "nearest", "rbf", "gp")


def parse_args():
    parser = argparse.ArgumentParser(
        description="Run synthetic continuous-route GP experiment."
    )
    parser.add_argument(
        "--config",
        default=str(
            SCRIPT_DIR.parent / "configs" / "synthetic_thz_config.yaml"
        ),
    )
    parser.add_argument(
        "--dataset",
        default=str(
            SCRIPT_DIR.parent
            / "results"
            / "synthetic_thz"
            / "synthetic_thz_fields.npz"
        ),
    )
    parser.add_argument(
        "--output-dir",
        default=str(
            SCRIPT_DIR.parent
            / "results"
            / "synthetic_route_gp"
        ),
    )
    return parser.parse_args()


def scalar(value):
    if isinstance(value, np.generic):
        return value.item()
    return value


def write_csv(path, rows):
    path = Path(path)
    path.parent.mkdir(parents=True, exist_ok=True)
    if not rows:
        return
    fieldnames = list(rows[0])
    with path.open("w", newline="") as handle:
        writer = csv.DictWriter(handle, fieldnames=fieldnames)
        writer.writeheader()
        writer.writerows(rows)


def build_routes(x, y, config):
    bounds = (float(x[0]), float(x[-1]), float(y[0]), float(y[-1]))
    spacing = float(config["routes"]["path_sample_spacing_mm"])
    route_specs = (
        (
            "zigzag_12",
            zigzag_vertices(
                bounds, int(config["routes"]["zigzag_passes"])
            ),
            "continuous 12-pass boustrophedon",
        ),
        (
            "spiral_outer_in",
            rectangular_spiral_vertices(
                bounds, float(config["routes"]["spiral_pitch_mm"])
            ),
            "continuous outer-to-inner rectangular spiral",
        ),
    )
    routes = {}
    for name, vertices, description in route_specs:
        points, distance = sample_polyline(vertices, spacing)
        routes[name] = {
            "name": name,
            "description": description,
            "vertices": vertices,
            "points": points,
            "distance": distance,
            "length_mm": float(distance[-1]),
        }
    return routes


def route_budgets(route, step_mm):
    budgets = list(
        np.arange(float(step_mm), route["length_mm"], float(step_mm))
    )
    if not budgets or route["length_mm"] - budgets[-1] > 1e-6:
        budgets.append(route["length_mm"])
    return budgets


def interpolate_map(values, x, y, points):
    interpolator = RegularGridInterpolator(
        (y, x),
        np.asarray(values, dtype=np.float64),
        method="linear",
        bounds_error=False,
        fill_value=None,
    )
    return np.asarray(
        interpolator(
            np.column_stack((points[:, 1], points[:, 0]))
        ),
        dtype=np.float64,
    )


def top_mean(values, count):
    values = np.asarray(values, dtype=np.float64)
    count = min(max(1, int(count)), len(values))
    return float(np.mean(np.partition(values, -count)[-count:]))


def weighted_centroid(coords, values, floor=0.0):
    weights = np.maximum(
        np.asarray(values, dtype=np.float64) - float(floor), 0.0
    )
    if np.sum(weights) <= 1e-12:
        return np.asarray([np.nan, np.nan])
    return np.sum(coords * weights[:, None], axis=0) / np.sum(weights)


def map_metrics(
    truth_score,
    truth_label,
    prediction,
    coords,
    point_threshold,
    uncertainty=None,
):
    prediction = np.clip(np.asarray(prediction), 0.0, 1.0)
    truth_score = np.asarray(truth_score)
    truth_label = np.asarray(truth_label, dtype=bool)
    predicted_label = prediction >= float(point_threshold)
    intersection = int(np.sum(predicted_label & truth_label))
    union = int(np.sum(predicted_label | truth_label))
    truth_centroid = weighted_centroid(coords, truth_score, floor=0.05)
    predicted_centroid = weighted_centroid(
        coords, prediction, floor=point_threshold
    )
    if np.all(np.isfinite(truth_centroid)) and np.all(
        np.isfinite(predicted_centroid)
    ):
        centroid_error = float(
            np.linalg.norm(predicted_centroid - truth_centroid)
        )
    else:
        centroid_error = float("nan")
    result = {
        "map_rmse": float(
            np.sqrt(np.mean((prediction - truth_score) ** 2))
        ),
        "map_mae": float(np.mean(np.abs(prediction - truth_score))),
        "map_roc_auc": float(roc_auc(truth_label, prediction)),
        "map_iou": float(intersection / union) if union else float("nan"),
        "centroid_error_mm": centroid_error,
        "predicted_centroid_x_mm": float(predicted_centroid[0]),
        "predicted_centroid_y_mm": float(predicted_centroid[1]),
        "truth_centroid_x_mm": float(truth_centroid[0]),
        "truth_centroid_y_mm": float(truth_centroid[1]),
    }
    if uncertainty is None:
        result.update(
            {
                "mean_posterior_std": float("nan"),
                "posterior_95_coverage": float("nan"),
                "uncertainty_error_correlation": float("nan"),
            }
        )
    else:
        uncertainty = np.maximum(
            np.asarray(uncertainty, dtype=np.float64), 1e-9
        )
        absolute_error = np.abs(prediction - truth_score)
        if np.std(uncertainty) > 1e-12 and np.std(
            absolute_error
        ) > 1e-12:
            correlation = float(
                np.corrcoef(uncertainty, absolute_error)[0, 1]
            )
        else:
            correlation = float("nan")
        result.update(
            {
                "mean_posterior_std": float(np.mean(uncertainty)),
                "posterior_95_coverage": float(
                    np.mean(
                        absolute_error
                        <= 1.96 * uncertainty
                    )
                ),
                "uncertainty_error_correlation": correlation,
            }
        )
    return result


def route_checkpoint_rows(
    dataset,
    probability_maps,
    routes,
    config,
    point_threshold,
):
    x = np.asarray(dataset["x_mm"], dtype=np.float64)
    y = np.asarray(dataset["y_mm"], dtype=np.float64)
    xx, yy = np.meshgrid(x, y)
    query_coords = np.column_stack((xx.ravel(), yy.ravel()))
    scenario_ids = [str(value) for value in dataset["scenario_id"]]
    scenario_classes = [
        str(value) for value in dataset["scenario_class"]
    ]
    splits = [str(value) for value in dataset["split"]]
    scenario_positive = np.asarray(dataset["scenario_positive"], dtype=bool)
    true_scores = np.asarray(
        dataset["ground_truth_gap_score"], dtype=np.float64
    )
    true_labels = np.asarray(dataset["point_gap_label"], dtype=bool)
    maximum_observations = int(config["gp"]["max_observations"])
    gp_config = dict(config["gp"])
    checkpoint_step = float(config["routes"]["checkpoint_step_mm"])
    rows = []
    example_outputs = {}

    for scenario_index, scenario_id in enumerate(scenario_ids):
        if splits[scenario_index] not in {"validation", "test"}:
            continue
        truth_score = true_scores[scenario_index].ravel()
        truth_label = true_labels[scenario_index].ravel()
        probability_map = probability_maps[scenario_index]
        for route_name, route in routes.items():
            route_probabilities = interpolate_map(
                probability_map, x, y, route["points"]
            )
            budgets = route_budgets(route, checkpoint_step)
            for checkpoint_index, distance_budget in enumerate(budgets):
                traversed_indices = np.flatnonzero(
                    route["distance"] <= distance_budget + 1e-9
                )
                selected_indices = evenly_subsample(
                    traversed_indices, maximum_observations
                )
                observed_coords = route["points"][selected_indices]
                observed_values = route_probabilities[selected_indices]

                gp_fit = fit_gp_predict(
                    observed_coords,
                    observed_values,
                    query_coords,
                    gp_config,
                )
                gp_mean = np.clip(gp_fit.mean, 0.0, 1.0)
                gp_lcb = np.clip(
                    gp_fit.mean - 0.5 * gp_fit.std, 0.0, 1.0
                )
                baselines = interpolate_baselines(
                    observed_coords,
                    observed_values,
                    query_coords,
                    ["nearest", "rbf"],
                )
                predicted_maps = {
                    "nearest": np.clip(
                        baselines["nearest"], 0.0, 1.0
                    ),
                    "rbf": np.clip(baselines["rbf"], 0.0, 1.0),
                    "gp": gp_mean,
                }
                evidence_scores = {
                    "direct": top_mean(
                        route_probabilities[traversed_indices], 5
                    ),
                    "nearest": top_mean(
                        predicted_maps["nearest"],
                        max(5, len(query_coords) // 100),
                    ),
                    "rbf": top_mean(
                        predicted_maps["rbf"],
                        max(5, len(query_coords) // 100),
                    ),
                    "gp": top_mean(
                        gp_lcb, max(5, len(query_coords) // 100)
                    ),
                }
                common = {
                    "scenario_id": scenario_id,
                    "scenario_class": scenario_classes[scenario_index],
                    "scenario_positive": int(
                        scenario_positive[scenario_index]
                    ),
                    "split": splits[scenario_index],
                    "route": route_name,
                    "checkpoint_index": checkpoint_index + 1,
                    "checkpoint_distance_mm": float(distance_budget),
                    "route_length_mm": route["length_mm"],
                    "route_fraction": float(
                        distance_budget / route["length_mm"]
                    ),
                    "traversed_point_count": len(traversed_indices),
                    "model_observation_count": len(selected_indices),
                }
                for method in METHODS:
                    row = dict(common)
                    row["method"] = method
                    row["evidence_score"] = evidence_scores[method]
                    if method == "direct":
                        row.update(
                            {
                                "map_rmse": float("nan"),
                                "map_mae": float("nan"),
                                "map_roc_auc": float("nan"),
                                "map_iou": float("nan"),
                                "centroid_error_mm": float("nan"),
                                "predicted_centroid_x_mm": float("nan"),
                                "predicted_centroid_y_mm": float("nan"),
                                "truth_centroid_x_mm": float("nan"),
                                "truth_centroid_y_mm": float("nan"),
                                "mean_posterior_std": float("nan"),
                                "posterior_95_coverage": float("nan"),
                                "uncertainty_error_correlation": float("nan"),
                            }
                        )
                    else:
                        row.update(
                            map_metrics(
                                truth_score,
                                truth_label,
                                predicted_maps[method],
                                query_coords,
                                point_threshold,
                                uncertainty=(
                                    gp_fit.std
                                    if method == "gp"
                                    else None
                                ),
                            )
                        )
                    rows.append(row)

                if (
                    splits[scenario_index] == "test"
                    and scenario_classes[scenario_index]
                    in {"left_gap", "center_gap"}
                    and abs(distance_budget - 150.0)
                    < checkpoint_step / 2.0
                ):
                    key = (
                        scenario_classes[scenario_index],
                        route_name,
                    )
                    if key not in example_outputs:
                        example_outputs[key] = {
                            "scenario_id": scenario_id,
                            "route_points": route["points"][
                                traversed_indices
                            ],
                            "truth": truth_score.reshape(len(y), len(x)),
                            "point_probability": probability_map,
                            **{
                                method: predicted_maps[method].reshape(
                                    len(y), len(x)
                                )
                                for method in ("nearest", "rbf", "gp")
                            },
                            "gp_std": gp_fit.std.reshape(len(y), len(x)),
                        }
        print(
            f"route replay: {scenario_id} "
            f"{scenario_classes[scenario_index]} {splits[scenario_index]}"
        )
    return rows, example_outputs


def policy_outcomes(rows, method, threshold, split):
    grouped = defaultdict(list)
    for row in rows:
        if row["method"] == method and row["split"] == split:
            grouped[(row["scenario_id"], row["route"])].append(row)
    outcomes = []
    for (scenario_id, route), group in grouped.items():
        group.sort(key=lambda row: row["checkpoint_distance_mm"])
        first = next(
            (
                row
                for row in group
                if float(row["evidence_score"]) >= float(threshold)
            ),
            None,
        )
        template = group[0]
        positive = bool(int(template["scenario_positive"]))
        stopped = first is not None
        stop_fraction = (
            float(first["route_fraction"]) if stopped else 1.0
        )
        outcomes.append(
            {
                "scenario_id": scenario_id,
                "scenario_class": template["scenario_class"],
                "scenario_positive": int(positive),
                "split": split,
                "route": route,
                "method": method,
                "policy_threshold": float(threshold),
                "stopped_positive": int(stopped),
                "correct_positive_detection": int(stopped and positive),
                "false_positive_stop": int(stopped and not positive),
                "missed_positive": int((not stopped) and positive),
                "stop_distance_mm": (
                    float(first["checkpoint_distance_mm"])
                    if stopped
                    else float(template["route_length_mm"])
                ),
                "route_length_mm": float(template["route_length_mm"]),
                "scanned_fraction": stop_fraction,
                "saved_fraction_for_positive": (
                    float(1.0 - stop_fraction)
                    if positive and stopped
                    else 0.0
                ),
                "stop_evidence_score": (
                    float(first["evidence_score"])
                    if stopped
                    else float(group[-1]["evidence_score"])
                ),
                "stop_checkpoint_index": (
                    int(first["checkpoint_index"]) if stopped else -1
                ),
                "centroid_error_mm_at_stop": (
                    float(first["centroid_error_mm"])
                    if stopped and method != "direct"
                    else float("nan")
                ),
            }
        )
    return outcomes


def tune_policy_thresholds(rows):
    thresholds = np.linspace(0.05, 0.95, 181)
    selected = {}
    sweep_rows = []
    for method in METHODS:
        method_rows = []
        for threshold in thresholds:
            outcomes = policy_outcomes(
                rows, method, threshold, "validation"
            )
            positives = [
                row for row in outcomes if row["scenario_positive"]
            ]
            negatives = [
                row for row in outcomes if not row["scenario_positive"]
            ]
            detection_rate = float(
                np.mean(
                    [
                        row["correct_positive_detection"]
                        for row in positives
                    ]
                )
            )
            false_positive_rate = float(
                np.mean(
                    [row["false_positive_stop"] for row in negatives]
                )
            )
            detected_fractions = [
                row["scanned_fraction"]
                for row in positives
                if row["correct_positive_detection"]
            ]
            median_fraction = (
                float(np.median(detected_fractions))
                if detected_fractions
                else 1.0
            )
            item = {
                "method": method,
                "threshold": float(threshold),
                "validation_positive_detection_rate": detection_rate,
                "validation_negative_false_stop_rate": false_positive_rate,
                "validation_median_detected_scanned_fraction": median_fraction,
            }
            method_rows.append(item)
            sweep_rows.append(item)
        feasible = [
            row
            for row in method_rows
            if row["validation_negative_false_stop_rate"] <= 0.05
        ]
        pool = feasible if feasible else method_rows
        best = max(
            pool,
            key=lambda row: (
                row["validation_positive_detection_rate"],
                -row[
                    "validation_median_detected_scanned_fraction"
                ],
                -row["validation_negative_false_stop_rate"],
                row["threshold"],
            ),
        )
        selected[method] = float(best["threshold"])
    return selected, sweep_rows


def summarize_outcomes(outcomes):
    grouped = defaultdict(list)
    for row in outcomes:
        grouped[(row["route"], row["method"])].append(row)
    summaries = []
    for (route, method), group in sorted(grouped.items()):
        positives = [row for row in group if row["scenario_positive"]]
        negatives = [row for row in group if not row["scenario_positive"]]
        detected = [
            row for row in positives if row["correct_positive_detection"]
        ]
        summaries.append(
            {
                "route": route,
                "method": method,
                "test_positive_count": len(positives),
                "test_negative_count": len(negatives),
                "positive_detection_rate": float(
                    np.mean(
                        [
                            row["correct_positive_detection"]
                            for row in positives
                        ]
                    )
                ),
                "negative_false_stop_rate": float(
                    np.mean(
                        [row["false_positive_stop"] for row in negatives]
                    )
                ),
                "median_scanned_fraction_detected": (
                    float(
                        np.median(
                            [row["scanned_fraction"] for row in detected]
                        )
                    )
                    if detected
                    else float("nan")
                ),
                "mean_saved_fraction_all_positives": float(
                    np.mean(
                        [
                            row["saved_fraction_for_positive"]
                            for row in positives
                        ]
                    )
                ),
                "median_centroid_error_mm_detected": (
                    float(
                        np.nanmedian(
                            [
                                row["centroid_error_mm_at_stop"]
                                for row in detected
                            ]
                        )
                    )
                    if method != "direct" and detected
                    else float("nan")
                ),
                "policy_threshold": float(group[0]["policy_threshold"]),
            }
        )
    return summaries


def summarize_reconstruction(rows):
    grouped = defaultdict(list)
    for row in rows:
        if row["split"] != "test" or row["method"] == "direct":
            continue
        grouped[
            (
                row["route"],
                row["method"],
                int(row["checkpoint_index"]),
            )
        ].append(row)
    summaries = []
    for (route, method, checkpoint), group in sorted(grouped.items()):
        summaries.append(
            {
                "route": route,
                "method": method,
                "checkpoint_index": checkpoint,
                "mean_distance_mm": float(
                    np.mean(
                        [row["checkpoint_distance_mm"] for row in group]
                    )
                ),
                "mean_route_fraction": float(
                    np.mean([row["route_fraction"] for row in group])
                ),
                "mean_map_rmse": float(
                    np.mean([row["map_rmse"] for row in group])
                ),
                "mean_map_mae": float(
                    np.mean([row["map_mae"] for row in group])
                ),
                "mean_map_roc_auc": float(
                    np.nanmean([row["map_roc_auc"] for row in group])
                ),
                "mean_map_iou": float(
                    np.nanmean([row["map_iou"] for row in group])
                ),
                "median_centroid_error_mm_positive": float(
                    np.nanmedian(
                        [
                            row["centroid_error_mm"]
                            for row in group
                            if row["scenario_positive"]
                        ]
                    )
                ),
                "mean_posterior_std": float(
                    np.nanmean(
                        [row["mean_posterior_std"] for row in group]
                    )
                )
                if method == "gp"
                else float("nan"),
                "mean_posterior_95_coverage": float(
                    np.nanmean(
                        [row["posterior_95_coverage"] for row in group]
                    )
                )
                if method == "gp"
                else float("nan"),
                "mean_uncertainty_error_correlation": float(
                    np.nanmean(
                        [
                            row["uncertainty_error_correlation"]
                            for row in group
                        ]
                    )
                )
                if method == "gp"
                else float("nan"),
            }
        )
    return summaries


def plot_routes(output_dir, routes, x, y):
    figure, axes = plt.subplots(1, 2, figsize=(12, 5))
    for axis, (route_name, route) in zip(axes, routes.items()):
        axis.plot(
            route["vertices"][:, 0],
            route["vertices"][:, 1],
            marker="o",
            markersize=2,
            linewidth=1.3,
        )
        axis.scatter(
            route["vertices"][0, 0],
            route["vertices"][0, 1],
            color="green",
            s=50,
            label="start",
        )
        axis.scatter(
            route["vertices"][-1, 0],
            route["vertices"][-1, 1],
            color="red",
            s=50,
            label="end",
        )
        axis.set_xlim(x[0] - 0.5, x[-1] + 0.5)
        axis.set_ylim(y[0] - 0.5, y[-1] + 0.5)
        axis.set_aspect("equal")
        axis.set_title(
            f"{route_name}: {route['length_mm']:.1f} mm"
        )
        axis.set_xlabel("x (mm)")
        axis.set_ylabel("y (mm)")
        axis.legend()
        axis.grid(alpha=0.2)
    figure.tight_layout()
    figure.savefig(output_dir / "route_geometry.png", dpi=180)
    plt.close(figure)


def plot_classifier_distributions(
    output_dir, dataset, probability_maps, point_threshold
):
    test = np.asarray(dataset["split"]) == "test"
    classes = np.asarray(dataset["scenario_class"])
    figure, axis = plt.subplots(figsize=(9, 5))
    groups = (
        ("good_contact", test & (classes == "good_contact")),
        ("dry_only", test & (classes == "dry_only")),
        (
            "air_gap",
            test
            & (classes != "good_contact")
            & (classes != "dry_only"),
        ),
    )
    for label, mask in groups:
        axis.hist(
            probability_maps[mask].ravel(),
            bins=np.linspace(0.0, 1.0, 51),
            density=True,
            histtype="step",
            linewidth=1.8,
            label=label,
        )
    axis.axvline(
        point_threshold,
        color="black",
        linestyle="--",
        label=f"validation threshold={point_threshold:.3f}",
    )
    axis.set_yscale("log")
    axis.set_xlabel("Single-point synthetic air-gap probability")
    axis.set_ylabel("Density (log scale)")
    axis.set_title("Held-out skin-profile test distributions")
    axis.legend()
    axis.grid(alpha=0.2)
    figure.tight_layout()
    figure.savefig(
        output_dir / "point_classifier_test_distributions.png", dpi=180
    )
    plt.close(figure)


def plot_early_stop_summary(output_dir, summaries):
    routes = sorted({row["route"] for row in summaries})
    x_positions = np.arange(len(METHODS))
    figure, axes = plt.subplots(1, 2, figsize=(13, 5))
    width = 0.36
    for route_index, route in enumerate(routes):
        selected = {
            row["method"]: row
            for row in summaries
            if row["route"] == route
        }
        offset = (route_index - (len(routes) - 1) / 2.0) * width
        axes[0].bar(
            x_positions + offset,
            [
                selected[method]["positive_detection_rate"]
                for method in METHODS
            ],
            width=width,
            label=route,
        )
        axes[1].bar(
            x_positions + offset,
            [
                selected[method]["mean_saved_fraction_all_positives"]
                for method in METHODS
            ],
            width=width,
            label=route,
        )
    for axis in axes:
        axis.set_xticks(x_positions, METHODS)
        axis.set_ylim(0.0, 1.0)
        axis.grid(axis="y", alpha=0.2)
        axis.legend()
    axes[0].set_ylabel("Test positive detection rate")
    axes[0].set_title("Positive-only stopping sensitivity")
    axes[1].set_ylabel("Mean saved route fraction over all positives")
    axes[1].set_title("Route distance saved")
    figure.tight_layout()
    figure.savefig(output_dir / "early_stop_test_summary.png", dpi=180)
    plt.close(figure)


def plot_reconstruction_summary(output_dir, summaries):
    figure, axes = plt.subplots(1, 2, figsize=(13, 5))
    for route in sorted({row["route"] for row in summaries}):
        for method in ("nearest", "rbf", "gp"):
            selected = [
                row
                for row in summaries
                if row["route"] == route and row["method"] == method
            ]
            selected.sort(key=lambda row: row["mean_route_fraction"])
            label = f"{route}/{method}"
            axes[0].plot(
                [row["mean_route_fraction"] for row in selected],
                [row["mean_map_rmse"] for row in selected],
                marker="o",
                markersize=3,
                label=label,
            )
            axes[1].plot(
                [row["mean_route_fraction"] for row in selected],
                [
                    row["median_centroid_error_mm_positive"]
                    for row in selected
                ],
                marker="o",
                markersize=3,
                label=label,
            )
    axes[0].set_ylabel("Mean map RMSE")
    axes[1].set_ylabel("Median positive centroid error (mm)")
    for axis in axes:
        axis.set_xlabel("Scanned route fraction")
        axis.grid(alpha=0.2)
    axes[0].set_title("Test field reconstruction")
    axes[1].set_title("Test air-gap localization")
    handles, labels = axes[1].get_legend_handles_labels()
    figure.legend(
        handles,
        labels,
        loc="lower center",
        ncol=3,
        fontsize=8,
    )
    figure.tight_layout(rect=(0.0, 0.12, 1.0, 1.0))
    figure.savefig(
        output_dir / "reconstruction_test_summary.png", dpi=180
    )
    plt.close(figure)


def plot_example_reconstructions(
    output_dir, examples, x, y
):
    for scenario_class in ("left_gap", "center_gap"):
        figure, axes = plt.subplots(2, 6, figsize=(20, 7))
        for row_index, route in enumerate(
            ("zigzag_12", "spiral_outer_in")
        ):
            example = examples.get((scenario_class, route))
            if example is None:
                continue
            panels = (
                ("truth", "Truth score"),
                ("point_probability", "Full point probability"),
                ("nearest", "Nearest"),
                ("rbf", "RBF"),
                ("gp", "GP posterior mean"),
                ("gp_std", "GP posterior std"),
            )
            for column_index, (key, title) in enumerate(panels):
                axis = axes[row_index, column_index]
                value_max = (
                    max(0.1, float(np.nanmax(example[key])))
                    if key == "gp_std"
                    else 1.0
                )
                image = axis.imshow(
                    example[key],
                    origin="lower",
                    extent=(x[0], x[-1], y[0], y[-1]),
                    vmin=0.0,
                    vmax=value_max,
                    cmap="viridis",
                    aspect="auto",
                )
                path = example["route_points"]
                axis.plot(
                    path[:, 0],
                    path[:, 1],
                    color="white",
                    linewidth=0.6,
                    alpha=0.7,
                )
                axis.set_title(f"{route}: {title}", fontsize=9)
                axis.set_xlabel("x (mm)")
                axis.set_ylabel("y (mm)")
                figure.colorbar(image, ax=axis, fraction=0.046)
        figure.suptitle(
            f"{scenario_class} reconstruction near 150 mm"
        )
        figure.tight_layout()
        figure.savefig(
            output_dir / f"example_{scenario_class}_150mm.png",
            dpi=170,
        )
        plt.close(figure)


def main():
    args = parse_args()
    config = load_config(args.config)
    output_dir = Path(args.output_dir).resolve()
    output_dir.mkdir(parents=True, exist_ok=True)
    dataset_path = Path(args.dataset).resolve()
    dataset = np.load(dataset_path, allow_pickle=True)

    features = np.asarray(dataset["features"], dtype=np.float32)
    labels = np.asarray(dataset["point_gap_label"], dtype=bool)
    splits = np.asarray(dataset["split"])
    train_mask = splits == "train"
    validation_mask = splits == "validation"
    test_mask = splits == "test"
    feature_count = features.shape[-1]
    logistic = fit_logistic_model(
        features[train_mask].reshape(-1, feature_count),
        labels[train_mask].ravel(),
        regularization=0.05,
        maximum_samples=15000,
        random_seed=config["dataset"]["random_seed"],
    )
    probability_maps = logistic.predict_proba(
        features.reshape(-1, feature_count)
    ).reshape(labels.shape)
    validation_probabilities = probability_maps[
        validation_mask
    ].ravel()
    point_threshold, validation_threshold_metrics = (
        choose_binary_threshold(
            labels[validation_mask].ravel(),
            validation_probabilities,
            minimum_specificity=0.95,
        )
    )
    point_metrics = []
    for split_name, mask in (
        ("train", train_mask),
        ("validation", validation_mask),
        ("test", test_mask),
    ):
        metrics = binary_metrics(
            labels[mask].ravel(),
            probability_maps[mask].ravel(),
            point_threshold,
        )
        metrics["split"] = split_name
        point_metrics.append(
            {"split": split_name, **{k: scalar(v) for k, v in metrics.items()}}
        )

    x = np.asarray(dataset["x_mm"], dtype=np.float64)
    y = np.asarray(dataset["y_mm"], dtype=np.float64)
    routes = build_routes(x, y, config)
    checkpoint_rows, examples = route_checkpoint_rows(
        dataset,
        probability_maps,
        routes,
        config,
        point_threshold,
    )
    policy_thresholds, policy_sweep = tune_policy_thresholds(
        checkpoint_rows
    )
    test_outcomes = []
    validation_outcomes = []
    for method in METHODS:
        threshold = policy_thresholds[method]
        validation_outcomes.extend(
            policy_outcomes(
                checkpoint_rows, method, threshold, "validation"
            )
        )
        test_outcomes.extend(
            policy_outcomes(
                checkpoint_rows, method, threshold, "test"
            )
        )
    outcome_summaries = summarize_outcomes(test_outcomes)
    reconstruction_summaries = summarize_reconstruction(
        checkpoint_rows
    )

    write_csv(output_dir / "point_classifier_metrics.csv", point_metrics)
    write_csv(output_dir / "route_checkpoint_metrics.csv", checkpoint_rows)
    write_csv(output_dir / "policy_validation_sweep.csv", policy_sweep)
    write_csv(
        output_dir / "policy_validation_outcomes.csv",
        validation_outcomes,
    )
    write_csv(output_dir / "policy_test_outcomes.csv", test_outcomes)
    write_csv(
        output_dir / "policy_test_summary.csv", outcome_summaries
    )
    write_csv(
        output_dir / "reconstruction_test_summary.csv",
        reconstruction_summaries,
    )
    route_geometry = [
        {
            "route": name,
            "description": route["description"],
            "length_mm": route["length_mm"],
            "sample_point_count": len(route["points"]),
            "vertex_count": len(route["vertices"]),
        }
        for name, route in routes.items()
    ]
    write_csv(output_dir / "route_geometry.csv", route_geometry)

    plot_routes(output_dir, routes, x, y)
    plot_classifier_distributions(
        output_dir, dataset, probability_maps, point_threshold
    )
    plot_early_stop_summary(output_dir, outcome_summaries)
    plot_reconstruction_summary(
        output_dir, reconstruction_summaries
    )
    plot_example_reconstructions(output_dir, examples, x, y)

    metadata = {
        "dataset": str(dataset_path),
        "config": str(Path(args.config).resolve()),
        "point_classifier": logistic.to_json_dict(),
        "point_classifier_threshold": point_threshold,
        "point_classifier_validation_threshold_metrics": (
            validation_threshold_metrics
        ),
        "point_classifier_metrics": point_metrics,
        "policy_thresholds_selected_on_validation": policy_thresholds,
        "route_geometry": route_geometry,
        "policy_test_summary": outcome_summaries,
        "method_definitions": {
            "direct": (
                "Mean of the five highest measured point probabilities "
                "in the traversed prefix; no field reconstruction."
            ),
            "nearest": (
                "Nearest-neighbour field from the same capped observations."
            ),
            "rbf": (
                "Thin-plate-spline RBF field from the same capped observations."
            ),
            "gp": (
                "Matern-5/2 GP; stop evidence uses posterior mean minus "
                "0.5 posterior standard deviations."
            ),
        },
        "policy_scope": (
            "Positive-only early stop. Absence of a stop is not an early "
            "good-contact decision."
        ),
        "limitations": [
            "All reported route results are synthetic-domain results.",
            "Route thresholds were selected only on validation scenarios.",
            "The test profiles are held out, but all profiles share the same multilayer skin model.",
            "The virtual stage samples a static field and does not model acceleration or controller latency.",
        ],
    }
    with (output_dir / "experiment_metadata.json").open("w") as handle:
        json.dump(metadata, handle, indent=2)
    print(f"Point threshold: {point_threshold:.4f}")
    print(json.dumps(point_metrics, indent=2))
    print(json.dumps(outcome_summaries, indent=2))
    print(f"Saved results: {output_dir}")


if __name__ == "__main__":
    main()
