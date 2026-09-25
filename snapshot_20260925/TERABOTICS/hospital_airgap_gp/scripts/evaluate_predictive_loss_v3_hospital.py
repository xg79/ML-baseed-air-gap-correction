#!/usr/bin/env python3
"""Replay the frozen predictive-loss v3 model on held-out hospital scans.

The v3 amplitude/phase kernels and the -1.5 decision threshold are frozen from
the compliant-bed development data.  Historical hospital scans followed a
22-line zig-zag, so the deployed 4 mm-inset outer-in route is reproduced by
snapping its samples to the nearest measured waveform within one THz spot
radius.  Only those snapped amplitude/phase observations enter the GP; the
remaining raster is used solely for retrospective evaluation.
"""

from __future__ import annotations

import argparse
import csv
import json
import math
from collections import defaultdict
from pathlib import Path
import sys

import matplotlib

matplotlib.use("Agg")
import matplotlib.pyplot as plt
from matplotlib.colors import BoundaryNorm, ListedColormap
import numpy as np
from scipy.spatial import cKDTree


PROJECT_ROOT = Path(__file__).resolve().parents[2]
SCRIPT_DIR = Path(__file__).resolve().parent
LIVE_DIR = (
    PROJECT_ROOT
    / "hospital_airgap_gp"
    / "force_prior_replay_table_scan2"
    / "live_client"
)
for import_dir in (SCRIPT_DIR, LIVE_DIR):
    if str(import_dir) not in sys.path:
        sys.path.insert(0, str(import_dir))

from amplitude_phase_model import (  # noqa: E402
    AmplitudePhaseModelConfig,
    ForcePriorResult,
    OnlineAmplitudePhaseGP,
    constant_mean,
    largest_cluster,
)
from compare_original_client_outer_in import (  # noqa: E402
    centroid_to_grid_label,
    rectangular_spiral_vertices,
    sample_polyline,
    select_unique_22_line_scans,
    snap_route_to_measured_points,
)
from plot_hospital_original_client_comparison import (  # noqa: E402
    original_largest_cluster,
)


DEFAULT_INPUT_DIR = (
    PROJECT_ROOT
    / "hospital_airgap_gp"
    / "results"
    / "hospital_original_client_comparison"
)
DEFAULT_ARTIFACT = (
    PROJECT_ROOT
    / "hospital_airgap_gp"
    / "results"
    / "four_direction_predictive_loss_gp_v3"
    / "amplitude_phase_predictive_loss_v3_candidate.json"
)
DEFAULT_OUTPUT_DIR = (
    PROJECT_ROOT
    / "hospital_airgap_gp"
    / "results"
    / "predictive_loss_v3_hospital_replay"
)
METHODS = ("dense_threshold", "v3_operational")
METRICS = (
    "binary_accuracy",
    "balanced_accuracy",
    "gap_recall",
    "good_specificity",
    "exact_11class_accuracy",
    "localized_end_to_end_accuracy",
)


def write_csv(path: Path, rows: list[dict], fieldnames=None) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    if fieldnames is None:
        fieldnames = list(rows[0]) if rows else []
    with path.open("w", newline="") as stream:
        writer = csv.DictWriter(stream, fieldnames=fieldnames)
        writer.writeheader()
        writer.writerows(rows)


def finite_float(value, default=float("nan")) -> float:
    try:
        result = float(value)
    except (TypeError, ValueError):
        return default
    return result if np.isfinite(result) else default


def fallback_force_prior(model: AmplitudePhaseModelConfig) -> ForcePriorResult:
    return ForcePriorResult(
        active=False,
        status="THZ-ONLY FALLBACK",
        reason="historical hospital replay has no synchronized force transient",
        amplitude_mean=constant_mean(model.amplitude.target_mean),
        phase_mean=constant_mean(model.phase.target_mean),
        contact=None,
        sample_count=0,
        topic="",
        frame_id="",
    )


def inset_bounds(bounds, inset_mm: float):
    xmin, xmax, ymin, ymax = bounds
    result = (
        xmin + inset_mm,
        xmax - inset_mm,
        ymin + inset_mm,
        ymax - inset_mm,
    )
    if result[0] >= result[1] or result[2] >= result[3]:
        raise ValueError("route inset removes the hospital scan field")
    return result


