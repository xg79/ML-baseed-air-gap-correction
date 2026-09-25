#!/usr/bin/env python3
"""Predict full hospital severity fields from 4 mm outer-in observations.

This adds GP reconstruction to the direct outer-in baseline. The GP receives
only coordinates and measured severity values selected by the outer-in replay;
the remaining full-raster values are hidden until evaluation. Both the legacy
fixed kernel and a per-scan marginal-likelihood-optimized kernel are tested.
"""

import argparse
import csv
import json
import sys
from collections import defaultdict
from pathlib import Path

import matplotlib

matplotlib.use("Agg")
import matplotlib.pyplot as plt
from matplotlib.cm import ScalarMappable
from matplotlib.colors import Normalize
import numpy as np


PROJECT_ROOT = Path(__file__).resolve().parents[2]
SCRIPTS = Path(__file__).resolve().parent
if str(SCRIPTS) not in sys.path:
    sys.path.insert(0, str(SCRIPTS))

from compare_original_client_outer_in import (  # noqa: E402
    ROUTE_FULL,
    ROUTE_OUTER,
    accuracy_metrics,
    centroid_to_grid_label,
    read_csv,
    safe_divide,
    write_csv,
)
from gp_common import (  # noqa: E402
    fit_gp_predict,
    regression_metrics,
    severity_probability,
)
from plot_hospital_original_client_comparison import (  # noqa: E402
    draw_scan_label,
    original_largest_cluster,
)


DEFAULT_DIRECT_DIR = (
    PROJECT_ROOT
    / "hospital_airgap_gp"
    / "results"
    / "original_client_outer_in_4mm"
)
DEFAULT_OUTPUT_DIR = (
    PROJECT_ROOT
    / "hospital_airgap_gp"
    / "results"
    / "original_client_outer_in_4mm_gp"
)
METHOD_FIXED = "outer_gp_fixed"
METHOD_OPTIMIZED = "outer_gp_optimized"
METHODS = [ROUTE_FULL, ROUTE_OUTER, METHOD_FIXED, METHOD_OPTIMIZED]
METHOD_LABELS = {
    ROUTE_FULL: "Full 22-line",
    ROUTE_OUTER: "Outer direct",
    METHOD_FIXED: "Outer GP fixed",
    METHOD_OPTIMIZED: "Outer GP optimized",
}
BOOTSTRAP_METRICS = [
    "binary_accuracy",
    "balanced_accuracy",
    "gap_recall",
    "good_specificity",
    "exact_11class_accuracy",
    "localized_end_to_end_accuracy",
]


def parse_centroid(row, prefix):
    x = row.get(f"{prefix}_centroid_x_mm", "")
    y = row.get(f"{prefix}_centroid_y_mm", "")
    if x in {"", None} or y in {"", None}:
        return None
    return np.asarray([float(x), float(y)], dtype=np.float64)


def evenly_spaced_indices(indices, maximum):
    indices = np.asarray(indices, dtype=np.int64)
    if maximum is None or len(indices) <= maximum:
        return indices
    positions = np.rint(np.linspace(0, len(indices) - 1, maximum)).astype(int)
    return indices[positions]


def fit_one_gp(coords, severity, train_indices, optimize, maxiter):
    config = {
        "lengthscale_x": 0.20,
        "lengthscale_y": 0.20,
        "signal_std": 1.0,
        "noise_std": 0.08,
        "optimize_kernel": bool(optimize),
        "optimizer_maxiter": int(maxiter),
    }
    return fit_gp_predict(
        coords[train_indices], severity[train_indices], coords, config
    )


def predicted_descriptor(coords, mean, threshold):
    flags = np.asarray(mean) >= threshold
    centroid, cluster, eps = original_largest_cluster(coords, flags)
    return {
        "flags": flags,
        "centroid": centroid,
        "cluster": cluster,
        "eps": eps,
        "label": centroid_to_grid_label(centroid, coords),
    }


