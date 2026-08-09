#!/usr/bin/env python3
"""Plot representative outer-in replays with the predictive-loss v3 kernels.

The selected scans are seen-scan diagnostics: each full scan contributed to the
shared kernel fit. The replay conditions only on each sparse route prefix and
uses the dense surface solely as the retrospective reference.
"""

from __future__ import annotations

import argparse
import csv
import json
import math
from pathlib import Path
import sys

import matplotlib

matplotlib.use("Agg")
import matplotlib.pyplot as plt
from matplotlib.colors import BoundaryNorm, ListedColormap
from matplotlib.lines import Line2D
from matplotlib.patches import Patch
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

import train_four_direction_force_gp as route_training  # noqa: E402
import train_predictive_loss_gp as predictive_training  # noqa: E402
from amplitude_phase_model import AmplitudePhaseModelConfig  # noqa: E402


DEFAULT_ARTIFACT = (
    PROJECT_ROOT
    / "hospital_airgap_gp"
    / "results"
    / "four_direction_predictive_loss_gp_v3"
    / "amplitude_phase_predictive_loss_v3_candidate.json"
)
DEFAULT_OUTPUT = (
    PROJECT_ROOT
    / "hospital_airgap_gp"
    / "results"
    / "four_direction_predictive_loss_gp_v3"
    / "representative_replays"
)
CHECKPOINTS_MM = (20.0, 40.0, 60.0, 80.0)
CASE_SPECS = (
    {
        "case_id": "small_gap_boundary_pos_y_04deg",
        "dataset_id": "aroundx_towards_pos_y",
        "angle_deg": 4,
        "direction": "+Y",
        "reason": "small-area threshold-boundary case",
    },
    {
        "case_id": "strong_gap_pos_y_18deg",
        "dataset_id": "aroundx_towards_pos_y",
        "angle_deg": 18,
        "direction": "+Y",
        "reason": "strong +Y gap with usable force prior",
    },
    {
        "case_id": "strong_gap_neg_y_14deg",
        "dataset_id": "aroundx_towards_neg_y",
        "angle_deg": 14,
        "direction": "-Y",
        "reason": "strong -Y gap with usable force prior",
    },
    {
        "case_id": "moderate_gap_pos_x_10deg",
        "dataset_id": "aroundy_towards_pos_x",
        "angle_deg": 10,
        "direction": "+X",
        "reason": "moderate +X directional gap",
    },
    {
        "case_id": "challenging_gap_neg_x_08deg",
        "dataset_id": "aroundy_towards_neg_x",
        "angle_deg": 8,
        "direction": "-X",
        "reason": "challenging small -X case and force fallback",
    },
)


def write_csv(path: Path, rows: list[dict]) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    with path.open("w", newline="") as stream:
        writer = csv.DictWriter(stream, fieldnames=list(rows[0]))
        writer.writeheader()
        writer.writerows(rows)


def select_records(records) -> list[tuple[dict, object]]:
    selected = []
    for spec in CASE_SPECS:
        matches = [
            record
            for record in records
            if record.dataset_id == spec["dataset_id"]
            and record.angle_deg == spec["angle_deg"]
        ]
        if len(matches) != 1:
            raise RuntimeError(
                "expected one record for %s, found %d"
                % (spec["case_id"], len(matches))
            )
        selected.append((spec, matches[0]))
    return selected


def covered_footprint(query, observed, radius_mm: float) -> np.ndarray:
    distance, _ = cKDTree(np.asarray(observed, dtype=np.float64)).query(query, k=1)
    return np.asarray(distance <= radius_mm + 1e-9, dtype=bool)


def centroid_or_nan(query, mask):
    centroid = route_training.centroid_values(query, mask)
    if centroid is None:
        return None
    return np.asarray(centroid, dtype=np.float64)


