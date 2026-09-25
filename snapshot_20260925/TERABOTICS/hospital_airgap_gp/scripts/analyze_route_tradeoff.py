#!/usr/bin/env python3
"""Summarize route distance versus operational accuracy.

This script deliberately keeps the per-scan replay table private. Published
outputs contain only aggregate estimates and patient-cluster bootstrap
intervals.
"""

import argparse
import json
import math
from datetime import datetime, timezone
from pathlib import Path

import matplotlib

matplotlib.use("Agg")
import matplotlib.pyplot as plt
import numpy as np

from gp_common import read_csv, write_csv
from route_common import ACTION_DIRECTIONS, NO_ACTION_DIRECTIONS


DEFAULT_RESULTS = Path(__file__).resolve().parents[1] / "results"
DEFAULT_ROUTE_RESULTS = DEFAULT_RESULTS / "route_experiment" / "tables"
DEFAULT_OUTPUT = DEFAULT_RESULTS / "route_tradeoff"
BOOTSTRAP_METRICS = (
    "mean_distance_mm",
    "mean_distance_fraction_of_zigzag_12",
    "exact_direction_rate",
    "action_detection_sensitivity",
    "exact_action_direction_rate",
    "no_action_specificity",
    "balanced_operational_accuracy",
    "false_action_rate",
    "missed_action_rate",
    "wrong_cardinal_direction_rate",
    "mean_full_field_rmse",
    "mean_centroid_error_mm",
    "early_positive_stop_rate",
    "correct_early_action_rate_among_actions",
    "wrong_early_action_rate_among_actions",
    "false_early_action_rate_among_no_action",
)
PAIRED_METRICS = (
    "mean_distance_mm",
    "exact_direction_rate",
    "action_detection_sensitivity",
    "exact_action_direction_rate",
    "no_action_specificity",
    "balanced_operational_accuracy",
    "false_action_rate",
    "missed_action_rate",
)


def numeric(row, field):
    value = row.get(field, "")
    if value in {"", None}:
        return float("nan")
    try:
        result = float(value)
    except (TypeError, ValueError):
        return float("nan")
    return result if math.isfinite(result) else float("nan")


def mean_finite(values):
    values = np.asarray(list(values), dtype=np.float64)
    values = values[np.isfinite(values)]
    return float(np.mean(values)) if len(values) else float("nan")


def rate(rows, predicate):
    return float(np.mean([float(predicate(row)) for row in rows])) if rows else float("nan")


def summarize_rows(rows, distance_field, prediction_field):
    action = [
        row for row in rows if row["reference_direction"] in ACTION_DIRECTIONS
    ]
    no_action = [
        row
        for row in rows
        if row["reference_direction"] in NO_ACTION_DIRECTIONS
    ]
    cardinal = [
        row
        for row in rows
        if row["reference_direction"] in {"left", "right", "top", "bottom"}
    ]
    exact_action = rate(
        action,
        lambda row: row[prediction_field] == row["reference_direction"],
    )
    specificity = rate(
        no_action,
        lambda row: row[prediction_field] in NO_ACTION_DIRECTIONS,
    )
    balanced = mean_finite([exact_action, specificity])
    result = {
        "n_scans": len(rows),
        "n_patients": len(
            {
                row.get("patient_id") or row.get("scan_id")
                for row in rows
            }
        ),
        "n_reference_action": len(action),
        "n_reference_no_action": len(no_action),
        "mean_distance_mm": mean_finite(
            numeric(row, distance_field) for row in rows
        ),
        "mean_distance_fraction_of_zigzag_12": mean_finite(
            numeric(row, "distance_fraction_of_zigzag_12") for row in rows
        ),
        "exact_direction_rate": rate(
            rows,
            lambda row: row[prediction_field] == row["reference_direction"],
        ),
        "action_detection_sensitivity": rate(
            action,
            lambda row: row[prediction_field] in ACTION_DIRECTIONS,
        ),
        "exact_action_direction_rate": exact_action,
        "no_action_specificity": specificity,
        "balanced_operational_accuracy": balanced,
        "false_action_rate": rate(
            no_action,
            lambda row: row[prediction_field] in ACTION_DIRECTIONS,
        ),
        "missed_action_rate": rate(
            action,
            lambda row: row[prediction_field] not in ACTION_DIRECTIONS,
        ),
        "wrong_cardinal_direction_rate": rate(
            cardinal,
            lambda row: row[prediction_field] != row["reference_direction"],
        ),
        "mean_full_field_rmse": mean_finite(
            numeric(row, "full_field_rmse") for row in rows
        ),
        "mean_centroid_error_mm": mean_finite(
            numeric(row, "centroid_error_mm") for row in rows
        ),
        "mean_spot_coverage_fraction": mean_finite(
            numeric(row, "spot_coverage_fraction") for row in rows
        ),
        "mean_saved_route_distance_mm": mean_finite(
            numeric(row, "saved_route_distance_mm") for row in rows
        ),
        "early_positive_stop_rate": mean_finite(
            numeric(row, "early_positive_stop") for row in rows
        ),
        "correct_early_action_rate_among_actions": mean_finite(
            numeric(row, "correct_early_action") for row in action
        ),
        "wrong_early_action_rate_among_actions": mean_finite(
            numeric(row, "wrong_early_action") for row in action
        ),
        "false_early_action_rate_among_no_action": mean_finite(
            numeric(row, "false_early_action") for row in no_action
        ),
    }
    return result