def bootstrap_accuracy(rows, subset, iterations, seed):
    patient_groups = defaultdict(list)
    for row in rows:
        patient_groups[row["patient_id"] or row["scan_id"]].append(row)
    patient_keys = sorted(patient_groups)
    rng = np.random.default_rng(seed)
    distributions = {
        method: {metric: [] for metric in BOOTSTRAP_METRICS}
        for method in METHODS
    }
    pair_definitions = [
        (ROUTE_OUTER, ROUTE_FULL),
        (METHOD_FIXED, ROUTE_OUTER),
        (METHOD_OPTIMIZED, ROUTE_OUTER),
        (METHOD_OPTIMIZED, METHOD_FIXED),
    ]
    differences = {
        (left, right, metric): []
        for left, right in pair_definitions
        for metric in BOOTSTRAP_METRICS
    }
    points = {method: accuracy_metrics(rows, method) for method in METHODS}
    for _ in range(iterations):
        sampled = rng.choice(patient_keys, size=len(patient_keys), replace=True)
        sample = []
        for patient in sampled:
            sample.extend(patient_groups[str(patient)])
        metrics = {method: accuracy_metrics(sample, method) for method in METHODS}
        for method in METHODS:
            for metric in BOOTSTRAP_METRICS:
                distributions[method][metric].append(metrics[method][metric])
        for left, right in pair_definitions:
            for metric in BOOTSTRAP_METRICS:
                differences[(left, right, metric)].append(
                    metrics[left][metric] - metrics[right][metric]
                )

    summaries = []
    for method in METHODS:
        output = {"subset": subset, "method": method, **points[method]}
        for metric in BOOTSTRAP_METRICS:
            values = np.asarray(distributions[method][metric], dtype=float)
            output[f"{metric}_ci_low"] = float(np.nanpercentile(values, 2.5))
            output[f"{metric}_ci_high"] = float(np.nanpercentile(values, 97.5))
        summaries.append(output)

    paired = []
    for left, right in pair_definitions:
        for metric in BOOTSTRAP_METRICS:
            values = np.asarray(differences[(left, right, metric)], dtype=float)
            paired.append(
                {
                    "subset": subset,
                    "left_method": left,
                    "right_method": right,
                    "metric": metric,
                    "left_minus_right": points[left][metric]
                    - points[right][metric],
                    "ci_low": float(np.nanpercentile(values, 2.5)),
                    "ci_high": float(np.nanpercentile(values, 97.5)),
                }
            )
    return summaries, paired


def summarize_reconstruction(rows, method):
    prefix = method

    def values(field):
        return np.asarray([float(row[f"{prefix}_{field}"]) for row in rows])

    optimized = [
        str(row[f"{prefix}_kernel_optimized"]).lower() in {"1", "true"}
        for row in rows
    ]
    return {
        "method": method,
        "n_scans": len(rows),
        "mean_heldout_mae": float(np.mean(values("heldout_mae"))),
        "mean_heldout_rmse": float(np.mean(values("heldout_rmse"))),
        "median_heldout_rmse": float(np.median(values("heldout_rmse"))),
        "mean_heldout_r2": float(np.mean(values("heldout_r2"))),
        "mean_heldout_nlpd": float(np.mean(values("heldout_nlpd"))),
        "mean_coverage_68": float(np.mean(values("heldout_coverage_68"))),
        "mean_coverage_95": float(np.mean(values("heldout_coverage_95"))),
        "mean_posterior_std": float(np.mean(values("mean_posterior_std"))),
        "grid_agreement_with_full": float(
            np.mean(values("grid_agreement_with_full"))
        ),
        "binary_agreement_with_full": float(
            np.mean(values("binary_agreement_with_full"))
        ),
        "centroid_pairs": int(
            np.sum([row[f"{prefix}_centroid_distance_to_full_mm"] != "" for row in rows])
        ),
        "median_centroid_distance_to_full_mm": float(
            np.median(
                [
                    float(row[f"{prefix}_centroid_distance_to_full_mm"])
                    for row in rows
                    if row[f"{prefix}_centroid_distance_to_full_mm"] != ""
                ]
            )
        ),
        "p95_centroid_distance_to_full_mm": float(
            np.percentile(
                [
                    float(row[f"{prefix}_centroid_distance_to_full_mm"])
                    for row in rows
                    if row[f"{prefix}_centroid_distance_to_full_mm"] != ""
                ],
                95,
            )
        ),
        "kernel_optimization_success_rate": float(np.mean(optimized)),
        "median_lengthscale_x": float(np.median(values("lengthscale_x"))),
        "median_lengthscale_y": float(np.median(values("lengthscale_y"))),
        "median_noise_std_normalized": float(np.median(values("noise_std_normalized"))),
    }


def mark_centroid(axis, centroid, color="cyan"):
    if centroid is not None:
        axis.scatter(
            centroid[0],
            centroid[1],
            marker="*",
            c=color,
            edgecolors="black",
            s=145,
            linewidths=0.7,
            zorder=7,
        )