def replay_case(
    spec,
    record,
    query,
    shape,
    bounds,
    kernels,
    means,
    betas,
    artifact,
):
    threshold = float(artifact["decision"]["base_threshold"])
    spot_radius = float(artifact["route"]["spot_size_mm"]) / 2.0
    minimum_area = float(artifact["decision"]["minimum_gap_area_fraction"])
    minimum_observed = int(artifact["decision"]["minimum_observed_air_points"])
    true_amplitude = route_training.interpolate_surface(
        record, query, "amplitude_error_log"
    )
    true_phase = route_training.interpolate_surface(
        record, query, "phase_error_log"
    )
    true_mask = (true_amplitude <= threshold) | (true_phase <= threshold)
    true_centroid = centroid_or_nan(query, true_mask)
    truth = {
        "amplitude": true_amplitude,
        "phase": true_phase,
        "mask": true_mask,
        "centroid": true_centroid,
        "evidence": np.maximum(-true_amplitude, -true_phase),
    }

    rows = []
    payloads = []
    for distance_mm in CHECKPOINTS_MM:
        indices = np.flatnonzero(
            record.cumulative_distance <= distance_mm + 1e-9
        )
        if len(indices) < 2:
            indices = np.arange(min(2, len(record.route_coords)))
        observed = record.route_coords[indices]
        bases = {
            feature: route_training.kernel_basis(
                observed, query, kernels[feature], bounds
            )
            for feature in route_training.FEATURES
        }
        amplitude = route_training.predict_feature(
            record,
            observed,
            record.amplitude_route[indices],
            query,
            kernels["amplitude_error_log"],
            means["amplitude_error_log"],
            bases["amplitude_error_log"],
            bounds,
            "runtime_force",
        )
        phase = route_training.predict_feature(
            record,
            observed,
            record.phase_route[indices],
            query,
            kernels["phase_error_log"],
            means["phase_error_log"],
            bases["phase_error_log"],
            bounds,
            "runtime_force",
        )
        predicted_mask = (amplitude["mean"] <= threshold) | (
            phase["mean"] <= threshold
        )
        amplitude_lower = amplitude["mean"] - betas["amplitude_error_log"] * amplitude[
            "latent_std"
        ]
        amplitude_upper = amplitude["mean"] + betas["amplitude_error_log"] * amplitude[
            "latent_std"
        ]
        phase_lower = phase["mean"] - betas["phase_error_log"] * phase[
            "latent_std"
        ]
        phase_upper = phase["mean"] + betas["phase_error_log"] * phase[
            "latent_std"
        ]
        definite_air = (amplitude_upper <= threshold) | (phase_upper <= threshold)
        definite_good = (amplitude_lower > threshold) & (phase_lower > threshold)
        uncertain = ~(definite_air | definite_good)
        decision_state = np.ones(len(query), dtype=np.int8)
        decision_state[definite_good] = 0
        decision_state[definite_air] = 2

        covered = covered_footprint(query, observed, spot_radius)
        observed_air = (
            record.amplitude_route[indices] <= threshold
        ) | (record.phase_route[indices] <= threshold)
        observed_air_count = int(np.sum(observed_air))
        covered_air_fraction = float(np.mean(predicted_mask[covered]))
        reports_gap = bool(
            observed_air_count >= minimum_observed
            and covered_air_fraction >= minimum_area
        )
        predicted_centroid = (
            centroid_or_nan(query, predicted_mask) if reports_gap else None
        )
        scores = route_training.mask_scores(true_mask, predicted_mask)
        centroid_scores = route_training.centroid_metrics(
            true_centroid, predicted_centroid
        )
        row = {
            "case_id": spec["case_id"],
            "dataset_id": record.dataset_id,
            "scan_id": record.scan_id,
            "direction": spec["direction"],
            "angle_deg": record.angle_deg,
            "selection_reason": spec["reason"],
            "distance_mm": distance_mm,
            "observed_point_count": len(indices),
            "force_prior_active": bool(record.force_quality_eligible),
            "reference_air_area_fraction": float(np.mean(true_mask)),
            "predicted_air_area_fraction": float(np.mean(predicted_mask)),
            "covered_air_area_fraction": covered_air_fraction,
            "observed_air_point_count": observed_air_count,
            "client_reports_gap": reports_gap,
            "covered_uncertain_fraction": float(np.mean(uncertain[covered])),
            "full_grid_uncertain_fraction": float(np.mean(uncertain)),
            **scores,
            **centroid_scores,
        }
        rows.append(row)
        payloads.append(
            {
                "distance_mm": distance_mm,
                "indices": indices,
                "observed": observed,
                "covered": covered,
                "amplitude": amplitude,
                "phase": phase,
                "predicted_mask": predicted_mask,
                "decision_state": decision_state,
                "uncertain": uncertain,
                "predicted_centroid": predicted_centroid,
                "row": row,
            }
        )
    return truth, rows, payloads