def mask_scores(reference: np.ndarray, prediction: np.ndarray) -> dict:
    reference = np.asarray(reference, dtype=bool)
    prediction = np.asarray(prediction, dtype=bool)
    tp = int(np.sum(reference & prediction))
    fp = int(np.sum(~reference & prediction))
    fn = int(np.sum(reference & ~prediction))
    precision = tp / (tp + fp) if tp + fp else 1.0
    recall = tp / (tp + fn) if tp + fn else 1.0
    f1 = (
        2.0 * precision * recall / (precision + recall)
        if precision + recall
        else 0.0
    )
    union = int(np.sum(reference | prediction))
    return {
        "mask_precision": precision,
        "mask_recall": recall,
        "mask_f1": f1,
        "mask_iou": tp / union if union else 1.0,
    }


def predicted_label(prediction, coords: np.ndarray) -> str:
    if prediction.direction == "good_contact":
        return "good_contact"
    if prediction.direction == "global":
        return "global_gap"
    return centroid_to_grid_label(prediction.centroid, coords)


def safe_divide(numerator: float, denominator: float) -> float:
    return float(numerator / denominator) if denominator else float("nan")


def classification_metrics(rows: list[dict], method: str) -> dict:
    truth_gap = np.asarray(
        [row["truth_label"] != "good_contact" for row in rows], dtype=bool
    )
    predicted_gap = np.asarray(
        [row[f"{method}_predicted_label"] != "good_contact" for row in rows],
        dtype=bool,
    )
    tp = int(np.sum(truth_gap & predicted_gap))
    tn = int(np.sum(~truth_gap & ~predicted_gap))
    fp = int(np.sum(~truth_gap & predicted_gap))
    fn = int(np.sum(truth_gap & ~predicted_gap))
    recall = safe_divide(tp, tp + fn)
    specificity = safe_divide(tn, tn + fp)
    localized = [
        row
        for row in rows
        if row["truth_label"] not in {"good_contact", "global_gap"}
    ]
    return {
        "n_scans": len(rows),
        "true_gap_scans": int(np.sum(truth_gap)),
        "true_good_scans": int(np.sum(~truth_gap)),
        "true_positive": tp,
        "true_negative": tn,
        "false_positive": fp,
        "false_negative": fn,
        "binary_accuracy": safe_divide(tp + tn, len(rows)),
        "balanced_accuracy": float(np.nanmean([recall, specificity])),
        "gap_recall": recall,
        "good_specificity": specificity,
        "gap_precision": safe_divide(tp, tp + fp),
        "exact_11class_accuracy": safe_divide(
            sum(
                row[f"{method}_predicted_label"] == row["truth_label"]
                for row in rows
            ),
            len(rows),
        ),
        "localized_end_to_end_accuracy": safe_divide(
            sum(
                row[f"{method}_predicted_label"] == row["truth_label"]
                for row in localized
            ),
            len(localized),
        ),
    }


def bootstrap_classification(
    rows: list[dict], iterations: int, seed: int
) -> tuple[list[dict], list[dict]]:
    groups = defaultdict(list)
    for row in rows:
        groups[row["patient_id"] or row["scan_id"]].append(row)
    keys = sorted(groups)
    rng = np.random.default_rng(seed)
    distributions = {
        method: {metric: [] for metric in METRICS} for method in METHODS
    }
    differences = {metric: [] for metric in METRICS}
    for _ in range(iterations):
        sample = []
        for key in rng.choice(keys, size=len(keys), replace=True):
            sample.extend(groups[str(key)])
        metrics = {
            method: classification_metrics(sample, method) for method in METHODS
        }
        for method in METHODS:
            for metric in METRICS:
                distributions[method][metric].append(metrics[method][metric])
        for metric in METRICS:
            differences[metric].append(
                metrics["v3_operational"][metric]
                - metrics["dense_threshold"][metric]
            )

    summary_rows = []
    point = {
        method: classification_metrics(rows, method) for method in METHODS
    }
    for method in METHODS:
        for metric in METRICS:
            values = np.asarray(distributions[method][metric], dtype=np.float64)
            summary_rows.append(
                {
                    "method": method,
                    "metric": metric,
                    "value": point[method][metric],
                    "ci95_low": float(np.nanpercentile(values, 2.5)),
                    "ci95_high": float(np.nanpercentile(values, 97.5)),
                }
            )
    difference_rows = []
    for metric in METRICS:
        values = np.asarray(differences[metric], dtype=np.float64)
        difference_rows.append(
            {
                "comparison": "v3_operational_minus_dense_threshold",
                "metric": metric,
                "difference": point["v3_operational"][metric]
                - point["dense_threshold"][metric],
                "ci95_low": float(np.nanpercentile(values, 2.5)),
                "ci95_high": float(np.nanpercentile(values, 97.5)),
            }
        )
    return summary_rows, difference_rows