def plot_scan(
    row,
    coords,
    severity,
    route_points,
    selected_indices,
    full_centroid,
    direct_centroid,
    fixed,
    fixed_descriptor,
    optimized,
    optimized_descriptor,
    threshold,
    output_path,
):
    figure, axes = plt.subplots(2, 3, figsize=(18, 11), constrained_layout=True)
    axes = axes.ravel()
    severity_norm = Normalize(vmin=0.0, vmax=4.0)
    bounds = (
        float(np.min(coords[:, 0])),
        float(np.max(coords[:, 0])),
        float(np.min(coords[:, 1])),
        float(np.max(coords[:, 1])),
    )

    axes[0].scatter(
        coords[:, 0], coords[:, 1], c=severity, cmap="magma", norm=severity_norm, s=7
    )
    mark_centroid(axes[0], full_centroid)
    axes[0].set_title("Complete measured severity\nfull 22-line reference")

    axes[1].scatter(coords[:, 0], coords[:, 1], c="0.86", s=4)
    axes[1].plot(route_points[:, 0], route_points[:, 1], c="#1f77b4", lw=0.8)
    axes[1].scatter(
        coords[selected_indices, 0],
        coords[selected_indices, 1],
        c=severity[selected_indices],
        cmap="magma",
        norm=severity_norm,
        s=10,
    )
    mark_centroid(axes[1], direct_centroid)
    axes[1].set_title("Observed outer-in severity\ndirect path-only centroid")

    axes[2].scatter(
        coords[:, 0], coords[:, 1], c=fixed.mean, cmap="magma", norm=severity_norm, s=7
    )
    mark_centroid(axes[2], fixed_descriptor["centroid"])
    axes[2].set_title("GP full-field mean\nfixed Matérn-5/2 kernel")

    axes[3].scatter(
        coords[:, 0], coords[:, 1], c=optimized.mean, cmap="magma", norm=severity_norm, s=7
    )
    mark_centroid(axes[3], optimized_descriptor["centroid"])
    axes[3].set_title("GP full-field mean\nouter-observation-optimized kernel")

    std_plot = axes[4].scatter(
        coords[:, 0], coords[:, 1], c=optimized.std, cmap="viridis", s=7
    )
    figure.colorbar(std_plot, ax=axes[4], label="Posterior std")
    axes[4].set_title("Optimized GP uncertainty")

    probability = severity_probability(optimized.mean, optimized.std, threshold)
    probability_plot = axes[5].scatter(
        coords[:, 0], coords[:, 1], c=probability, cmap="viridis", vmin=0, vmax=1, s=7
    )
    figure.colorbar(probability_plot, ax=axes[5], label=f"P(severity >= {threshold:g})")
    mark_centroid(axes[5], optimized_descriptor["centroid"], color="white")
    axes[5].set_title("Optimized GP gap probability")

    figure.colorbar(
        ScalarMappable(norm=severity_norm, cmap="magma"),
        ax=[axes[0], axes[1], axes[2], axes[3]],
        label="Combined severity",
        shrink=0.85,
    )
    label_row = dict(row)
    label_row["final_label_valid"] = "true" if str(row.get("label_valid")) == "1" else "false"
    label_row["final_label_11class"] = row.get("truth_label", "")
    for axis in axes:
        draw_scan_label(axis, label_row, bounds)
        axis.set_xlim(bounds[0], bounds[1])
        axis.set_ylim(bounds[2], bounds[3])
        axis.set_aspect("equal", adjustable="box")
        axis.set_xlabel("Stage x (mm)")
        axis.set_ylabel("Stage y (mm)")
    figure.suptitle(
        f"{row['scan_id']} | truth={row['truth_label'] or 'unresolved'} "
        f"[{row['label_source']}]\n"
        f"predictions: full={row[f'{ROUTE_FULL}_predicted_label']}, "
        f"direct={row[f'{ROUTE_OUTER}_predicted_label']}, "
        f"GP fixed={fixed_descriptor['label']}, "
        f"GP optimized={optimized_descriptor['label']}",
        fontsize=14,
    )
    output_path = Path(output_path)
    output_path.parent.mkdir(parents=True, exist_ok=True)
    figure.savefig(output_path, dpi=145, bbox_inches="tight")
    plt.close(figure)