def patient_bootstrap(rows, distance_field, prediction_field, replicates, rng):
    clusters = {}
    for row in rows:
        key = row.get("patient_id") or row.get("scan_id")
        clusters.setdefault(key, []).append(row)
    keys = sorted(clusters)
    samples = {name: [] for name in BOOTSTRAP_METRICS}
    if not keys or replicates <= 0:
        return {f"{name}_ci_low": "" for name in BOOTSTRAP_METRICS} | {
            f"{name}_ci_high": "" for name in BOOTSTRAP_METRICS
        }
    for _ in range(replicates):
        selected = rng.integers(0, len(keys), size=len(keys))
        bootstrap_rows = []
        for index in selected:
            bootstrap_rows.extend(clusters[keys[int(index)]])
        metrics = summarize_rows(
            bootstrap_rows, distance_field, prediction_field
        )
        for name in BOOTSTRAP_METRICS:
            value = metrics[name]
            if math.isfinite(value):
                samples[name].append(value)
    intervals = {}
    for name, values in samples.items():
        if values:
            low, high = np.quantile(values, [0.025, 0.975])
            intervals[f"{name}_ci_low"] = float(low)
            intervals[f"{name}_ci_high"] = float(high)
        else:
            intervals[f"{name}_ci_low"] = ""
            intervals[f"{name}_ci_high"] = ""
    return intervals


def group_summary(
    rows,
    key_fields,
    distance_field,
    prediction_field,
    replicates,
    rng,
):
    groups = {}
    for row in rows:
        key = tuple(row[field] for field in key_fields)
        groups.setdefault(key, []).append(row)
    output = []
    for key, group in sorted(groups.items()):
        summary = dict(zip(key_fields, key))
        summary.update(summarize_rows(group, distance_field, prediction_field))
        summary.update(
            patient_bootstrap(
                group,
                distance_field,
                prediction_field,
                replicates,
                rng,
            )
        )
        output.append(summary)
    return output


def select_option(rows, selector):
    return [
        row
        for row in rows
        if all(row.get(field) == value for field, value in selector.items())
    ]


def paired_contrast(
    name,
    source,
    rows,
    baseline_selector,
    candidate_selector,
    distance_field,
    prediction_field,
    replicates,
    rng,
):
    baseline_by_scan = {
        row["scan_id"]: row for row in select_option(rows, baseline_selector)
    }
    candidate_by_scan = {
        row["scan_id"]: row for row in select_option(rows, candidate_selector)
    }
    scan_ids = sorted(set(baseline_by_scan) & set(candidate_by_scan))
    if not scan_ids:
        raise ValueError(f"No matched scans for contrast {name}")
    pairs = [
        (baseline_by_scan[scan_id], candidate_by_scan[scan_id])
        for scan_id in scan_ids
    ]
    baseline_rows = [pair[0] for pair in pairs]
    candidate_rows = [pair[1] for pair in pairs]
    baseline = summarize_rows(
        baseline_rows, distance_field, prediction_field
    )
    candidate = summarize_rows(
        candidate_rows, distance_field, prediction_field
    )
    result = {
        "contrast": name,
        "source": source,
        "n_matched_scans": len(pairs),
        "n_matched_patients": len(
            {
                row.get("patient_id") or row.get("scan_id")
                for row in baseline_rows
            }
        ),
    }
    for prefix, selector in (
        ("baseline", baseline_selector),
        ("candidate", candidate_selector),
    ):
        for field in ("route", "method", "checkpoint", "policy"):
            result[f"{prefix}_{field}"] = selector.get(field, "")
    for metric in PAIRED_METRICS:
        result[f"baseline_{metric}"] = baseline[metric]
        result[f"candidate_{metric}"] = candidate[metric]
        result[f"delta_{metric}"] = candidate[metric] - baseline[metric]

    clusters = {}
    for baseline_row, candidate_row in pairs:
        key = baseline_row.get("patient_id") or baseline_row.get("scan_id")
        clusters.setdefault(key, []).append((baseline_row, candidate_row))
    keys = sorted(clusters)
    samples = {metric: [] for metric in PAIRED_METRICS}
    for _ in range(replicates):
        selected = rng.integers(0, len(keys), size=len(keys))
        boot_baseline = []
        boot_candidate = []
        for index in selected:
            for baseline_row, candidate_row in clusters[keys[int(index)]]:
                boot_baseline.append(baseline_row)
                boot_candidate.append(candidate_row)
        boot_baseline_metrics = summarize_rows(
            boot_baseline, distance_field, prediction_field
        )
        boot_candidate_metrics = summarize_rows(
            boot_candidate, distance_field, prediction_field
        )
        for metric in PAIRED_METRICS:
            delta = boot_candidate_metrics[metric] - boot_baseline_metrics[metric]
            if math.isfinite(delta):
                samples[metric].append(delta)
    for metric, values in samples.items():
        low, high = np.quantile(values, [0.025, 0.975])
        result[f"delta_{metric}_ci_low"] = float(low)
        result[f"delta_{metric}_ci_high"] = float(high)
    return result