def contour_if_boundary(axis, values, shape, threshold, extent, **kwargs):
    values = np.asarray(values).reshape(shape)
    if float(np.min(values)) <= threshold <= float(np.max(values)):
        axis.contour(
            values,
            levels=[threshold],
            origin="lower",
            extent=extent,
            **kwargs,
        )


def plot_case(
    spec,
    record,
    truth,
    payloads,
    query,
    shape,
    bounds,
    threshold,
    output_path,
):
    extent = (bounds[0], bounds[1], bounds[2], bounds[3])
    columns = 1 + len(payloads)
    figure, axes = plt.subplots(
        4,
        columns,
        figsize=(3.55 * columns, 13.0),
        constrained_layout=True,
        squeeze=False,
    )
    evidence_limits = (
        float(np.quantile(truth["evidence"], 0.01)),
        float(np.quantile(truth["evidence"], 0.99)),
    )
    amplitude_values = [truth["amplitude"]] + [
        payload["amplitude"]["mean"] for payload in payloads
    ]
    phase_values = [truth["phase"]] + [
        payload["phase"]["mean"] for payload in payloads
    ]
    amplitude_limits = (
        min(float(np.quantile(value, 0.01)) for value in amplitude_values),
        max(float(np.quantile(value, 0.99)) for value in amplitude_values),
    )
    phase_limits = (
        min(float(np.quantile(value, 0.01)) for value in phase_values),
        max(float(np.quantile(value, 0.99)) for value in phase_values),
    )

    evidence_image = axes[0, 0].imshow(
        truth["evidence"].reshape(shape),
        origin="lower",
        extent=extent,
        cmap="magma",
        vmin=evidence_limits[0],
        vmax=evidence_limits[1],
    )
    axes[0, 0].plot(
        record.route_coords[:, 0],
        record.route_coords[:, 1],
        color="white",
        linewidth=0.8,
        alpha=0.8,
    )
    axes[0, 0].set_title("Dense reference evidence\nfull planned route")
    amplitude_image = axes[1, 0].imshow(
        truth["amplitude"].reshape(shape),
        origin="lower",
        extent=extent,
        cmap="viridis",
        vmin=amplitude_limits[0],
        vmax=amplitude_limits[1],
    )
    contour_if_boundary(
        axes[1, 0],
        truth["amplitude"],
        shape,
        threshold,
        extent,
        colors="white",
        linewidths=0.8,
    )
    axes[1, 0].set_title("Dense amplitude target")
    phase_image = axes[2, 0].imshow(
        truth["phase"].reshape(shape),
        origin="lower",
        extent=extent,
        cmap="viridis",
        vmin=phase_limits[0],
        vmax=phase_limits[1],
    )
    contour_if_boundary(
        axes[2, 0],
        truth["phase"],
        shape,
        threshold,
        extent,
        colors="white",
        linewidths=0.8,
    )
    axes[2, 0].set_title("Dense phase target")

    state_cmap = ListedColormap(["#2b6cb0", "#111111", "#fdae61"])
    state_norm = BoundaryNorm([-0.5, 0.5, 1.5, 2.5], state_cmap.N)
    truth_state = np.where(truth["mask"], 2, 0)
    state_image = axes[3, 0].imshow(
        truth_state.reshape(shape),
        origin="lower",
        extent=extent,
        cmap=state_cmap,
        norm=state_norm,
    )
    if truth["centroid"] is not None:
        axes[3, 0].scatter(
            *truth["centroid"], marker="+", color="cyan", s=75, linewidths=2.0
        )
    axes[3, 0].set_title(
        "Original-client reference mask\nair area=%.1f%%"
        % (100.0 * np.mean(truth["mask"]))
    )

    for column, payload in enumerate(payloads, start=1):
        distance_mm = payload["distance_mm"]
        route_axis = axes[0, column]
        route_axis.imshow(
            truth["evidence"].reshape(shape),
            origin="lower",
            extent=extent,
            cmap="magma",
            vmin=evidence_limits[0],
            vmax=evidence_limits[1],
            alpha=0.85,
        )
        route_axis.plot(
            record.route_coords[:, 0],
            record.route_coords[:, 1],
            color="0.75",
            linewidth=0.7,
        )
        route_axis.plot(
            payload["observed"][:, 0],
            payload["observed"][:, 1],
            color="cyan",
            linewidth=2.0,
        )
        covered = payload["covered"].reshape(shape).astype(float)
        if np.min(covered) < 0.5 < np.max(covered):
            route_axis.contour(
                covered,
                levels=[0.5],
                origin="lower",
                extent=extent,
                colors="lime",
                linewidths=0.7,
            )
        route_axis.set_title(
            "%g mm route prefix\n%d measured points"
            % (distance_mm, len(payload["indices"]))
        )

        axes[1, column].imshow(
            payload["amplitude"]["mean"].reshape(shape),
            origin="lower",
            extent=extent,
            cmap="viridis",
            vmin=amplitude_limits[0],
            vmax=amplitude_limits[1],
        )
        contour_if_boundary(
            axes[1, column],
            payload["amplitude"]["mean"],
            shape,
            threshold,
            extent,
            colors="red",
            linewidths=0.9,
        )
        contour_if_boundary(
            axes[1, column],
            truth["amplitude"],
            shape,
            threshold,
            extent,
            colors="white",
            linewidths=0.65,
            linestyles="--",
        )
        axes[1, column].set_title("Amplitude GP mean")

        axes[2, column].imshow(
            payload["phase"]["mean"].reshape(shape),
            origin="lower",
            extent=extent,
            cmap="viridis",
            vmin=phase_limits[0],
            vmax=phase_limits[1],
        )
        contour_if_boundary(
            axes[2, column],
            payload["phase"]["mean"],
            shape,
            threshold,
            extent,
            colors="red",
            linewidths=0.9,
        )
        contour_if_boundary(
            axes[2, column],
            truth["phase"],
            shape,
            threshold,
            extent,
            colors="white",
            linewidths=0.65,
            linestyles="--",
        )
        axes[2, column].set_title("Phase GP mean")

        decision_axis = axes[3, column]
        decision_axis.imshow(
            payload["decision_state"].reshape(shape),
            origin="lower",
            extent=extent,
            cmap=state_cmap,
            norm=state_norm,
        )
        truth_mask = truth["mask"].reshape(shape).astype(float)
        if np.min(truth_mask) < 0.5 < np.max(truth_mask):
            decision_axis.contour(
                truth_mask,
                levels=[0.5],
                origin="lower",
                extent=extent,
                colors="white",
                linewidths=0.8,
                linestyles="--",
            )
        if truth["centroid"] is not None:
            decision_axis.scatter(
                *truth["centroid"],
                marker="+",
                color="cyan",
                s=65,
                linewidths=1.8,
            )
        if payload["predicted_centroid"] is not None:
            decision_axis.scatter(
                *payload["predicted_centroid"],
                marker="x",
                color="red",
                s=60,
                linewidths=2.0,
            )
        row = payload["row"]
        offset_text = (
            "n/a"
            if not np.isfinite(float(row["centroid_offset_mm"]))
            else "%.2f" % float(row["centroid_offset_mm"])
        )
        decision_axis.set_title(
            "Client=%s | F1=%.2f\noffset=%s mm | covered U=%.0f%%"
            % (
                "gap" if row["client_reports_gap"] else "good",
                row["mask_f1"],
                offset_text,
                100.0 * row["covered_uncertain_fraction"],
            ),
            fontsize=9,
        )

    for axis in axes.ravel():
        axis.set_xlim(bounds[0], bounds[1])
        axis.set_ylim(bounds[2], bounds[3])
        axis.set_aspect("equal")
        axis.set_xlabel("THz X (mm)", fontsize=8)
        axis.set_ylabel("THz Y (mm)", fontsize=8)
        axis.tick_params(labelsize=7)
    figure.colorbar(
        evidence_image, ax=axes[0, :], shrink=0.65, label="max(-amplitude, -phase)"
    )
    figure.colorbar(amplitude_image, ax=axes[1, :], shrink=0.65, label="amplitude log error")
    figure.colorbar(phase_image, ax=axes[2, :], shrink=0.65, label="phase log error")
    state_handles = [
        Patch(facecolor="#2b6cb0", label="definite good"),
        Patch(facecolor="#111111", label="uncertain"),
        Patch(facecolor="#fdae61", label="definite air"),
        Line2D([], [], color="white", linestyle="--", label="reference boundary"),
        Line2D([], [], color="cyan", marker="+", linestyle="None", label="reference centroid"),
        Line2D([], [], color="red", marker="x", linestyle="None", label="reported centroid"),
    ]
    axes[3, 0].legend(handles=state_handles, loc="upper left", fontsize=7)
    prior_label = "FORCE PRIOR ACTIVE" if record.force_quality_eligible else "THZ-ONLY FALLBACK"
    figure.suptitle(
        "%s | %s %d deg | %s\n%s | seen-scan v3 replay; no early stop executed"
        % (
            spec["case_id"],
            spec["direction"],
            record.angle_deg,
            prior_label,
            spec["reason"],
        ),
        fontsize=15,
    )
    figure.savefig(output_path, dpi=160, bbox_inches="tight")
    plt.close(figure)