def plot_overview(accuracy_rows, reconstruction_rows, output_path):
    accuracy = {(row["subset"], row["method"]): row for row in accuracy_rows}
    manual = {method: accuracy[("manual_only", method)] for method in METHODS}
    reconstruction = {row["method"]: row for row in reconstruction_rows}
    colors = ["#4c78a8", "#9c755f", "#f58518", "#54a24b"]
    figure, axes = plt.subplots(2, 2, figsize=(14, 10), constrained_layout=True)
    binary_axis, location_axis, reconstruction_axis, fidelity_axis = axes.ravel()
    positions = np.arange(len(METHODS))
    labels = [METHOD_LABELS[method] for method in METHODS]

    binary_axis.bar(
        positions - 0.18,
        [manual[m]["balanced_accuracy"] for m in METHODS],
        0.36,
        label="Balanced accuracy",
        color=colors,
        alpha=0.75,
    )
    binary_axis.bar(
        positions + 0.18,
        [manual[m]["good_specificity"] for m in METHODS],
        0.36,
        label="Good specificity",
        color=colors,
        hatch="//",
    )
    binary_axis.set_xticks(positions, labels, rotation=15, ha="right")
    binary_axis.set_ylim(0, 1.0)
    binary_axis.set_title("Manual-only binary performance")
    binary_axis.legend()

    location_axis.bar(
        positions,
        [manual[m]["localized_end_to_end_accuracy"] for m in METHODS],
        color=colors,
    )
    location_axis.set_xticks(positions, labels, rotation=15, ha="right")
    location_axis.set_ylim(0, 0.65)
    location_axis.set_title("Manual localized 3x3 position accuracy")

    gp_methods = [METHOD_FIXED, METHOD_OPTIMIZED]
    gp_positions = np.arange(2)
    reconstruction_axis.bar(
        gp_positions - 0.18,
        [reconstruction[m]["mean_heldout_rmse"] for m in gp_methods],
        0.36,
        label="Held-out RMSE",
    )
    reconstruction_axis.bar(
        gp_positions + 0.18,
        [reconstruction[m]["mean_coverage_95"] for m in gp_methods],
        0.36,
        label="95% interval coverage",
    )
    reconstruction_axis.set_xticks(gp_positions, ["GP fixed", "GP optimized"])
    reconstruction_axis.set_title("Full-field reconstruction and calibration")
    reconstruction_axis.legend()

    fidelity_axis.bar(
        gp_positions - 0.18,
        [reconstruction[m]["grid_agreement_with_full"] for m in gp_methods],
        0.36,
        label="3x3 output agreement",
    )
    fidelity_axis.bar(
        gp_positions + 0.18,
        [reconstruction[m]["binary_agreement_with_full"] for m in gp_methods],
        0.36,
        label="Binary agreement",
    )
    fidelity_axis.set_xticks(gp_positions, ["GP fixed", "GP optimized"])
    fidelity_axis.set_ylim(0, 1.0)
    fidelity_axis.set_title("Agreement with complete measured output")
    fidelity_axis.legend()
    figure.suptitle(
        "Outer-in 4 mm GP full-field prediction\n"
        f"{fixed['n_scans']} unique hospital scans; "
        f"manual-only operational evaluation n={manual[ROUTE_FULL]['n_scans']}",
        fontsize=15,
    )
    figure.savefig(output_path, dpi=160, bbox_inches="tight")
    plt.close(figure)


def pct(value):
    return f"{float(value):.1%}"


def accuracy_table_row(row):
    return (
        f"| `{row['method']}` | {pct(row['binary_accuracy'])} | "
        f"{pct(row['balanced_accuracy'])} | {pct(row['gap_recall'])} | "
        f"{pct(row['good_specificity'])} | {pct(row['exact_11class_accuracy'])} | "
        f"{pct(row['localized_end_to_end_accuracy'])} |"
    )