def aggregate_reconstruction(rows: list[dict]) -> dict:
    numeric = {
        key: np.asarray([finite_float(row[key]) for row in rows], dtype=np.float64)
        for key in (
            "amplitude_offroute_normalized_rmse",
            "phase_offroute_normalized_rmse",
            "amplitude_offroute_interval_coverage",
            "phase_offroute_interval_coverage",
            "offroute_mask_f1",
            "offroute_mask_iou",
            "reconstruction_centroid_error_mm",
            "operational_centroid_error_mm",
            "covered_query_fraction",
            "covered_uncertainty_fraction",
            "mean_snap_distance_mm",
            "max_snap_distance_mm",
        )
    }
    output = {"scan_count": len(rows)}
    for key, values in numeric.items():
        finite = values[np.isfinite(values)]
        output[f"mean_{key}"] = float(np.mean(finite)) if len(finite) else None
        output[f"median_{key}"] = (
            float(np.median(finite)) if len(finite) else None
        )
        output[f"n_{key}"] = int(len(finite))
    return output


def plot_summary(rows: list[dict], manual_rows: list[dict], output_path: Path) -> None:
    figure, axes = plt.subplots(2, 2, figsize=(10.5, 8.0), constrained_layout=True)
    methods = ["dense_threshold", "v3_operational"]
    labels = ["Dense threshold", "Frozen v3 route"]
    metrics = [classification_metrics(manual_rows, method) for method in methods]
    metric_names = ("binary_accuracy", "gap_recall", "good_specificity")
    x = np.arange(len(metric_names))
    width = 0.36
    for index, (label, values) in enumerate(zip(labels, metrics)):
        axes[0, 0].bar(
            x + (index - 0.5) * width,
            [values[name] for name in metric_names],
            width,
            label=label,
        )
    axes[0, 0].set_xticks(x, ["Accuracy", "Gap recall", "Good specificity"])
    axes[0, 0].set_ylim(0.0, 1.0)
    axes[0, 0].set_ylabel("Manual-label agreement")
    axes[0, 0].legend(fontsize=8)

    axes[0, 1].boxplot(
        [
            [finite_float(row["amplitude_offroute_normalized_rmse"]) for row in rows],
            [finite_float(row["phase_offroute_normalized_rmse"]) for row in rows],
        ],
        tick_labels=["Amplitude", "Phase"],
        showfliers=False,
    )
    axes[0, 1].set_ylabel("Off-route normalized RMSE")

    axes[1, 0].boxplot(
        [
            [finite_float(row["offroute_mask_f1"]) for row in rows],
            [finite_float(row["covered_uncertainty_fraction"]) for row in rows],
        ],
        tick_labels=["Mean-mask F1", "Covered uncertainty"],
        showfliers=False,
    )
    axes[1, 0].set_ylim(0.0, 1.0)

    counts = defaultdict(int)
    for row in manual_rows:
        truth_gap = row["truth_label"] != "good_contact"
        predicted_gap = row["v3_operational_predicted_label"] != "good_contact"
        if truth_gap and predicted_gap:
            counts["TP"] += 1
        elif not truth_gap and not predicted_gap:
            counts["TN"] += 1
        elif not truth_gap and predicted_gap:
            counts["FP"] += 1
        else:
            counts["FN"] += 1
    keys = ["TP", "TN", "FP", "FN"]
    colours = ["#2b8cbe", "#7bccc4", "#fdae61", "#d7191c"]
    axes[1, 1].bar(keys, [counts[key] for key in keys], color=colours)
    axes[1, 1].set_ylabel("Manual-only scan count")
    axes[1, 1].set_title("Frozen v3 operational decision")
    for axis in axes.ravel():
        axis.grid(axis="y", alpha=0.2)
    figure.suptitle(
        "Predictive-loss v3 held-out hospital replay\n"
        "retrospective route proxies; no hospital fitting"
    )
    figure.savefig(output_path, dpi=180, bbox_inches="tight")
    plt.close(figure)