def key_paired_contrasts(
    progress_rows,
    policy_rows,
    replicates,
    rng,
):
    contrasts = []

    def add_checkpoint(name, baseline, candidate):
        contrasts.append(
            paired_contrast(
                name,
                "checkpoint",
                progress_rows,
                baseline,
                candidate,
                "actual_distance_mm",
                "predicted_direction",
                replicates,
                rng,
            )
        )

    def add_policy(name, baseline, candidate):
        contrasts.append(
            paired_contrast(
                name,
                "positive_stop_policy",
                policy_rows,
                baseline,
                candidate,
                "selected_distance_mm",
                "selected_direction",
                replicates,
                rng,
            )
        )

    add_checkpoint(
        "200mm_spiral_gp_vs_zigzag_gp",
        {"route": "zigzag_12", "method": "gp", "checkpoint": "200"},
        {"route": "spiral_overlap", "method": "gp", "checkpoint": "200"},
    )
    for route in ("zigzag_12", "spiral_overlap", "hybrid_perimeter_zigzag"):
        for checkpoint in ("200", "full"):
            add_checkpoint(
                f"{checkpoint}_{route}_gp_vs_direct",
                {"route": route, "method": "direct", "checkpoint": checkpoint},
                {"route": route, "method": "gp", "checkpoint": checkpoint},
            )
    for policy in ("balanced_stable2_min50", "strict_stable3_min100"):
        add_policy(
            f"{policy}_spiral_gp_vs_zigzag_gp",
            {"route": "zigzag_12", "method": "gp", "policy": policy},
            {"route": "spiral_overlap", "method": "gp", "policy": policy},
        )
        for route in ("zigzag_12", "spiral_overlap", "hybrid_perimeter_zigzag"):
            add_policy(
                f"{policy}_{route}_gp_vs_direct",
                {"route": route, "method": "direct", "policy": policy},
                {"route": route, "method": "gp", "policy": policy},
            )
    add_policy(
        "spiral_gp_strict_vs_balanced",
        {
            "route": "spiral_overlap",
            "method": "gp",
            "policy": "balanced_stable2_min50",
        },
        {
            "route": "spiral_overlap",
            "method": "gp",
            "policy": "strict_stable3_min100",
        },
    )
    return contrasts


def checkpoint_sort_value(row):
    checkpoint = row.get("checkpoint", "")
    try:
        return float(checkpoint)
    except ValueError:
        return float(row["mean_distance_mm"])


def pareto_frontier(rows):
    candidates = [
        row
        for row in rows
        if math.isfinite(float(row["mean_distance_mm"]))
        and math.isfinite(float(row["balanced_operational_accuracy"]))
    ]
    if not candidates:
        return []
    maximum_scans = max(int(row["n_scans"]) for row in candidates)
    candidates = [row for row in candidates if int(row["n_scans"]) == maximum_scans]
    frontier = []
    for row in candidates:
        distance = float(row["mean_distance_mm"])
        accuracy = float(row["balanced_operational_accuracy"])
        dominated = False
        for other in candidates:
            if other is row:
                continue
            other_distance = float(other["mean_distance_mm"])
            other_accuracy = float(other["balanced_operational_accuracy"])
            if (
                other_distance <= distance + 1e-12
                and other_accuracy >= accuracy - 1e-12
                and (
                    other_distance < distance - 1e-12
                    or other_accuracy > accuracy + 1e-12
                )
            ):
                dominated = True
                break
        if not dominated:
            selected = dict(row)
            selected["pareto_cohort_n_scans"] = maximum_scans
            frontier.append(selected)
    return sorted(
        frontier,
        key=lambda row: (
            float(row["mean_distance_mm"]),
            -float(row["balanced_operational_accuracy"]),
        ),
    )