def write_reports(output_dir, accuracy_rows, paired_rows, reconstruction_rows, metadata):
    lookup = {(row["subset"], row["method"]): row for row in accuracy_rows}
    manual = {method: lookup[("manual_only", method)] for method in METHODS}
    valid = {method: lookup[("all_valid", method)] for method in METHODS}
    reconstruction = {row["method"]: row for row in reconstruction_rows}
    paired_lookup = {
        (row["subset"], row["left_method"], row["right_method"], row["metric"]): row
        for row in paired_rows
    }
    fixed_location_pair = paired_lookup[
        ("manual_only", METHOD_FIXED, ROUTE_OUTER, "localized_end_to_end_accuracy")
    ]
    optimized_location_pair = paired_lookup[
        ("manual_only", METHOD_OPTIMIZED, ROUTE_OUTER, "localized_end_to_end_accuracy")
    ]
    fixed = reconstruction[METHOD_FIXED]
    optimized = reconstruction[METHOD_OPTIMIZED]
    manual_rows = "\n".join(accuracy_table_row(manual[m]) for m in METHODS)
    valid_rows = "\n".join(accuracy_table_row(valid[m]) for m in METHODS)

    english = f"""# Outer-In GP Full-Field Prediction

## One-Minute Conclusion

This run adds the missing GP stage. The model receives only the 4 mm outer-in
observations and predicts severity at every coordinate of the complete
22-line raster. It does **not** require a separately interpolated surface: the
GP posterior is the reconstructed surface.

On the primary 79-scan manual-only subset, localized 3x3 position accuracy is
`{manual[ROUTE_OUTER]['localized_end_to_end_accuracy']:.1%}` for direct
path-only processing, `{manual[METHOD_FIXED]['localized_end_to_end_accuracy']:.1%}`
for fixed-kernel GP, and
`{manual[METHOD_OPTIMIZED]['localized_end_to_end_accuracy']:.1%}` for
observation-optimized GP. The paired 95% intervals for GP minus direct are
`[{float(fixed_location_pair['ci_low']):+.1%}, {float(fixed_location_pair['ci_high']):+.1%}]`
and
`[{float(optimized_location_pair['ci_low']):+.1%}, {float(optimized_location_pair['ci_high']):+.1%}]`.
Binary accuracy does not improve: direct is
`{manual[ROUTE_OUTER]['binary_accuracy']:.1%}`, fixed GP is
`{manual[METHOD_FIXED]['binary_accuracy']:.1%}`, and optimized GP is
`{manual[METHOD_OPTIMIZED]['binary_accuracy']:.1%}`. The present benefit is
therefore localization, not reliable gap-versus-good-contact detection.

Full-field held-out RMSE is `{fixed['mean_heldout_rmse']:.3f}` for the fixed
kernel and `{optimized['mean_heldout_rmse']:.3f}` for the optimized kernel.
Their empirical 95% interval coverages are `{fixed['mean_coverage_95']:.1%}`
and `{optimized['mean_coverage_95']:.1%}` respectively. Kernel optimization
succeeded on `{optimized['kernel_optimization_success_rate']:.1%}` of scans.

## What Was Fitted

- Input per scan: every real severity observation selected by the outer-in replay
- Query locations: all complete 22-line measured coordinates
- Target: `severity = max(-log amplitude RMSE, -log phase RMSE)`
- Air threshold: `severity >= {metadata['severity_threshold']:.1f}`, equivalent to the original `-1.5` rule
- Kernel: anisotropic Matérn-5/2
- Fixed kernel: `lx=ly=0.20`, normalized noise `0.08`
- Optimized kernel: marginal likelihood using outer observations only
- Training scope: per-scan fitting; this is not yet a patient-split, globally trained deployment kernel
- Hidden full-raster values: evaluation only, never used for fitting
- Excised ROI: `0`

The optimized median parameters are `lx={optimized['median_lengthscale_x']:.3f}`,
`ly={optimized['median_lengthscale_y']:.3f}`, and normalized noise
`{optimized['median_noise_std_normalized']:.3f}`.

## Manual-Only Operational Accuracy

| Method | Binary accuracy | Balanced accuracy | Gap recall | Good specificity | Exact 11-class | Localized gap cell |
|---|---:|---:|---:|---:|---:|---:|
{manual_rows}

## All Valid Labels (Secondary)

This includes accepted pseudo labels and is not independent manual truth.

| Method | Binary accuracy | Balanced accuracy | Gap recall | Good specificity | Exact 11-class | Localized gap cell |
|---|---:|---:|---:|---:|---:|---:|
{valid_rows}

## Reconstruction Against Hidden Full Raster

| GP | Mean RMSE | Mean MAE | Mean R2 | 68% coverage | 95% coverage | Grid agreement | Median centroid error |
|---|---:|---:|---:|---:|---:|---:|---:|
| Fixed | {fixed['mean_heldout_rmse']:.3f} | {fixed['mean_heldout_mae']:.3f} | {fixed['mean_heldout_r2']:.3f} | {fixed['mean_coverage_68']:.1%} | {fixed['mean_coverage_95']:.1%} | {fixed['grid_agreement_with_full']:.1%} | {fixed['median_centroid_distance_to_full_mm']:.2f} mm |
| Optimized | {optimized['mean_heldout_rmse']:.3f} | {optimized['mean_heldout_mae']:.3f} | {optimized['mean_heldout_r2']:.3f} | {optimized['mean_coverage_68']:.1%} | {optimized['mean_coverage_95']:.1%} | {optimized['grid_agreement_with_full']:.1%} | {optimized['median_centroid_distance_to_full_mm']:.2f} mm |

## Interpretation Boundary

This is still retrospective: hospital scans physically followed the 22-line
zig-zag, and outer-in observations are nearest measured waveform proxies. GP
cannot infer an isolated hidden gap when the route supplies no correlated
evidence nearby. Manual labels are scan-level classes, not registered pixel
masks or exact centroids. Real outer-in acquisition remains necessary before
claiming robot performance or time savings.

## Outputs

- `gp_accuracy_overview.png`: aggregate operational and reconstruction results
- `figures/<date>/<patient>/`: six-panel prediction figures
- `gp_outputs/`: posterior mean, std, probability, observations, and fitted kernel
- `per_scan_gp_results.csv`: per-scan reconstruction and output metrics
- `accuracy_summary.csv`: manual/all-valid accuracy with patient bootstrap CIs
- `paired_method_differences.csv`: paired method differences
- `reconstruction_summary.csv`: hidden-raster reconstruction summary
"""

    chinese = f"""# Outer-In GP 完整场预测

## 一眼结论

这次补上了上一轮缺少的 GP：模型只读取 4 mm outer-in 路径上的观测，然后在
完整 22-line raster 的所有坐标预测 severity。它不需要先用别的方法插值出
surface，**GP posterior 本身就是重建出的 2D surface**。

在主要的 79 个 manual-only 扫描上，局部九宫格位置准确率分别为：direct
path-only `{manual[ROUTE_OUTER]['localized_end_to_end_accuracy']:.1%}`、fixed
kernel GP `{manual[METHOD_FIXED]['localized_end_to_end_accuracy']:.1%}`、
outer-observation optimized GP
`{manual[METHOD_OPTIMIZED]['localized_end_to_end_accuracy']:.1%}`。GP 相对 direct
的配对 95% 区间分别是
`[{float(fixed_location_pair['ci_low']):+.1%}, {float(fixed_location_pair['ci_high']):+.1%}]`
和
`[{float(optimized_location_pair['ci_low']):+.1%}, {float(optimized_location_pair['ci_high']):+.1%}]`。
二分类准确率没有提高：direct 为
`{manual[ROUTE_OUTER]['binary_accuracy']:.1%}`，fixed GP 为
`{manual[METHOD_FIXED]['binary_accuracy']:.1%}`，optimized GP 为
`{manual[METHOD_OPTIMIZED]['binary_accuracy']:.1%}`。因此目前 GP 的收益是位置重建，
不是可靠地区分 air gap 与 good contact。

在真正隐藏的 full-raster 点上，fixed GP 平均 RMSE 为
`{fixed['mean_heldout_rmse']:.3f}`，optimized GP 为
`{optimized['mean_heldout_rmse']:.3f}`；两者 95% uncertainty interval 的实际
覆盖率分别为 `{fixed['mean_coverage_95']:.1%}` 和
`{optimized['mean_coverage_95']:.1%}`。Kernel optimization 在
`{optimized['kernel_optimization_success_rate']:.1%}` 的扫描上成功结束。

## GP 学了什么

- 每个扫描的输入：outer-in 路径选择到的全部真实 `(x, y, severity)`
- 输出位置：完整 22-line 的全部坐标
- Target：`severity = max(-log amplitude RMSE, -log phase RMSE)`
- Air threshold：`severity >= {metadata['severity_threshold']:.1f}`，对应 original `-1.5`
- Kernel：anisotropic Matérn-5/2
- Fixed baseline：`lx=ly=0.20`、normalized noise `0.08`
- Optimized GP：只用当前 outer 路径观测最大化 marginal likelihood
- 训练范围：每个扫描单独拟合；这还不是 patient-split 的全局部署 kernel
- 隐藏的 full-raster severity：只用于测试，未参与拟合
- Excised ROI：`0`

优化后参数中位数为 `lx={optimized['median_lengthscale_x']:.3f}`、
`ly={optimized['median_lengthscale_y']:.3f}`、normalized noise
`{optimized['median_noise_std_normalized']:.3f}`。

## Manual-Only 操作准确度

| 方法 | Binary accuracy | Balanced accuracy | Gap recall | Good specificity | Exact 11-class | 局部 gap 位置 |
|---|---:|---:|---:|---:|---:|---:|
{manual_rows}

## All Valid Labels（次要结果）

这里包含 accepted pseudo label，不是独立人工 truth。

| 方法 | Binary accuracy | Balanced accuracy | Gap recall | Good specificity | Exact 11-class | 局部 gap 位置 |
|---|---:|---:|---:|---:|---:|---:|
{valid_rows}

## 对隐藏完整 Raster 的重建

| GP | Mean RMSE | Mean MAE | Mean R2 | 68% coverage | 95% coverage | Grid agreement | Centroid error 中位数 |
|---|---:|---:|---:|---:|---:|---:|---:|
| Fixed | {fixed['mean_heldout_rmse']:.3f} | {fixed['mean_heldout_mae']:.3f} | {fixed['mean_heldout_r2']:.3f} | {fixed['mean_coverage_68']:.1%} | {fixed['mean_coverage_95']:.1%} | {fixed['grid_agreement_with_full']:.1%} | {fixed['median_centroid_distance_to_full_mm']:.2f} mm |
| Optimized | {optimized['mean_heldout_rmse']:.3f} | {optimized['mean_heldout_mae']:.3f} | {optimized['mean_heldout_r2']:.3f} | {optimized['mean_coverage_68']:.1%} | {optimized['mean_coverage_95']:.1%} | {optimized['grid_agreement_with_full']:.1%} | {optimized['median_centroid_distance_to_full_mm']:.2f} mm |

## 解释边界

这仍然是 retrospective replay：医院实际走的是 22-line zig-zag，outer-in
观测来自最近真实 waveform 的代理。如果路线附近完全没有证据，GP 无法可靠
猜出一个孤立隐藏 gap。人工标签也是 scan-level class，不是配准的逐像素 mask
或精确 centroid。正式声称机器人准确率和时间收益前，仍需真实采集 outer-in。

## 输出

- `gp_accuracy_overview.png`：汇总准确度与重建结果
- `figures/<date>/<patient>/`：六面板逐扫描图
- `gp_outputs/`：posterior mean/std/probability、观测和 kernel 参数
- `per_scan_gp_results.csv`：逐扫描结果
- `accuracy_summary.csv`：patient-bootstrap 准确率
- `paired_method_differences.csv`：方法间配对差值
- `reconstruction_summary.csv`：隐藏 raster 重建汇总
"""
    output_dir = Path(output_dir)
    (output_dir / "README.md").write_text(english)
    (output_dir / "README_ZH.md").write_text(chinese)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--direct-dir", default=str(DEFAULT_DIRECT_DIR))
    parser.add_argument("--output-dir", default=str(DEFAULT_OUTPUT_DIR))
    parser.add_argument("--severity-threshold", type=float, default=1.5)
    parser.add_argument("--max-observations", type=int)
    parser.add_argument("--optimizer-maxiter", type=int, default=40)
    parser.add_argument("--bootstrap-iterations", type=int, default=2000)
    parser.add_argument("--bootstrap-seed", type=int, default=20260804)
    parser.add_argument("--max-scans", type=int)
    parser.add_argument("--no-figures", action="store_true")
    args = parser.parse_args()

    direct_dir = Path(args.direct_dir).resolve()
    output_dir = Path(args.output_dir).resolve()
    gp_output_dir = output_dir / "gp_outputs"
    figure_dir = output_dir / "figures"
    gp_output_dir.mkdir(parents=True, exist_ok=True)
    figure_dir.mkdir(parents=True, exist_ok=True)
    direct_rows = read_csv(direct_dir / "per_scan_results.csv")
    if args.max_scans is not None:
        direct_rows = direct_rows[: max(0, args.max_scans)]

    output_rows = []
    for index, direct_row in enumerate(direct_rows, start=1):
        with np.load(direct_row["source_map"]) as data:
            coords = np.asarray(data["coords"], dtype=np.float64)
            severity = np.asarray(data["severity"], dtype=np.float64)
        with np.load(direct_row["replay_path"]) as replay:
            selected = np.asarray(replay["selected_measured_indices"], dtype=np.int64)
            route_points = np.asarray(replay["planned_route_points"], dtype=np.float64)
        train_indices = evenly_spaced_indices(selected, args.max_observations)
        heldout = np.setdiff1d(np.arange(len(coords)), selected, assume_unique=False)

        fixed = fit_one_gp(
            coords, severity, train_indices, optimize=False, maxiter=args.optimizer_maxiter
        )
        optimized = fit_one_gp(
            coords, severity, train_indices, optimize=True, maxiter=args.optimizer_maxiter
        )
        fixed_descriptor = predicted_descriptor(
            coords, fixed.mean, args.severity_threshold
        )
        optimized_descriptor = predicted_descriptor(
            coords, optimized.mean, args.severity_threshold
        )
        fixed_metrics = regression_metrics(
            severity[heldout], fixed.mean[heldout], fixed.std[heldout]
        )
        optimized_metrics = regression_metrics(
            severity[heldout], optimized.mean[heldout], optimized.std[heldout]
        )
        full_centroid = parse_centroid(direct_row, "full")
        direct_centroid = parse_centroid(direct_row, "outer")
        output_row = dict(direct_row)

        for method, fit, descriptor, metrics in (
            (METHOD_FIXED, fixed, fixed_descriptor, fixed_metrics),
            (METHOD_OPTIMIZED, optimized, optimized_descriptor, optimized_metrics),
        ):
            centroid = descriptor["centroid"]
            centroid_distance = (
                ""
                if centroid is None or full_centroid is None
                else float(np.linalg.norm(centroid - full_centroid))
            )
            output_row.update(
                {
                    f"{method}_predicted_label": descriptor["label"],
                    f"{method}_air_points": int(np.sum(descriptor["flags"])),
                    f"{method}_air_fraction": float(np.mean(descriptor["flags"])),
                    f"{method}_cluster_points": len(descriptor["cluster"]),
                    f"{method}_centroid_x_mm": "" if centroid is None else float(centroid[0]),
                    f"{method}_centroid_y_mm": "" if centroid is None else float(centroid[1]),
                    f"{method}_centroid_distance_to_full_mm": centroid_distance,
                    f"{method}_binary_agreement_with_full": int(
                        (descriptor["label"] == "good_contact")
                        == (direct_row[f"{ROUTE_FULL}_predicted_label"] == "good_contact")
                    ),
                    f"{method}_grid_agreement_with_full": int(
                        descriptor["label"]
                        == direct_row[f"{ROUTE_FULL}_predicted_label"]
                    ),
                    f"{method}_heldout_mae": metrics["mae"],
                    f"{method}_heldout_rmse": metrics["rmse"],
                    f"{method}_heldout_r2": metrics["r2"],
                    f"{method}_heldout_nlpd": metrics["nlpd"],
                    f"{method}_heldout_coverage_68": metrics["coverage_68"],
                    f"{method}_heldout_coverage_95": metrics["coverage_95"],
                    f"{method}_mean_posterior_std": metrics["mean_posterior_std"],
                    f"{method}_kernel_optimized": int(fit.parameters["optimized"]),
                    f"{method}_lengthscale_x": fit.parameters["lengthscale_x"],
                    f"{method}_lengthscale_y": fit.parameters["lengthscale_y"],
                    f"{method}_signal_std_normalized": fit.parameters["signal_std_normalized"],
                    f"{method}_noise_std_normalized": fit.parameters["noise_std_normalized"],
                    f"{method}_kernel_parameters": json.dumps(fit.parameters),
                }
            )

        gp_path = gp_output_dir / f"{direct_row['scan_id']}__outer_gp.npz"
        np.savez_compressed(
            gp_path,
            coords=coords.astype(np.float32),
            full_measured_severity=severity.astype(np.float32),
            outer_selected_indices=selected,
            gp_train_indices=train_indices,
            gp_train_coords=coords[train_indices].astype(np.float32),
            gp_train_severity=severity[train_indices].astype(np.float32),
            heldout_indices=heldout,
            fixed_mean=fixed.mean.astype(np.float32),
            fixed_std=fixed.std.astype(np.float32),
            fixed_probability=severity_probability(
                fixed.mean, fixed.std, args.severity_threshold
            ).astype(np.float32),
            fixed_kernel_parameters=np.asarray(json.dumps(fixed.parameters)),
            optimized_mean=optimized.mean.astype(np.float32),
            optimized_std=optimized.std.astype(np.float32),
            optimized_probability=severity_probability(
                optimized.mean, optimized.std, args.severity_threshold
            ).astype(np.float32),
            optimized_kernel_parameters=np.asarray(json.dumps(optimized.parameters)),
            severity_threshold=np.float32(args.severity_threshold),
            source_map=np.asarray(direct_row["source_map"]),
            source_replay=np.asarray(direct_row["replay_path"]),
        )
        output_row["gp_output_path"] = str(gp_path)
        figure_path = (
            figure_dir
            / direct_row["date_folder"]
            / direct_row["patient_id"]
            / f"{direct_row['scan_id']}__outer_gp.png"
        )
        if not args.no_figures:
            plot_scan(
                output_row,
                coords,
                severity,
                route_points,
                selected,
                full_centroid,
                direct_centroid,
                fixed,
                fixed_descriptor,
                optimized,
                optimized_descriptor,
                args.severity_threshold,
                figure_path,
            )
        output_row["gp_figure_path"] = "" if args.no_figures else str(figure_path)
        output_row["gp_train_observations"] = len(train_indices)
        output_row["gp_hidden_evaluation_points"] = len(heldout)
        output_rows.append(output_row)
        if index % 10 == 0 or index == len(direct_rows):
            print(f"[{index}/{len(direct_rows)}] outer GP predictions complete")

    manual_rows = [row for row in output_rows if row["label_source"] == "manual"]
    valid_rows = [row for row in output_rows if row["label_valid"] == "1"]
    accuracy_rows = []
    paired_rows = []
    for offset, (subset, rows) in enumerate(
        (("manual_only", manual_rows), ("all_valid", valid_rows))
    ):
        summaries, paired = bootstrap_accuracy(
            rows,
            subset,
            args.bootstrap_iterations,
            args.bootstrap_seed + offset,
        )
        accuracy_rows.extend(summaries)
        paired_rows.extend(paired)
    reconstruction_rows = [
        summarize_reconstruction(output_rows, METHOD_FIXED),
        summarize_reconstruction(output_rows, METHOD_OPTIMIZED),
    ]
    metadata = {
        "scan_count": len(output_rows),
        "manual_count": len(manual_rows),
        "valid_count": len(valid_rows),
        "severity_threshold": args.severity_threshold,
        "kernel": "anisotropic_matern_5_2",
        "fixed_kernel": {
            "lengthscale_x": 0.20,
            "lengthscale_y": 0.20,
            "signal_std": 1.0,
            "noise_std": 0.08,
        },
        "optimized_kernel_source": "per-scan outer observations only",
        "globally_trained_patient_split_kernel": False,
        "optimizer_maxiter": args.optimizer_maxiter,
        "max_observations": args.max_observations,
        "surface_input": False,
        "gp_posterior_is_surface_prediction": True,
        "hidden_full_values_used_for_fit": False,
        "excised_roi_included": 0,
    }
    write_csv(output_dir / "per_scan_gp_results.csv", output_rows)
    write_csv(output_dir / "accuracy_summary.csv", accuracy_rows)
    write_csv(output_dir / "paired_method_differences.csv", paired_rows)
    write_csv(output_dir / "reconstruction_summary.csv", reconstruction_rows)
    (output_dir / "run_metadata.json").write_text(json.dumps(metadata, indent=2) + "\n")
    plot_overview(
        accuracy_rows,
        reconstruction_rows,
        output_dir / "gp_accuracy_overview.png",
    )
    write_reports(
        output_dir, accuracy_rows, paired_rows, reconstruction_rows, metadata
    )
    print(f"Results written to {output_dir}")


if __name__ == "__main__":
    main()