def plot_summary(rows: list[dict], output_path: Path) -> None:
    figure, axes = plt.subplots(1, 3, figsize=(15, 4.7), constrained_layout=True)
    for case_id in [spec["case_id"] for spec in CASE_SPECS]:
        selected = [row for row in rows if row["case_id"] == case_id]
        distance = [row["distance_mm"] for row in selected]
        label = case_id.replace("_gap", "").replace("_", " ")
        axes[0].plot(
            distance,
            [row["mask_f1"] for row in selected],
            marker="o",
            label=label,
        )
        axes[1].plot(
            distance,
            [
                np.nan
                if not np.isfinite(float(row["centroid_offset_mm"]))
                else row["centroid_offset_mm"]
                for row in selected
            ],
            marker="o",
            label=label,
        )
        axes[2].plot(
            distance,
            [row["covered_uncertain_fraction"] for row in selected],
            marker="o",
            label=label,
        )
    axes[0].set_ylabel("mean-mask F1 vs dense reference")
    axes[0].set_ylim(-0.03, 1.03)
    axes[1].set_ylabel("reported centroid offset (mm)")
    axes[2].set_ylabel("covered-footprint uncertain fraction")
    axes[2].set_ylim(-0.03, 1.03)
    for axis in axes:
        axis.set_xlabel("acquired route distance (mm)")
        axis.set_xticks(CHECKPOINTS_MM)
        axis.grid(alpha=0.25)
    axes[0].legend(fontsize=7, loc="best")
    figure.suptitle(
        "Predictive-loss v3 representative outer-in replays (monitor only)"
    )
    figure.savefig(output_path, dpi=170, bbox_inches="tight")
    plt.close(figure)