def csv_ready(rows):
    cleaned = []
    for row in rows:
        cleaned.append(
            {
                key: ""
                if isinstance(value, (float, np.floating))
                and not math.isfinite(float(value))
                else value
                for key, value in row.items()
            }
        )
    return cleaned


def plot_checkpoint_tradeoff(rows, path):
    preferred = {
        "zigzag_12",
        "spiral_overlap",
        "hybrid_perimeter_zigzag",
    }
    selected = [
        row
        for row in rows
        if row["route"] in preferred and row["method"] in {"direct", "gp"}
    ]
    fig, ax = plt.subplots(figsize=(10, 6))
    route_colors = {
        "zigzag_12": "#1f77b4",
        "spiral_overlap": "#ff7f0e",
        "hybrid_perimeter_zigzag": "#2ca02c",
    }
    for route in sorted(preferred):
        for method in ("direct", "gp"):
            group = [
                row
                for row in selected
                if row["route"] == route and row["method"] == method
            ]
            group.sort(key=checkpoint_sort_value)
            if not group:
                continue
            x = np.asarray([float(row["mean_distance_mm"]) for row in group])
            y = np.asarray(
                [float(row["balanced_operational_accuracy"]) for row in group]
            )
            low = np.asarray(
                [
                    numeric(row, "balanced_operational_accuracy_ci_low")
                    for row in group
                ]
            )
            high = np.asarray(
                [
                    numeric(row, "balanced_operational_accuracy_ci_high")
                    for row in group
                ]
            )
            label = f"{route} / {method}"
            linestyle = "-" if method == "gp" else "--"
            ax.plot(
                x,
                y,
                marker="o",
                markersize=3.5,
                linewidth=1.6,
                linestyle=linestyle,
                color=route_colors[route],
                label=label,
            )
            if np.all(np.isfinite(low)) and np.all(np.isfinite(high)):
                ax.fill_between(x, low, high, color=route_colors[route], alpha=0.08)
    ax.set_xlabel("Mean continuous stage distance (mm)")
    ax.set_ylabel("Balanced operational accuracy")
    ax.set_ylim(0.0, 1.02)
    ax.grid(alpha=0.25)
    ax.legend(fontsize=8, ncol=2)
    ax.set_title("Hospital replay: route distance versus direction decision")
    fig.tight_layout()
    path.parent.mkdir(parents=True, exist_ok=True)
    fig.savefig(path, dpi=180)
    plt.close(fig)


def plot_policy_tradeoff(rows, frontier, path):
    fig, ax = plt.subplots(figsize=(9, 6))
    for method, marker, color in (
        ("direct", "o", "#4c78a8"),
        ("gp", "s", "#f58518"),
    ):
        group = [row for row in rows if row["method"] == method]
        ax.scatter(
            [float(row["mean_distance_mm"]) for row in group],
            [float(row["balanced_operational_accuracy"]) for row in group],
            alpha=0.45,
            s=28,
            marker=marker,
            color=color,
            label=method,
        )
    if frontier:
        ordered = sorted(frontier, key=lambda row: float(row["mean_distance_mm"]))
        ax.plot(
            [float(row["mean_distance_mm"]) for row in ordered],
            [float(row["balanced_operational_accuracy"]) for row in ordered],
            color="#d62728",
            linewidth=2.0,
            marker="D",
            markersize=5,
            label="Pareto frontier",
        )
    ax.set_xlabel("Mean selected stage distance (mm)")
    ax.set_ylabel("Balanced operational accuracy")
    ax.set_ylim(0.0, 1.02)
    ax.grid(alpha=0.25)
    ax.legend()
    ax.set_title("Positive-stop policy trade-off")
    fig.tight_layout()
    path.parent.mkdir(parents=True, exist_ok=True)
    fig.savefig(path, dpi=180)
    plt.close(fig)