def representative_rows(rows: list[dict]) -> list[dict]:
    categories = (
        (
            "correct good",
            lambda row: row["truth_label"] == "good_contact"
            and row["v3_operational_predicted_label"] == "good_contact",
        ),
        (
            "correct gap",
            lambda row: row["truth_label"] != "good_contact"
            and row["v3_operational_predicted_label"] == row["truth_label"],
        ),
        (
            "false positive",
            lambda row: row["truth_label"] == "good_contact"
            and row["v3_operational_predicted_label"] != "good_contact",
        ),
        (
            "false negative",
            lambda row: row["truth_label"] != "good_contact"
            and row["v3_operational_predicted_label"] == "good_contact",
        ),
    )
    selected = []
    used = set()
    for category, condition in categories:
        candidates = [
            row
            for row in rows
            if row.get("label_source") == "manual"
            and condition(row)
            and row["scan_id"] not in used
        ]
        if not candidates and category == "correct gap":
            candidates = [
                row
                for row in rows
                if row.get("label_source") == "manual"
                and row["truth_label"] != "good_contact"
                and row["v3_operational_predicted_label"] != "good_contact"
                and row["scan_id"] not in used
            ]
        if candidates:
            candidates.sort(
                key=lambda row: (
                    -finite_float(row["offroute_mask_f1"], -1.0)
                    if category.startswith("correct")
                    else finite_float(row["offroute_mask_f1"], 1.0),
                    row["scan_id"],
                )
            )
            choice = dict(candidates[0])
            choice["representative_category"] = category
            selected.append(choice)
            used.add(choice["scan_id"])
    return selected


def plot_representatives(
    selected: list[dict], payloads: dict[str, dict], output_path: Path
) -> None:
    if not selected:
        return
    state_cmap = ListedColormap(["#2b6cb0", "#bdbdbd", "#f46d43"])
    state_norm = BoundaryNorm([-0.5, 0.5, 1.5, 2.5], state_cmap.N)
    figure, axes = plt.subplots(
        3,
        len(selected),
        figsize=(3.2 * len(selected), 8.8),
        constrained_layout=True,
        squeeze=False,
    )
    for column, row in enumerate(selected):
        payload = payloads[row["scan_id"]]
        coords = payload["coords"]
        route = payload["route"]
        prediction = payload["prediction"]
        reference_mask = payload["reference_mask"]
        bounds = payload["bounds"]
        axes[0, column].scatter(
            coords[:, 0], coords[:, 1], c=reference_mask.astype(int),
            cmap=ListedColormap(["#2b6cb0", "#f46d43"]), vmin=0, vmax=1,
            s=5, linewidths=0,
        )
        axes[0, column].plot(route[:, 0], route[:, 1], color="black", lw=0.8)
        axes[0, column].set_title(
            f"{row['representative_category']}\n"
            f"truth: {row['truth_label'].replace('_', ' ')}",
            fontsize=9,
        )
        amplitude_plot = axes[1, column].scatter(
            coords[:, 0], coords[:, 1], c=prediction.amplitude.mean,
            cmap="viridis", s=5, linewidths=0,
        )
        figure.colorbar(amplitude_plot, ax=axes[1, column], shrink=0.72)
        axes[1, column].set_title(
            f"v3 amplitude mean\nRMSE={finite_float(row['amplitude_offroute_normalized_rmse']):.2f}",
            fontsize=9,
        )
        axes[2, column].scatter(
            coords[:, 0], coords[:, 1], c=prediction.decision_state,
            cmap=state_cmap, norm=state_norm, s=5, linewidths=0,
        )
        axes[2, column].plot(route[:, 0], route[:, 1], color="black", lw=0.8)
        if prediction.centroid is not None:
            axes[2, column].scatter(
                prediction.centroid[0], prediction.centroid[1], marker="x",
                c="white", s=55, linewidths=1.2,
            )
        axes[2, column].set_title(
            f"operational: {row['v3_operational_predicted_label'].replace('_', ' ')}\n"
            f"covered={100 * finite_float(row['covered_query_fraction']):.0f}%",
            fontsize=9,
        )
        for axis in axes[:, column]:
            axis.set_xlim(bounds[0], bounds[1])
            axis.set_ylim(bounds[2], bounds[3])
            axis.set_aspect("equal")
            axis.set_xlabel("THz x (mm)", fontsize=8)
            axis.set_ylabel("THz y (mm)", fontsize=8)
            axis.tick_params(labelsize=7)
    axes[0, 0].set_ylabel("Dense threshold reference\nTHz y (mm)")
    axes[2, 0].set_ylabel("V3 supported decision\nTHz y (mm)")
    figure.suptitle(
        "Frozen v3 on hospital scans: successes and explicit failure modes"
    )
    figure.savefig(output_path, dpi=180, bbox_inches="tight")
    plt.close(figure)