def finite(value) -> bool:
    try:
        return np.isfinite(float(value))
    except (TypeError, ValueError):
        return False


def write_readmes(output_dir: Path, rows: list[dict]) -> None:
    final_rows = [row for row in rows if row["distance_mm"] == CHECKPOINTS_MM[-1]]
    table_lines = []
    for row in final_rows:
        offset = (
            "n/a"
            if not finite(row["centroid_offset_mm"])
            else "%.2f" % row["centroid_offset_mm"]
        )
        table_lines.append(
            "| %s | %s | %d | %s | %.3f | %s | %.1f%% | %s |"
            % (
                row["case_id"],
                row["direction"],
                row["angle_deg"],
                "active" if row["force_prior_active"] else "fallback",
                row["mask_f1"],
                offset,
                100.0 * row["covered_uncertain_fraction"],
                "gap" if row["client_reports_gap"] else "good",
            )
        )
    table = "\n".join(table_lines)
    english = f"""# Predictive-Loss v3 Representative Replays

## Immediate Conclusion

Five seen-scan cases were replayed with the latest predictive-loss amplitude
and phase kernels. Every replay conditions only on the acquired outer-in route
prefix and updates at `20/40/60/80 mm`; the dense surface is used only as the
retrospective original-client reference. No early stopping is executed.

The three clear directional cases are reconstructed reasonably by the end of
the route. The small `+Y 4 deg` and challenging `-X 8 deg` cases expose the
failure mode already identified in the aggregate experiment: smooth
amplitude/phase RMSE can improve while the fixed `-1.5` mask misses a small
threshold-level gap. These plots are diagnostics, not independent validation,
because all five scans contributed to kernel tuning.

## Final 80 mm Results

| case | direction | angle | force prior | mask F1 | centroid offset (mm) | covered uncertainty | client output |
|---|---|---:|---|---:|---:|---:|---|
{table}

## How To Read Each Figure

- Column 1 is the complete dense reference and original-client mask.
- Columns 2-5 show the GP after `20`, `40`, `60`, and `80 mm` of the same
  continuous outer-in route.
- Amplitude/phase panels: white dashed contour is the dense reference
  `-1.5` boundary; red contour is the GP-mean boundary.
- Decision panel: blue is definitely good, orange definitely air, and black
  uncertain according to `mean +/- beta*latent_std` for both GPs.
- Cyan `+` is the dense-reference centroid. Red `x` is emitted only when the
  current client gates report a gap; otherwise the panel says `Client=good`.
- `covered U` is uncertainty only inside the 1.5 mm spot footprint of the
  route acquired so far. It is monitor-only and never stops this replay.

## Outputs

- `figures/*_replay.png`: one four-checkpoint analysis per selected scan.
- `figures/representative_replay_summary.png`: F1, centroid offset, and covered
  uncertainty versus route distance.
- `tables/representative_replay_metrics.csv`: numerical values for every case
  and checkpoint.
"""
    chinese = f"""# Predictive-Loss v3 代表性回放

## 一眼结论

这里用最新的 amplitude/phase predictive-loss kernel 回放了 5 个已见扫描。每次 GP
只输入当前已经走过的 outer-in 路线 prefix，并在 `20/40/60/80 mm` 更新；完整 dense
surface 只作为 retrospective original-client reference，完全没有真正提前停止。

三个明显的方向性 gap 在路线末端基本可以重建；小面积 `+Y 4 deg` 和困难的
`-X 8 deg` 则清楚展示了汇总实验已经发现的失败模式：连续 amplitude/phase RMSE
可以改善，但平滑后的数值可能跨不过固定 `-1.5` threshold，从而漏掉小 gap。由于这
5 组数据都参与过 kernel tuning，所以这里只是诊断，不是独立验证。

## 80 mm 最终结果

| case | 方向 | 角度 | force prior | mask F1 | centroid offset (mm) | 已覆盖区域不确定度 | client 输出 |
|---|---|---:|---|---:|---:|---:|---|
{table}

## 每张图怎么看

- 第 1 列是完整 dense reference 和 original-client mask。
- 第 2-5 列依次是同一条连续 outer-in 路线走到 `20/40/60/80 mm` 时的 GP。
- Amplitude/phase 图中，白色虚线是 dense reference 的 `-1.5` 边界，红线是 GP mean
  的边界。
- 决策图中蓝色表示确定 good，橙色表示确定 air，黑色表示两个 GP 根据
  `mean +/- beta*latent_std` 仍然不能确定。
- 青色 `+` 是 dense-reference centroid；只有当前 client gate 确认 gap 时才画红色
  `x`，否则标题显示 `Client=good`。
- `covered U` 只计算当前路线 1.5 mm spot footprint 内的不确定比例，只用于监控，
  不会在这次回放中停止扫描。

## 输出

- `figures/*_replay.png`：每个代表扫描一张四阶段分析图。
- `figures/representative_replay_summary.png`：F1、centroid offset 和已覆盖区域
  uncertainty 随路程变化。
- `tables/representative_replay_metrics.csv`：每个案例、每个 checkpoint 的数值。
"""
    (output_dir / "README.md").write_text(english)
    (output_dir / "README_ZH.md").write_text(chinese)


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--config", type=Path, default=predictive_training.DEFAULT_CONFIG)
    parser.add_argument(
        "--source-result-root",
        type=Path,
        default=predictive_training.DEFAULT_SOURCE_ROOT,
    )
    parser.add_argument("--artifact", type=Path, default=DEFAULT_ARTIFACT)
    parser.add_argument("--output-dir", type=Path, default=DEFAULT_OUTPUT)
    parser.add_argument("--query-spacing-mm", type=float, default=0.5)
    args = parser.parse_args()

    model = AmplitudePhaseModelConfig.load(args.artifact)
    with args.artifact.open() as stream:
        artifact = json.load(stream)
    manifest = route_training.load_manifest(args.config)
    records = route_training.load_records(manifest, args.source_result_root)
    selected = select_records(records)
    bounds = tuple(
        float(value) for value in manifest["route"]["full_prediction_bounds_mm"]
    )
    _, _, query, shape = route_training.query_grid(bounds, args.query_spacing_mm)
    kernels = {}
    means = {}
    for feature in route_training.FEATURES:
        kernels[feature], means[feature] = predictive_training.artifact_parameters(
            artifact, feature
        )
    betas = {
        "amplitude_error_log": model.amplitude.beta,
        "phase_error_log": model.phase.beta,
    }

    output_dir = args.output_dir.resolve()
    figure_dir = output_dir / "figures"
    table_dir = output_dir / "tables"
    figure_dir.mkdir(parents=True, exist_ok=True)
    table_dir.mkdir(parents=True, exist_ok=True)
    all_rows = []
    for index, (spec, record) in enumerate(selected, start=1):
        print(
            "[replay %d/%d] %s %s %d deg"
            % (index, len(selected), spec["case_id"], spec["direction"], record.angle_deg)
        )
        truth, rows, payloads = replay_case(
            spec,
            record,
            query,
            shape,
            bounds,
            kernels,
            means,
            betas,
            artifact,
        )
        all_rows.extend(rows)
        plot_case(
            spec,
            record,
            truth,
            payloads,
            query,
            shape,
            bounds,
            model.base_threshold,
            figure_dir / (spec["case_id"] + "_replay.png"),
        )
    write_csv(table_dir / "representative_replay_metrics.csv", all_rows)
    plot_summary(all_rows, figure_dir / "representative_replay_summary.png")
    write_readmes(output_dir, all_rows)
    metadata = {
        "artifact": str(args.artifact.resolve()),
        "artifact_name": model.artifact_name,
        "source_result_root": str(args.source_result_root.resolve()),
        "case_specs": list(CASE_SPECS),
        "checkpoints_mm": list(CHECKPOINTS_MM),
        "query_shape": list(shape),
        "force_mode": "runtime_force_with_quality_fallback",
        "early_stop_executed": False,
        "validation_status": "seen_scan_replay_not_generalization",
    }
    (output_dir / "run_metadata.json").write_text(
        json.dumps(metadata, indent=2) + "\n"
    )
    print("Representative replay figures written to %s" % output_dir)


if __name__ == "__main__":
    main()