def main():
    parser = argparse.ArgumentParser(
        description="Patient-bootstrap hospital route time/accuracy trade-off."
    )
    parser.add_argument(
        "--progress-csv",
        default=str(DEFAULT_ROUTE_RESULTS / "route_progress_per_scan.csv"),
    )
    parser.add_argument(
        "--policy-csv",
        default=str(DEFAULT_ROUTE_RESULTS / "positive_stop_policy_per_scan.csv"),
    )
    parser.add_argument("--output-dir", default=str(DEFAULT_OUTPUT))
    parser.add_argument("--bootstrap-replicates", type=int, default=2000)
    parser.add_argument("--seed", type=int, default=20260731)
    parser.add_argument("--default-direct-gap-points", type=int, default=5)
    args = parser.parse_args()

    output_dir = Path(args.output_dir).resolve()
    table_dir = output_dir / "tables"
    figure_dir = output_dir / "figures"
    table_dir.mkdir(parents=True, exist_ok=True)
    figure_dir.mkdir(parents=True, exist_ok=True)
    rng = np.random.default_rng(args.seed)

    progress_rows = [
        row
        for row in read_csv(args.progress_csv)
        if row.get("method") in {"direct", "gp"}
    ]
    policy_rows = [
        row
        for row in read_csv(args.policy_csv)
        if row.get("method") in {"direct", "gp"}
    ]
    if not progress_rows or not policy_rows:
        raise SystemExit("Route progress or policy input is empty.")

    checkpoint_summary = group_summary(
        progress_rows,
        ("route", "method", "checkpoint"),
        "actual_distance_mm",
        "predicted_direction",
        args.bootstrap_replicates,
        rng,
    )
    checkpoint_summary.sort(
        key=lambda row: (row["route"], row["method"], checkpoint_sort_value(row))
    )
    policy_summary = group_summary(
        policy_rows,
        ("route", "method", "policy"),
        "selected_distance_mm",
        "selected_direction",
        args.bootstrap_replicates,
        rng,
    )
    policy_parameters = {}
    for row in policy_rows:
        key = (row["route"], row["method"], row["policy"])
        policy_parameters.setdefault(
            key,
            {
                "stable_checkpoints": row.get("stable_checkpoints", ""),
                "minimum_distance_mm": row.get("minimum_distance_mm", ""),
                "minimum_peak_gap_probability": row.get(
                    "minimum_peak_gap_probability", ""
                ),
                "minimum_direct_top5_severity": row.get(
                    "minimum_direct_top5_severity", ""
                ),
                "minimum_direct_gap_points": row.get(
                    "minimum_direct_gap_points", ""
                )
                or args.default_direct_gap_points,
            },
        )
    for row in policy_summary:
        row.update(
            policy_parameters[(row["route"], row["method"], row["policy"])]
        )
    checkpoint_frontier = pareto_frontier(checkpoint_summary)
    policy_frontier = pareto_frontier(policy_summary)
    paired_contrasts = key_paired_contrasts(
        progress_rows,
        policy_rows,
        args.bootstrap_replicates,
        rng,
    )

    write_csv(
        table_dir / "checkpoint_time_accuracy_bootstrap.csv",
        csv_ready(checkpoint_summary),
    )
    write_csv(
        table_dir / "checkpoint_pareto_frontier.csv",
        csv_ready(checkpoint_frontier),
    )
    write_csv(
        table_dir / "policy_time_accuracy_bootstrap.csv",
        csv_ready(policy_summary),
    )
    write_csv(
        table_dir / "policy_pareto_frontier.csv",
        csv_ready(policy_frontier),
    )
    write_csv(
        table_dir / "paired_route_method_contrasts.csv",
        csv_ready(paired_contrasts),
    )
    plot_checkpoint_tradeoff(
        checkpoint_summary, figure_dir / "checkpoint_time_accuracy.png"
    )
    plot_policy_tradeoff(
        policy_summary, policy_frontier, figure_dir / "policy_pareto.png"
    )

    metadata = {
        "generated_utc": datetime.now(timezone.utc).isoformat(),
        "bootstrap_unit": "patient_id_with_scan_id_fallback",
        "bootstrap_replicates": args.bootstrap_replicates,
        "seed": args.seed,
        "methods": ["direct", "gp"],
        "balanced_operational_accuracy": (
            "mean(exact_action_direction_rate, no_action_specificity)"
        ),
        "reference": "complete measured rule-derived THz severity field",
        "route_source": "retrospective replay from complete hospital raster",
        "clinical_or_robot_ground_truth": False,
        "contains_per_scan_or_patient_identifiers": False,
        "progress_rows_read": len(progress_rows),
        "policy_rows_read": len(policy_rows),
    }
    (output_dir / "analysis_metadata.json").write_text(
        json.dumps(metadata, indent=2) + "\n"
    )
    print(json.dumps(metadata, indent=2))


if __name__ == "__main__":
    main()