def write_readme(
    output_dir: Path,
    artifact_path: Path,
    rows: list[dict],
    manual_rows: list[dict],
    valid_rows: list[dict],
    reconstruction: dict,
    representative: list[dict],
) -> None:
    manual_v3 = classification_metrics(manual_rows, "v3_operational")
    manual_dense = classification_metrics(manual_rows, "dense_threshold")
    valid_v3 = classification_metrics(valid_rows, "v3_operational")
    acquisition_groups = len(
        {row["patient_id"] or row["scan_id"] for row in rows}
    )
    representative_text = "\n".join(
        f"- `{row['representative_category']}`: `{row['scan_id']}`"
        for row in representative
    )
    text = f"""# Predictive-Loss v3 Hospital Replay

## Immediate conclusion

The compliant-bed v3 artifact was frozen and replayed on `{len(rows)}` unique
hospital control/ROI rasters from `{acquisition_groups}` coded acquisition
groups.  No hospital scan was used to fit a kernel,
feature scale, uncertainty multiplier, decision threshold, or gate.  The
historical data physically followed a 22-line zig-zag, so this is a
retrospective outer-in route-proxy stress test, not prospective clinical
validation.

On the `{len(manual_rows)}` manual-only scans, the operational v3 decision had
binary accuracy `{manual_v3['binary_accuracy']:.1%}`, gap recall
`{manual_v3['gap_recall']:.1%}`, and good-contact specificity
`{manual_v3['good_specificity']:.1%}`.  The dense threshold detector on the
same subset had `{manual_dense['binary_accuracy']:.1%}` accuracy,
`{manual_dense['gap_recall']:.1%}` recall, and
`{manual_dense['good_specificity']:.1%}` specificity.  The secondary
all-valid-label v3 accuracy was `{valid_v3['binary_accuracy']:.1%}` on
`{len(valid_rows)}` scans; this subset includes accepted pseudo-labels.

Across all `{len(rows)}` replays, mean off-route normalized RMSE was
`{reconstruction['mean_amplitude_offroute_normalized_rmse']:.3f}` for amplitude
and `{reconstruction['mean_phase_offroute_normalized_rmse']:.3f}` for phase.
Mean off-route threshold-mask F1 was
`{reconstruction['mean_offroute_mask_f1']:.3f}`.  These numbers measure domain
transfer from the compliant-bed model to complex skin data; they are not
comparable to a hospital-trained model because none was fitted here.

## Evaluation boundary

- Frozen artifact: `{artifact_path}`
- Hospital inputs: deduplicated 22-line `control` and `ROI` rasters only;
  excised tissue is excluded.
- Route: each full scan field is inset by 4 mm, then sampled along the frozen
  4 mm-pitch outer-in spiral at 0.5 mm spacing (nominally 80 mm / 161 points).
- Route samples are nearest measured waveform proxies within the 1.5 mm THz
  spot radius.  Full-raster values farther than 1.5 mm from every GP input are
  held out for reconstruction metrics.
- THz-only fallback is used because synchronized force transients do not exist
  for these historical scans.
- Manual labels were assigned with the stored THz review maps plus endoscope
  and external-camera photographs.  They are scan-level 11-class labels, not
  registered pixel masks or exact centroids.
- The common T076 air reference and the original `-1.5` amplitude/phase rule
  are retained exactly as in the preceding hospital review pipeline.

## Representative cases

{representative_text}

## Outputs

- `per_scan_results.csv`: every reconstruction, uncertainty, route, and
  classification value.
- `classification_summary.csv`: manual-only and all-valid point estimates with
  patient-bootstrap 95% intervals.
- `paired_differences.csv`: v3 minus dense-threshold paired bootstrap results.
- `reconstruction_summary.json`: aggregate continuous-field and mask metrics.
- `hospital_v3_summary.png`: compact aggregate diagnostic.
- `representative_cases.png`: selected success/failure maps for inspection.
- `run_metadata.json`: frozen inputs and limitations.
"""
    (output_dir / "README.md").write_text(text)
    chinese = f"""# Predictive-Loss v3 医院数据回放

## 一眼结论

冻结的病床开发 v3 artifact 已回放到 `{len(rows)}` 个去重医院 control/ROI
raster（`{acquisition_groups}` 个编码采集组）。医院数据没有参与 kernel、feature
scale、uncertainty multiplier、decision threshold 或 gate 的拟合。历史医院扫描实际
走的是 22-line zig-zag，因此这只是 retrospective outer-in route-proxy stress
test，不是 prospective clinical validation。

在 `{len(manual_rows)}` 个纯人工审核扫描上，v3 operational decision 的 binary
accuracy 为 `{manual_v3['binary_accuracy']:.1%}`，gap recall 为
`{manual_v3['gap_recall']:.1%}`，good-contact specificity 为
`{manual_v3['good_specificity']:.1%}`。同一子集上的 dense threshold detector
分别为 `{manual_dense['binary_accuracy']:.1%}`、
`{manual_dense['gap_recall']:.1%}` 和
`{manual_dense['good_specificity']:.1%}`。包含 accepted pseudo-label 的次要
all-valid 子集共有 `{len(valid_rows)}` 个扫描，v3 binary accuracy 为
`{valid_v3['binary_accuracy']:.1%}`。

全部 `{len(rows)}` 个回放的 mean off-route normalized RMSE：amplitude
`{reconstruction['mean_amplitude_offroute_normalized_rmse']:.3f}`，phase
`{reconstruction['mean_phase_offroute_normalized_rmse']:.3f}`；mean off-route
threshold-mask F1 为 `{reconstruction['mean_offroute_mask_f1']:.3f}`。这说明连续
feature 场可以跨到复杂皮肤数据，但固定 threshold 后的 mask 和位置仍明显更困难。

## 评价边界

- Frozen artifact：`{artifact_path}`。
- 输入只含去重的 22-line `control`/`ROI` raster；excised tissue 完全排除。
- 路线：完整扫描域向内缩 4 mm，按 frozen 4 mm-pitch outer-in spiral、0.5 mm
  间隔回采（nominal 80 mm / 161 点）。
- 每个规划点只匹配 1.5 mm THz spot radius 内最近的真实 waveform；距离所有 GP
  输入超过 1.5 mm 的 full-raster 点才进入 reconstruction metric。
- 历史数据没有同步 force transient，因此严格使用 THz-only constant-mean fallback。
- 人工标签来自保存的 THz review maps、内窥镜和外部相机照片，但只是 scan-level
  11-class label，不是配准后的 pixel mask 或精确 centroid。
- 继续沿用共同 T076 air reference 和原始 `-1.5` amplitude/phase rule。

## 代表案例

{representative_text}

## 输出

- `per_scan_results.csv`：逐扫描 reconstruction、uncertainty、route 和分类结果。
- `classification_summary.csv`：manual-only/all-valid point estimate 与
  patient-bootstrap 95% interval。
- `paired_differences.csv`：v3 减 dense-threshold 的配对 bootstrap。
- `reconstruction_summary.json`：连续场和 mask 汇总。
- `hospital_v3_summary.png`：紧凑汇总图。
- `representative_cases.png`：成功和失败代表案例。
- `run_metadata.json`：冻结输入和局限。
"""
    (output_dir / "README_ZH.md").write_text(chinese)


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--input-dir", type=Path, default=DEFAULT_INPUT_DIR)
    parser.add_argument("--artifact", type=Path, default=DEFAULT_ARTIFACT)
    parser.add_argument("--output-dir", type=Path, default=DEFAULT_OUTPUT_DIR)
    parser.add_argument("--bootstrap-iterations", type=int, default=2000)
    parser.add_argument("--bootstrap-seed", type=int, default=20260824)
    parser.add_argument("--max-scans", type=int)
    args = parser.parse_args()

    input_dir = args.input_dir.resolve()
    artifact_path = args.artifact.resolve()
    output_dir = args.output_dir.resolve()
    output_dir.mkdir(parents=True, exist_ok=True)
    model = AmplitudePhaseModelConfig.load(artifact_path)
    prior = fallback_force_prior(model)
    with artifact_path.open() as stream:
        artifact = json.load(stream)
    route_config = artifact["route"]
    pitch_mm = float(route_config["pitch_mm"])
    inset_mm = float(route_config["inset_mm"])
    sample_spacing_mm = float(route_config["monitor_update_distance_mm"])
    spot_size_mm = float(route_config["spot_size_mm"])
    threshold = model.base_threshold

    selected, duplicates, excluded = select_unique_22_line_scans(input_dir)
    if args.max_scans is not None:
        selected = selected[: max(0, args.max_scans)]
    rows = []
    payloads = {}
    for index, item in enumerate(selected, start=1):
        row = item["row"]
        with np.load(item["map_path"]) as data:
            coords = np.asarray(data["coords"], dtype=np.float64)
            amplitude_values = np.asarray(
                data["amplitude_error_log"], dtype=np.float64
            )
            phase_values = np.asarray(data["phase_error_log"], dtype=np.float64)
        bounds = (
            float(np.min(coords[:, 0])),
            float(np.max(coords[:, 0])),
            float(np.min(coords[:, 1])),
            float(np.max(coords[:, 1])),
        )
        route_bounds = inset_bounds(bounds, inset_mm)
        vertices = rectangular_spiral_vertices(route_bounds, pitch_mm)
        route_points, cumulative = sample_polyline(vertices, sample_spacing_mm)
        selected_indices, snap_distances, unmatched_count, route_sample_count = (
            snap_route_to_measured_points(
                coords, route_points, spot_size_mm / 2.0
            )
        )
        if len(selected_indices) < 2:
            raise RuntimeError(f"insufficient route matches for {row['scan_id']}")

        gp = OnlineAmplitudePhaseGP(model, bounds, query_spacing_mm=0.5)
        # Evaluate the exact posterior at every real raster coordinate.  This
        # changes only the query set; the fixed v3 kernel and inputs are intact.
        gp.query_coords = coords.copy()
        gp.grid_shape = (len(coords),)
        prediction = gp.predict(
            coords[selected_indices],
            amplitude_values[selected_indices],
            phase_values[selected_indices],
            prior,
        )

        distance_to_context, _ = cKDTree(coords[selected_indices]).query(coords)
        offroute = distance_to_context > spot_size_mm / 2.0 + 1e-9
        if not np.any(offroute):
            raise RuntimeError(f"no off-route evaluation cells for {row['scan_id']}")
        reference_mask = (amplitude_values <= threshold) | (
            phase_values <= threshold
        )
        prediction_mask = prediction.global_mean_air_mask
        scores = mask_scores(reference_mask[offroute], prediction_mask[offroute])
        full_centroid, _, _ = original_largest_cluster(coords, reference_mask)
        reconstruction_centroid, _ = largest_cluster(coords, prediction_mask)
        reconstruction_centroid_error = (
            float("nan")
            if full_centroid is None or reconstruction_centroid is None
            else float(np.linalg.norm(full_centroid - reconstruction_centroid))
        )
        operational_centroid_error = (
            float("nan")
            if full_centroid is None or prediction.centroid is None
            else float(np.linalg.norm(full_centroid - prediction.centroid))
        )
        dense_label = centroid_to_grid_label(full_centroid, coords)
        v3_label = predicted_label(prediction, coords)
        label_valid = str(row.get("final_label_valid", "")).lower() == "true"
        truth_label = row.get("final_label_11class", "") if label_valid else ""
        amplitude_residual = (
            prediction.amplitude.mean[offroute] - amplitude_values[offroute]
        ) / model.amplitude.target_std
        phase_residual = (
            prediction.phase.mean[offroute] - phase_values[offroute]
        ) / model.phase.target_std
        result = {
            "scan_id": row["scan_id"],
            "date_folder": row.get("date_folder", ""),
            "patient_id": row.get("patient_id", ""),
            "region_type": row.get("region_type", ""),
            "label_source": row.get("final_label_source", ""),
            "label_valid": str(int(label_valid)),
            "truth_label": truth_label,
            "dense_threshold_predicted_label": dense_label,
            "v3_operational_predicted_label": v3_label,
            "v3_direction": prediction.direction,
            "v3_decision_reason": prediction.decision_reason,
            "route_length_mm": float(cumulative[-1]),
            "planned_route_samples": route_sample_count,
            "unmatched_route_samples": unmatched_count,
            "gp_observation_count": len(selected_indices),
            "mean_snap_distance_mm": float(np.mean(snap_distances)),
            "max_snap_distance_mm": float(np.max(snap_distances)),
            "offroute_point_count": int(np.sum(offroute)),
            "covered_query_fraction": prediction.covered_query_fraction,
            "covered_uncertainty_fraction": prediction.uncertainty_fraction,
            "observed_air_count": prediction.observed_air_count,
            "observed_air_fraction": prediction.observed_air_fraction,
            "operational_gap_area_fraction": prediction.gap_area_fraction,
            "global_mean_gap_area_fraction": prediction.global_gap_area_fraction,
            "amplitude_offroute_normalized_rmse": float(
                np.sqrt(np.mean(amplitude_residual**2))
            ),
            "phase_offroute_normalized_rmse": float(
                np.sqrt(np.mean(phase_residual**2))
            ),
            "amplitude_offroute_interval_coverage": float(
                np.mean(
                    (amplitude_values[offroute] >= prediction.amplitude.lower[offroute])
                    & (amplitude_values[offroute] <= prediction.amplitude.upper[offroute])
                )
            ),
            "phase_offroute_interval_coverage": float(
                np.mean(
                    (phase_values[offroute] >= prediction.phase.lower[offroute])
                    & (phase_values[offroute] <= prediction.phase.upper[offroute])
                )
            ),
            "offroute_mask_precision": scores["mask_precision"],
            "offroute_mask_recall": scores["mask_recall"],
            "offroute_mask_f1": scores["mask_f1"],
            "offroute_mask_iou": scores["mask_iou"],
            "reconstruction_centroid_error_mm": reconstruction_centroid_error,
            "operational_centroid_error_mm": operational_centroid_error,
            "source_map": str(item["map_path"]),
        }
        rows.append(result)
        payloads[row["scan_id"]] = {
            "coords": coords,
            "route": route_points,
            "prediction": prediction,
            "reference_mask": reference_mask,
            "bounds": bounds,
        }
        if index % 10 == 0 or index == len(selected):
            print(f"processed {index}/{len(selected)} hospital scans", flush=True)

    write_csv(output_dir / "per_scan_results.csv", rows)
    reconstruction = aggregate_reconstruction(rows)
    (output_dir / "reconstruction_summary.json").write_text(
        json.dumps(reconstruction, indent=2) + "\n"
    )

    manual_rows = [row for row in rows if row["label_source"] == "manual"]
    valid_rows = [row for row in rows if row["label_valid"] == "1"]
    classification_rows = []
    difference_rows = []
    for subset_name, subset, seed_offset in (
        ("manual_only", manual_rows, 0),
        ("all_valid", valid_rows, 1),
    ):
        summary, differences = bootstrap_classification(
            subset,
            args.bootstrap_iterations,
            args.bootstrap_seed + seed_offset,
        )
        for row in summary:
            row["subset"] = subset_name
            row["n_scans"] = len(subset)
        for row in differences:
            row["subset"] = subset_name
            row["n_scans"] = len(subset)
        classification_rows.extend(summary)
        difference_rows.extend(differences)
    write_csv(output_dir / "classification_summary.csv", classification_rows)
    write_csv(output_dir / "paired_differences.csv", difference_rows)

    representative = representative_rows(rows)
    plot_summary(rows, manual_rows, output_dir / "hospital_v3_summary.png")
    plot_representatives(
        representative, payloads, output_dir / "representative_cases.png"
    )
    metadata = {
        "artifact": str(artifact_path),
        "artifact_name": model.artifact_name,
        "hospital_kernel_fitting": False,
        "hospital_threshold_tuning": False,
        "historical_physical_route": "22-line zig-zag",
        "evaluated_route": "retrospective nearest-waveform proxy of frozen 4 mm-inset outer-in route",
        "route_pitch_mm": pitch_mm,
        "route_inset_mm": inset_mm,
        "route_sample_spacing_mm": sample_spacing_mm,
        "spot_size_mm": spot_size_mm,
        "scan_count": len(rows),
        "manual_scan_count": len(manual_rows),
        "all_valid_scan_count": len(valid_rows),
        "duplicate_count": len(duplicates),
        "excluded_count": len(excluded),
        "force_prior": "disabled; THZ-only constant-mean fallback",
        "bootstrap_iterations": args.bootstrap_iterations,
        "bootstrap_seed": args.bootstrap_seed,
        "limitations": [
            "retrospective route proxies rather than physically acquired outer-in waveforms",
            "scan-level visual labels rather than registered pixel masks",
            "accepted pseudo-labels appear only in the secondary all-valid subset",
        ],
    }
    (output_dir / "run_metadata.json").write_text(
        json.dumps(metadata, indent=2) + "\n"
    )
    write_readme(
        output_dir,
        artifact_path,
        rows,
        manual_rows,
        valid_rows,
        reconstruction,
        representative,
    )


if __name__ == "__main__":
    main()
