#!/usr/bin/env python3
"""Animate the GP outer-in early-stop replay on table_scan2 (0-20 deg, 4 deg steps).

Replays the already-deployed amplitude/phase GP kernel (trained_table_gp_kernel.json /
final_deployment_gp_parameters.json) checkpoint-by-checkpoint along the same outer-in
route used in run_table_scan_gp_experiment.py, for every table_scan2 acquisition angle
(0/4/8/12/16/20 deg) and every synthetic rotation direction (-Y/-X/+Y/+X, only -Y is a
physically measured tilt). No new GP/centroid/stopping logic is introduced here: this
script is a visualization layer over checkpoint_prediction(), apply_early_stop_policy(),
and feature_confidence_maps(), all imported unmodified from the existing scripts.

Two independent stopping criteria already implemented elsewhere in this codebase are
both shown: the probability + centroid-stability "balanced" policy, and the confidence-
bound (mean +/- beta*std) uncertainty-fraction<=0.5 rule. Neither is executed for real;
the full route is always replayed, and both stop points are only marked/flagged.

The 3 table_scan2 angles excluded from GP training/evaluation (0/4/8 deg, see
hospital_airgap_gp/configs/table_scan_exclusions.json) are included here for diagnostic
purposes and clearly flagged on screen -- they are NOT part of the deployed kernel's
training data, so predictions there are out-of-distribution.
"""

import argparse
import csv
import json
import pickle
import random
import shutil
import sys
from dataclasses import replace
from pathlib import Path

import matplotlib

matplotlib.use("Agg")
import matplotlib.animation as animation
import matplotlib.pyplot as plt
from matplotlib.colors import ListedColormap
from matplotlib.lines import Line2D
from matplotlib.patches import Patch
import numpy as np

PROJECT_ROOT = Path(__file__).resolve().parents[2]
SCRIPT_DIR = Path(__file__).resolve().parent
if str(SCRIPT_DIR) not in sys.path:
    sys.path.insert(0, str(SCRIPT_DIR))

from compare_original_client_outer_in import (  # noqa: E402
    rectangular_spiral_vertices,
    sample_polyline,
)
from run_table_scan_gp_experiment import (  # noqa: E402
    POLICIES,
    SurfaceRecord,
    apply_early_stop_policy,
    checkpoint_prediction,
    field_descriptor,
    interpolate_waveforms_first,
    route_budgets,
    write_csv,
)
from run_directional_uncertainty_experiment import (  # noqa: E402
    feature_confidence_maps,
    rotate_surface_record,
    select_uncertainty_stop,
)
from plot_table_scan_surfaces import load_table_scan  # noqa: E402


DEFAULT_SOURCE_RESULTS = (
    PROJECT_ROOT
    / "hospital_airgap_gp"
    / "results"
    / "table_scan_gp_outer_in_qc_filtered"
)
DEFAULT_DEPLOYMENT_ARTIFACT = (
    PROJECT_ROOT
    / "hospital_airgap_gp"
    / "results"
    / "directional_uncertainty_stop"
    / "final_deployment_gp_parameters.json"
)
DEFAULT_OUTPUT_DIR = (
    PROJECT_ROOT
    / "hospital_airgap_gp"
    / "results"
    / "table_scan2_early_stop_replay"
)
ALL_ANGLES = (0, 4, 8, 12, 16, 20)
QC_EXCLUDED_ANGLES = (0, 4, 8)
# (direction label, quarter turns, filename slug); only -Y is physically measured.
DIRECTIONS = (
    ("-Y", 0, "negY"),
    ("-X", 1, "negX"),
    ("+Y", 2, "posY"),
    ("+X", 3, "posX"),
)
FEATURES = ("amplitude_error_log", "phase_error_log")
# New physical scan batches (not table_scan2, no rotation augmentation, no QC manifest).
DEFAULT_RAW_SCAN_DIRS = (
    PROJECT_ROOT / "scan_aroundy_ap_towards+x",
    PROJECT_ROOT / "scan_aroundy_ap_towards-x",
    PROJECT_ROOT / "scan_aroundx_ap_towards+y",
)


# ---------------------------------------------------------------------------
# Data loading
# ---------------------------------------------------------------------------


def load_table_scan2_records(source_results):
    """Load every table_scan2 preprocessed surface, including QC-excluded ones."""
    records = []
    surface_dir = Path(source_results) / "preprocessed_surfaces"
    for path in sorted(surface_dir.glob("table_scan2__*__surface.npz")):
        with np.load(path, allow_pickle=False) as data:
            source_file = Path(str(data["source_file"].item()))
            records.append(
                SurfaceRecord(
                    scan_id=source_file.stem,
                    source_group=str(data["source_group"].item()),
                    source_path=source_file,
                    angle_deg=float(data["angle_deg"].item()),
                    x_axis=np.asarray(data["x_axis"], dtype=np.float64),
                    y_axis=np.asarray(data["y_axis"], dtype=np.float64),
                    amplitude_error_log=np.asarray(
                        data["amplitude_error_log"], dtype=np.float64
                    ),
                    phase_error_log=np.asarray(
                        data["phase_error_log"], dtype=np.float64
                    ),
                    severity=np.asarray(data["severity"], dtype=np.float64),
                    air_mask=np.asarray(data["air_mask"], dtype=bool),
                    linear_valid_mask=np.asarray(
                        data["linear_valid_mask"], dtype=bool
                    ),
                    surface_path=path,
                )
            )
    records.sort(key=lambda item: item.angle_deg)
    if len(records) != 6:
        raise RuntimeError(
            f"expected 6 table_scan2 surfaces, found {len(records)} in {surface_dir}"
        )
    return records


def load_quality_flags(source_results):
    path = Path(source_results) / "tables" / "quality_excluded.csv"
    flags = {}
    with path.open(newline="") as stream:
        for row in csv.DictReader(stream):
            if row["source_group"] != "table_scan2":
                continue
            flags[int(round(float(row["angle_deg"])))] = {
                "scan_id": row["scan_id"],
                "reason": row["reason"],
                "evidence": row["evidence"],
            }
    return flags


def _record_from_raw_npz(path):
    scan, metadata = load_table_scan(path)
    if scan is None:
        print(f"skipping {path.name}: missing keys {metadata['missing_keys']}")
        return None
    surface = interpolate_waveforms_first(scan, grid_spacing_mm=0.5)
    return SurfaceRecord(
        scan_id=path.stem,
        source_group=path.parent.name,
        source_path=path,
        angle_deg=float(scan["angle_deg"]),
        x_axis=surface["x_axis"],
        y_axis=surface["y_axis"],
        amplitude_error_log=surface["amplitude_error_log"],
        phase_error_log=surface["phase_error_log"],
        severity=surface["severity"],
        air_mask=surface["air_mask"],
        linear_valid_mask=surface["linear_valid_mask"],
        surface_path=path,
    )


def load_raw_scan_files(paths):
    """Load specific raw *_thz.npz files directly (no preprocessed_surfaces cache)."""
    records = []
    for path in paths:
        record = _record_from_raw_npz(Path(path))
        if record is not None:
            records.append(record)
    return records


def load_raw_scan_dirs(folders, sample_per_folder, seed):
    """Randomly sample raw *_thz.npz files from each folder and load them."""
    rng = random.Random(seed)
    records = []
    for folder in folders:
        folder = Path(folder)
        files = sorted(folder.glob("*_thz.npz"))
        if not files:
            print(f"warning: no *_thz.npz files found in {folder}")
            continue
        picks = (
            files
            if sample_per_folder is None or sample_per_folder >= len(files)
            else sorted(rng.sample(files, sample_per_folder))
        )
        records.extend(load_raw_scan_files(picks))
    return records


def load_deployment_kernel(path):
    artifact = json.loads(Path(path).read_text())
    parameters = artifact["kernels"]
    defaults = {
        "base_threshold": float(artifact["original_client_rule"]["base_threshold"]),
        "beta_amplitude": float(artifact["uncertainty"]["beta_amplitude"]),
        "beta_phase": float(artifact["uncertainty"]["beta_phase"]),
        "uncertainty_threshold": float(
            artifact["uncertainty"]["candidate_uncertain_grid_fraction_threshold"]
        ),
    }
    return artifact, parameters, defaults


# ---------------------------------------------------------------------------
# Rotation sweep
# ---------------------------------------------------------------------------


def build_direction_record(record, direction_label, quarter_turns):
    if quarter_turns == 0:
        rotated = record
    else:
        rotated = rotate_surface_record(record, quarter_turns)
    return replace(rotated, scan_id=f"{record.scan_id}__dir{direction_label}")


# ---------------------------------------------------------------------------
# Fine-grained checkpoint replay
# ---------------------------------------------------------------------------


def run_animation_replay(
    record,
    parameters,
    *,
    pitch_mm,
    route_spacing_mm,
    checkpoint_step_mm,
    max_observations,
    base_threshold,
    beta_amplitude,
    beta_phase,
):
    xx, yy = np.meshgrid(record.x_axis, record.y_axis)
    query_coords = np.column_stack([xx.ravel(), yy.ravel()])
    true_amplitude = record.amplitude_error_log.ravel()
    true_phase = record.phase_error_log.ravel()
    true_mask = (true_amplitude <= base_threshold) | (true_phase <= base_threshold)
    true_descriptor = field_descriptor(query_coords, true_mask)

    bounds = (
        float(record.x_axis[0]),
        float(record.x_axis[-1]),
        float(record.y_axis[0]),
        float(record.y_axis[-1]),
    )
    vertices = rectangular_spiral_vertices(bounds, pitch_mm)
    route_points, cumulative_distance = sample_polyline(vertices, route_spacing_mm)

    from run_table_scan_gp_experiment import sample_surface, surface_interpolator

    amplitude_route = sample_surface(
        surface_interpolator(record, "amplitude_error_log"), route_points
    )
    phase_route = sample_surface(
        surface_interpolator(record, "phase_error_log"), route_points
    )

    budgets = route_budgets(float(cumulative_distance[-1]), checkpoint_step_mm)
    rows = []
    payloads = {}
    for checkpoint_index, budget in enumerate(budgets, start=1):
        row, payload = checkpoint_prediction(
            record,
            route_points,
            cumulative_distance,
            budget,
            query_coords,
            true_amplitude,
            true_phase,
            true_descriptor,
            amplitude_route,
            phase_route,
            parameters,
            "tuned",
            max_observations,
            base_threshold,
        )
        row["checkpoint_index"] = checkpoint_index
        row["checkpoint"] = (
            "full"
            if budget >= cumulative_distance[-1] - 1e-6
            else str(int(round(budget)))
        )
        maps = feature_confidence_maps(payload, beta_amplitude, base_threshold, beta_phase)
        row["uncertainty_fraction"] = float(np.mean(maps["uncertain"]))
        rows.append(row)
        payloads[checkpoint_index] = {
            "amplitude_mean": payload["amplitude_mean"],
            "phase_mean": payload["phase_mean"],
            "air_probability": payload["air_probability"],
            "probability_mask": payload["probability_mask"],
            "predicted_centroid": payload["predicted_descriptor"]["centroid"],
            "model_points": payload["model_points"],
        }

    context = {
        "shape": xx.shape,
        "x_axis": record.x_axis,
        "y_axis": record.y_axis,
        "true_amplitude": true_amplitude,
        "true_phase": true_phase,
        "true_mask": true_mask,
        "true_descriptor": true_descriptor,
        "route_points": route_points,
        "cumulative_distance": cumulative_distance,
    }
    return rows, payloads, context


# ---------------------------------------------------------------------------
# Stop-point computation
# ---------------------------------------------------------------------------


def compute_stops(rows, policy, uncertainty_threshold):
    return {
        "balanced": apply_early_stop_policy(rows, policy),
        "uncertainty": select_uncertainty_stop(rows, uncertainty_threshold),
    }


def stop_distance_mm(stops, key):
    if key == "balanced":
        return float(stops["balanced"]["selected_distance_mm"])
    return float(stops["uncertainty"]["distance_mm"])


def stop_checkpoint_index(stops, key):
    if key == "balanced":
        return int(stops["balanced"]["selected_checkpoint_index"])
    return int(stops["uncertainty"]["checkpoint_index"])


# ---------------------------------------------------------------------------
# Trace caching
# ---------------------------------------------------------------------------


def trace_path(traces_dir, angle_deg, slug):
    return Path(traces_dir) / f"table_scan2_{int(round(angle_deg)):03d}deg_{slug}.pkl"


def save_trace(path, record, rows, payloads, context, stops):
    path = Path(path)
    path.parent.mkdir(parents=True, exist_ok=True)
    with path.open("wb") as stream:
        pickle.dump(
            {
                "record": record,
                "rows": rows,
                "payloads": payloads,
                "context": context,
                "stops": stops,
            },
            stream,
            protocol=pickle.HIGHEST_PROTOCOL,
        )


def load_trace(path):
    with Path(path).open("rb") as stream:
        data = pickle.load(stream)
    return data["record"], data["rows"], data["payloads"], data["context"], data["stops"]


# ---------------------------------------------------------------------------
# Frame rendering
# ---------------------------------------------------------------------------


def _route_segments(route_points, cumulative_distance, current_distance, earliest_stop_distance):
    prefix_mask = cumulative_distance <= current_distance + 1e-9
    prefix = route_points[prefix_mask]
    prefix_cumulative = cumulative_distance[prefix_mask]
    solid_mask = prefix_cumulative <= earliest_stop_distance + 1e-9
    return prefix[solid_mask], prefix[~solid_mask]


def _field_panel(
    axis,
    xx,
    yy,
    field,
    vmin,
    vmax,
    mask,
    title,
    route_full=None,
    route_solid=None,
    route_dashed=None,
    reference_centroid=None,
    predicted_centroid=None,
    observed_points=None,
):
    image = axis.pcolormesh(
        xx, yy, field, shading="auto", cmap="magma_r", vmin=vmin, vmax=vmax
    )
    axis.contour(xx, yy, mask.astype(float), levels=[0.5], colors="cyan", linewidths=1.0)
    if route_full is not None:
        axis.plot(route_full[:, 0], route_full[:, 1], color="white", alpha=0.2, linewidth=0.6)
    if route_solid is not None and len(route_solid):
        axis.plot(route_solid[:, 0], route_solid[:, 1], color="#00e5ff", linewidth=1.3)
    if route_dashed is not None and len(route_dashed):
        axis.plot(
            route_dashed[:, 0], route_dashed[:, 1],
            color="#00e5ff", linewidth=1.0, linestyle="--", alpha=0.55,
        )
    if observed_points is not None and len(observed_points):
        recency = np.linspace(0.0, 1.0, len(observed_points))
        axis.scatter(
            observed_points[:, 0], observed_points[:, 1],
            c=recency, cmap="plasma", s=7, linewidths=0, zorder=4,
        )
    if reference_centroid is not None:
        axis.scatter(
            reference_centroid[0], reference_centroid[1],
            marker="X", c="#00e5ff", edgecolors="black", s=120, zorder=6,
        )
    if predicted_centroid is not None:
        axis.scatter(
            predicted_centroid[0], predicted_centroid[1],
            marker="*", c="white", edgecolors="black", s=160, zorder=7,
        )
        if reference_centroid is not None:
            delta = np.asarray(predicted_centroid) - np.asarray(reference_centroid)
            axis.arrow(
                reference_centroid[0], reference_centroid[1], delta[0], delta[1],
                color="#00e5ff", width=0.03, head_width=0.35,
                length_includes_head=True, zorder=5,
            )
    axis.set_title(title, fontsize=10)
    axis.set_aspect("equal", adjustable="box")
    return image


def draw_frame(
    figure,
    record,
    context,
    checkpoint_index,
    rows,
    payloads,
    stops,
    qc_entry,
    direction_label,
    uncertainty_threshold,
    synthetic_direction=None,
):
    if synthetic_direction is None:
        synthetic_direction = direction_label != "-Y"
    figure.clear()
    axes = figure.subplots(2, 3)
    ref_amp_axis, ref_phase_axis, progress_axis = axes[0]
    pred_amp_axis, pred_phase_axis, detection_axis = axes[1]

    xx, yy = np.meshgrid(record.x_axis, record.y_axis)
    shape = xx.shape
    row = rows[checkpoint_index - 1]
    payload = payloads[checkpoint_index]

    true_amp = context["true_amplitude"].reshape(shape)
    true_phase = context["true_phase"].reshape(shape)
    true_mask = context["true_mask"].reshape(shape)
    pred_amp = payload["amplitude_mean"].reshape(shape)
    pred_phase = payload["phase_mean"].reshape(shape)
    predicted_mask = payload["probability_mask"].reshape(shape)

    amp_vmin, amp_vmax = np.percentile(
        np.concatenate([true_amp.ravel(), pred_amp.ravel()]), [1, 99]
    )
    phase_vmin, phase_vmax = np.percentile(
        np.concatenate([true_phase.ravel(), pred_phase.ravel()]), [1, 99]
    )

    reference_centroid = context["true_descriptor"]["centroid"]
    predicted_centroid = payload["predicted_centroid"]
    current_distance = float(row["distance_mm"])
    earliest_stop = min(stop_distance_mm(stops, "balanced"), stop_distance_mm(stops, "uncertainty"))
    route_solid, route_dashed = _route_segments(
        context["route_points"], context["cumulative_distance"], current_distance, earliest_stop
    )

    ref_amp_image = _field_panel(
        ref_amp_axis, xx, yy, true_amp, amp_vmin, amp_vmax, true_mask,
        "Reference amplitude_error_log (complete surface)",
        route_full=context["route_points"], route_solid=route_solid, route_dashed=route_dashed,
        reference_centroid=reference_centroid,
    )
    figure.colorbar(ref_amp_image, ax=ref_amp_axis, fraction=0.046, pad=0.04)

    ref_phase_image = _field_panel(
        ref_phase_axis, xx, yy, true_phase, phase_vmin, phase_vmax, true_mask,
        "Reference phase_error_log (complete surface)",
        route_full=context["route_points"], route_solid=route_solid, route_dashed=route_dashed,
        reference_centroid=reference_centroid,
    )
    figure.colorbar(ref_phase_image, ax=ref_phase_axis, fraction=0.046, pad=0.04)

    pred_amp_image = _field_panel(
        pred_amp_axis, xx, yy, pred_amp, amp_vmin, amp_vmax, predicted_mask,
        f"GP amplitude posterior mean @ {current_distance:.0f} mm",
        reference_centroid=reference_centroid, predicted_centroid=predicted_centroid,
        observed_points=payload["model_points"],
    )
    figure.colorbar(pred_amp_image, ax=pred_amp_axis, fraction=0.046, pad=0.04)

    pred_phase_image = _field_panel(
        pred_phase_axis, xx, yy, pred_phase, phase_vmin, phase_vmax, predicted_mask,
        f"GP phase posterior mean @ {current_distance:.0f} mm",
        reference_centroid=reference_centroid, predicted_centroid=predicted_centroid,
        observed_points=payload["model_points"],
    )
    figure.colorbar(pred_phase_image, ax=pred_phase_axis, fraction=0.046, pad=0.04)

    detection_cmap = ListedColormap(["#2ca02c", "#d62728"])  # green=good contact, red=air detected
    detection_axis.pcolormesh(
        xx, yy, predicted_mask.astype(float), shading="auto", cmap=detection_cmap, vmin=0, vmax=1
    )
    detection_axis.contour(
        xx, yy, true_mask.astype(float), levels=[0.5], colors="#00e5ff", linewidths=1.4, linestyles="--"
    )
    if reference_centroid is not None:
        detection_axis.scatter(reference_centroid[0], reference_centroid[1], marker="X",
                                c="#00e5ff", edgecolors="black", s=120, zorder=6)
    if predicted_centroid is not None:
        detection_axis.scatter(predicted_centroid[0], predicted_centroid[1], marker="*",
                                c="white", edgecolors="black", s=160, zorder=7)
    detection_axis.set_title("GP gap detection (binary, amp OR phase <= threshold)", fontsize=9)
    detection_axis.set_aspect("equal", adjustable="box")
    detection_axis.legend(
        handles=[
            Patch(facecolor="#2ca02c", label="good contact"),
            Patch(facecolor="#d62728", label="air gap detected"),
            Line2D([0], [0], color="#00e5ff", linestyle="--", linewidth=1.4, label="reference boundary"),
        ],
        loc="lower left", fontsize=6,
    )

    ordered = rows[:checkpoint_index]
    distances = [float(item["distance_mm"]) for item in ordered]

    def offsets(field):
        return [float(item[field]) if item[field] != "" else np.nan for item in ordered]

    progress_axis.plot(distances, offsets("centroid_offset_x_mm"), "o-", markersize=3, label="dx")
    progress_axis.plot(distances, offsets("centroid_offset_y_mm"), "s-", markersize=3, label="dy")
    progress_axis.plot(distances, offsets("centroid_offset_distance_mm"), "^-", markersize=3, label="offset distance")
    progress_axis.axhline(0.0, color="gray", linewidth=0.8)
    progress_axis.axvline(
        stop_distance_mm(stops, "balanced"), color="tab:red", linestyle="--", linewidth=1.3,
        label=f"balanced stop ({stop_distance_mm(stops, 'balanced'):.0f} mm)",
    )
    progress_axis.axvline(
        stop_distance_mm(stops, "uncertainty"), color="tab:purple", linestyle=":", linewidth=1.3,
        label=f"UCB stop ({stop_distance_mm(stops, 'uncertainty'):.0f} mm)",
    )
    progress_axis.set_xlim(0, float(context["cumulative_distance"][-1]))
    progress_axis.set_xlabel("Outer-in route distance (mm)")
    progress_axis.set_ylabel("Centroid offset (mm)")
    progress_axis.set_title("GP centroid offset from reference", fontsize=10)
    progress_axis.grid(alpha=0.25)
    progress_axis.legend(fontsize=7, loc="upper right")

    for axis in (ref_amp_axis, ref_phase_axis, pred_amp_axis, pred_phase_axis, detection_axis):
        axis.set_xlim(record.x_axis[0], record.x_axis[-1])
        axis.set_ylim(record.y_axis[0], record.y_axis[-1])
        axis.set_xlabel("Stage x (mm)", fontsize=8)
        axis.set_ylabel("Stage y (mm)", fontsize=8)

    stop_labels = []
    if current_distance >= stop_distance_mm(stops, "balanced") - 1e-6:
        stop_labels.append(
            f"STOPPED HERE -- balanced policy ({stop_distance_mm(stops, 'balanced'):.0f} mm) -- continuing for comparison"
        )
    if current_distance >= stop_distance_mm(stops, "uncertainty") - 1e-6:
        stop_labels.append(
            f"STOPPED HERE -- UCB uncertainty<={uncertainty_threshold:g} "
            f"({stop_distance_mm(stops, 'uncertainty'):.0f} mm) -- continuing for comparison"
        )

    header_lines = []
    if qc_entry is not None:
        header_lines.append("QC-EXCLUDED -- DIAGNOSTIC ONLY (out of training set)")
        header_lines.append(qc_entry["evidence"])
    if synthetic_direction:
        header_lines.append(
            f"SYNTHETIC DIRECTION {direction_label} -- deterministic rotation, "
            "not an independent physical acquisition"
        )
    header_lines.extend(stop_labels)
    header_lines.append(
        f"{record.source_group} {record.scan_id} | angle={record.angle_deg:g} deg | "
        f"{direction_label} | distance {current_distance:.1f} / "
        f"{float(context['cumulative_distance'][-1]):.1f} mm"
    )
    if qc_entry is not None:
        header_color = "#b30000"
    elif synthetic_direction:
        header_color = "#7a4a00"
    elif stop_labels:
        header_color = "#1a1a66"
    else:
        header_color = "black"
    figure.suptitle(
        "\n".join(header_lines), fontsize=10, color=header_color, fontweight="bold"
    )


# ---------------------------------------------------------------------------
# Video writer
# ---------------------------------------------------------------------------


def build_animation(record, context, rows, payloads, stops, qc_entry, direction_label,
                     uncertainty_threshold, output_path, fps, dpi, synthetic_direction=None):
    figure = plt.figure(figsize=(16, 10), constrained_layout=True)

    def update(frame_index):
        checkpoint_index = frame_index + 1
        draw_frame(
            figure, record, context, checkpoint_index, rows, payloads, stops,
            qc_entry, direction_label, uncertainty_threshold, synthetic_direction,
        )
        return []

    movie = animation.FuncAnimation(figure, update, frames=len(rows), blit=False)
    writer = animation.FFMpegWriter(
        fps=fps, codec="libx264", bitrate=2600, extra_args=["-pix_fmt", "yuv420p"]
    )
    output_path = Path(output_path)
    output_path.parent.mkdir(parents=True, exist_ok=True)
    movie.save(output_path, writer=writer, dpi=dpi)
    plt.close(figure)


# ---------------------------------------------------------------------------
# Static aggregate figures
# ---------------------------------------------------------------------------


def plot_amplitude_phase_at_stop_grid(cases, output_path):
    valid = [case for case in cases if case["direction_label"] == "-Y"]
    valid.sort(key=lambda case: case["record"].angle_deg)
    figure, axes = plt.subplots(4, len(valid), figsize=(3.1 * len(valid), 11), constrained_layout=True)
    for column, case in enumerate(valid):
        record = case["record"]
        context = case["context"]
        stops = case["stops"]
        rows = case["rows"]
        payloads = case["payloads"]
        checkpoint_index = int(stops["balanced"]["selected_checkpoint_index"])
        payload = payloads[checkpoint_index]
        shape = (len(record.y_axis), len(record.x_axis))
        xx, yy = np.meshgrid(record.x_axis, record.y_axis)

        panels = [
            (context["true_amplitude"].reshape(shape), "Ref amplitude"),
            (context["true_phase"].reshape(shape), "Ref phase"),
            (payload["amplitude_mean"].reshape(shape), "GP amplitude @ stop"),
            (payload["phase_mean"].reshape(shape), "GP phase @ stop"),
        ]
        for row_index, (field, label) in enumerate(panels):
            axis = axes[row_index, column]
            axis.pcolormesh(xx, yy, field, shading="auto", cmap="magma_r")
            axis.set_aspect("equal", adjustable="box")
            axis.set_xticks([])
            axis.set_yticks([])
            if row_index == 0:
                title = f"{record.angle_deg:g} deg"
                axis.set_title(title, fontsize=10)
            if column == 0:
                axis.set_ylabel(label, fontsize=8)
            qc_excluded = int(round(record.angle_deg)) in QC_EXCLUDED_ANGLES
            if qc_excluded:
                for spine in axis.spines.values():
                    spine.set_edgecolor("#b30000")
                    spine.set_linewidth(2.5)
        _ = rows
    figure.suptitle(
        "Reference vs. GP-at-balanced-stop amplitude/phase fields, all table_scan2 angles "
        "(-Y direction; red border = QC-excluded)",
        fontsize=12,
    )
    output_path = Path(output_path)
    output_path.parent.mkdir(parents=True, exist_ok=True)
    figure.savefig(output_path, dpi=160, bbox_inches="tight")
    plt.close(figure)


def plot_centroid_convergence_overlay(checkpoint_rows, output_path):
    figure, axis = plt.subplots(figsize=(10, 6.5), constrained_layout=True)
    groups = {}
    for row in checkpoint_rows:
        key = (row["angle_deg"], row["direction"])
        groups.setdefault(key, []).append(row)
    palette = plt.get_cmap("tab20")
    for index, (key, group) in enumerate(sorted(groups.items())):
        angle_deg, direction = key
        group.sort(key=lambda item: int(item["checkpoint_index"]))
        distances = [float(item["distance_mm"]) for item in group]
        offsets = [
            float(item["centroid_offset_distance_mm"]) if item["centroid_offset_distance_mm"] != "" else np.nan
            for item in group
        ]
        qc_excluded = group[0]["qc_excluded"] == "1" or group[0]["qc_excluded"] is True
        axis.plot(
            distances, offsets,
            color=palette(index % 20),
            linestyle="--" if qc_excluded else "-",
            linewidth=1.1, alpha=0.85,
            label=f"{angle_deg:g} deg {direction}",
        )
    axis.set_xlabel("Outer-in route distance (mm)")
    axis.set_ylabel("Centroid offset distance from reference (mm)")
    axis.set_title("Centroid convergence, all table_scan2 angles x directions (dashed = QC-excluded)")
    axis.grid(alpha=0.25)
    axis.legend(fontsize=6, ncol=3, loc="upper right")
    output_path = Path(output_path)
    output_path.parent.mkdir(parents=True, exist_ok=True)
    figure.savefig(output_path, dpi=160, bbox_inches="tight")
    plt.close(figure)


def plot_saved_distance_by_criterion(stop_rows, output_path):
    figure, axis = plt.subplots(figsize=(11, 6), constrained_layout=True)
    angles = sorted({float(row["angle_deg"]) for row in stop_rows})
    present_directions = {row["direction"] for row in stop_rows}
    directions = [item[0] for item in DIRECTIONS if item[0] in present_directions]
    criteria = ("balanced", "uncertainty")
    bar_slots = len(directions) * len(criteria)
    width = min(0.8 / max(bar_slots, 1), 0.12)
    for direction_index, direction in enumerate(directions):
        for criterion_index, criterion in enumerate(criteria):
            values = []
            for angle in angles:
                match = [
                    row for row in stop_rows
                    if float(row["angle_deg"]) == angle
                    and row["direction"] == direction
                    and row["criterion"] == criterion
                ]
                values.append(float(match[0]["saved_distance_fraction"]) if match else np.nan)
            slot = direction_index * len(criteria) + criterion_index
            offset = (slot - (bar_slots - 1) / 2.0) * width
            positions = [angle + offset for angle in angles]
            axis.bar(positions, values, width=width, label=f"{direction} {criterion}")
    axis.set_xticks(angles)
    axis.set_xlabel("table_scan2 angle (deg)")
    axis.set_ylabel("Saved route distance fraction")
    axis.set_title("Route distance saved by stop criterion, per angle and direction")
    axis.set_ylim(0, 1.0)
    axis.grid(axis="y", alpha=0.25)
    axis.legend(fontsize=6, ncol=4, loc="upper right")
    output_path = Path(output_path)
    output_path.parent.mkdir(parents=True, exist_ok=True)
    figure.savefig(output_path, dpi=160, bbox_inches="tight")
    plt.close(figure)


def plot_qc_diagnostic(records, quality_flags, output_path):
    valid_angles = [angle for angle in ALL_ANGLES if angle not in QC_EXCLUDED_ANGLES]
    excluded_records = [r for r in records if int(round(r.angle_deg)) in QC_EXCLUDED_ANGLES]
    valid_records = [r for r in records if int(round(r.angle_deg)) in valid_angles]
    excluded_records.sort(key=lambda r: r.angle_deg)
    valid_records.sort(key=lambda r: r.angle_deg)

    figure, axes = plt.subplots(2, 3, figsize=(13, 8), constrained_layout=True)
    for column, record in enumerate(excluded_records):
        axis = axes[0, column]
        xx, yy = np.meshgrid(record.x_axis, record.y_axis)
        axis.pcolormesh(xx, yy, record.amplitude_error_log, shading="auto", cmap="magma_r")
        axis.set_aspect("equal", adjustable="box")
        entry = quality_flags.get(int(round(record.angle_deg)), {})
        axis.set_title(f"{record.angle_deg:g} deg (QC-excluded)\n{entry.get('evidence', '')[:60]}...", fontsize=7)
        for spine in axis.spines.values():
            spine.set_edgecolor("#b30000")
            spine.set_linewidth(2.0)
    for column, record in enumerate(valid_records):
        axis = axes[1, column]
        xx, yy = np.meshgrid(record.x_axis, record.y_axis)
        axis.pcolormesh(xx, yy, record.amplitude_error_log, shading="auto", cmap="magma_r")
        axis.set_aspect("equal", adjustable="box")
        axis.set_title(f"{record.angle_deg:g} deg (valid)", fontsize=8)
    figure.suptitle("QC-excluded vs. valid table_scan2 angles: raw amplitude_error_log surfaces", fontsize=12)
    output_path = Path(output_path)
    output_path.parent.mkdir(parents=True, exist_ok=True)
    figure.savefig(output_path, dpi=160, bbox_inches="tight")
    plt.close(figure)


# ---------------------------------------------------------------------------
# Tables
# ---------------------------------------------------------------------------


CHECKPOINT_FIELDS = [
    "scan_id", "source_group", "angle_deg", "direction", "qc_excluded",
    "checkpoint_index", "checkpoint", "distance_mm", "route_length_mm",
    "distance_fraction", "model_observations", "observed_air_points",
    "maximum_air_probability", "uncertainty_fraction",
    "reference_label", "predicted_label", "binary_correct", "exact_label_correct",
    "centroid_offset_x_mm", "centroid_offset_y_mm", "centroid_offset_distance_mm",
    "reference_centroid_x_mm", "reference_centroid_y_mm",
    "predicted_centroid_x_mm", "predicted_centroid_y_mm",
    "mask_iou", "is_balanced_stop_checkpoint", "is_uncertainty_stop_checkpoint",
]


def annotate_checkpoint_rows(record, rows, stops, direction_label, qc_excluded):
    balanced_index = stop_checkpoint_index(stops, "balanced")
    uncertainty_index = stop_checkpoint_index(stops, "uncertainty")
    annotated = []
    for row in rows:
        entry = {field: row.get(field, "") for field in CHECKPOINT_FIELDS}
        entry["direction"] = direction_label
        entry["qc_excluded"] = "1" if qc_excluded else "0"
        entry["is_balanced_stop_checkpoint"] = "1" if int(row["checkpoint_index"]) == balanced_index else "0"
        entry["is_uncertainty_stop_checkpoint"] = "1" if int(row["checkpoint_index"]) == uncertainty_index else "0"
        annotated.append(entry)
    return annotated


def flatten_stop_rows(record, stops, direction_label, qc_excluded):
    flattened = []
    for criterion in ("balanced", "uncertainty"):
        stop = stops[criterion]
        if criterion == "balanced":
            selected_distance = float(stop["selected_distance_mm"])
            route_length = float(stop["route_length_mm"])
            saved_fraction = float(stop["saved_distance_fraction"])
            centroid_offset = stop["centroid_error_mm"]
            reference_label = stop["reference_label"]
            predicted_label = stop["selected_label"]
        else:
            selected_distance = float(stop["distance_mm"])
            route_length = float(stop["route_length_mm"])
            saved_fraction = float(stop["saved_distance_fraction"])
            centroid_offset = stop.get("centroid_offset_distance_mm", "")
            reference_label = stop["reference_label"]
            predicted_label = stop["predicted_label"]
        flattened.append(
            {
                "angle_deg": record.angle_deg,
                "direction": direction_label,
                "qc_excluded": "1" if qc_excluded else "0",
                "criterion": criterion,
                "selected_distance_mm": selected_distance,
                "route_length_mm": route_length,
                "saved_distance_fraction": saved_fraction,
                "centroid_offset_distance_mm": centroid_offset,
                "reference_label": reference_label,
                "predicted_label": predicted_label,
            }
        )
    return flattened


# ---------------------------------------------------------------------------
# Main
# ---------------------------------------------------------------------------


def resolve_angles(spec):
    return sorted(int(value) for value in spec.split(","))


def resolve_directions(spec):
    if spec is None:
        return list(DIRECTIONS)
    requested = {token.strip() for token in spec.split(",")}
    return [item for item in DIRECTIONS if item[0] in requested]


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--source-results", default=str(DEFAULT_SOURCE_RESULTS))
    parser.add_argument("--deployment-artifact", default=str(DEFAULT_DEPLOYMENT_ARTIFACT))
    parser.add_argument("--output-dir", default=str(DEFAULT_OUTPUT_DIR))
    parser.add_argument("--angles", default="0,4,8,12,16,20")
    parser.add_argument("--directions", default=None, help="Comma-separated subset of -Y,-X,+Y,+X")
    parser.add_argument("--pitch-mm", type=float, default=4.0)
    parser.add_argument("--route-spacing-mm", type=float, default=0.5)
    parser.add_argument("--checkpoint-step-mm", type=float, default=2.0)
    parser.add_argument("--max-observations", type=int, default=192)
    parser.add_argument("--stop-policy", choices=["permissive", "balanced", "conservative"], default="balanced")
    parser.add_argument("--base-threshold", type=float, default=None)
    parser.add_argument("--uncertainty-threshold", type=float, default=None)
    parser.add_argument("--beta-amplitude", type=float, default=None)
    parser.add_argument("--beta-phase", type=float, default=None)
    parser.add_argument("--fps", type=float, default=12.0)
    parser.add_argument("--dpi", type=int, default=150)
    parser.add_argument("--skip-video", action="store_true")
    parser.add_argument("--no-figures", action="store_true")
    parser.add_argument("--from-traces", action="store_true")
    parser.add_argument(
        "--raw-scan-files", nargs="+", default=None,
        help="Bypass table_scan2 entirely; replay these specific raw *_thz.npz files instead "
             "(one video per file, no rotation sweep, no QC lookup).",
    )
    parser.add_argument(
        "--raw-scan-dirs", nargs="+", default=None,
        help="Bypass table_scan2; randomly sample --sample-per-folder files from each of these "
             "raw scan directories instead.",
    )
    parser.add_argument("--sample-per-folder", type=int, default=1)
    parser.add_argument("--seed", type=int, default=0)
    args = parser.parse_args()

    if not args.skip_video and shutil.which("ffmpeg") is None:
        raise RuntimeError("ffmpeg not found on PATH; install it or pass --skip-video")

    if args.raw_scan_files or args.raw_scan_dirs:
        run_raw_mode(args)
        return

    requested_angles = resolve_angles(args.angles)
    directions = resolve_directions(args.directions)

    output_dir = Path(args.output_dir).resolve()
    videos_dir = output_dir / "videos"
    figures_dir = output_dir / "figures"
    tables_dir = output_dir / "tables"
    traces_dir = output_dir / "traces"
    for directory in (output_dir, videos_dir, figures_dir, tables_dir, traces_dir):
        directory.mkdir(parents=True, exist_ok=True)

    source_results = Path(args.source_results).resolve()
    records = load_table_scan2_records(source_results)
    records = [r for r in records if int(round(r.angle_deg)) in requested_angles]
    quality_flags = load_quality_flags(source_results)
    artifact, parameters, defaults = load_deployment_kernel(args.deployment_artifact)

    base_threshold = args.base_threshold if args.base_threshold is not None else defaults["base_threshold"]
    beta_amplitude = args.beta_amplitude if args.beta_amplitude is not None else defaults["beta_amplitude"]
    beta_phase = args.beta_phase if args.beta_phase is not None else defaults["beta_phase"]
    uncertainty_threshold = (
        args.uncertainty_threshold if args.uncertainty_threshold is not None else defaults["uncertainty_threshold"]
    )
    policy = next(item for item in POLICIES if item["name"] == args.stop_policy)

    all_checkpoint_rows = []
    stop_rows = []
    quality_rows = []
    cases = []

    for base_record in records:
        angle_key = int(round(base_record.angle_deg))
        qc_entry = quality_flags.get(angle_key)
        qc_excluded = qc_entry is not None
        quality_rows.append(
            {
                "angle_deg": base_record.angle_deg,
                "scan_id": base_record.scan_id,
                "qc_excluded": "1" if qc_excluded else "0",
                "reason": qc_entry["reason"] if qc_entry else "",
                "evidence": qc_entry["evidence"] if qc_entry else "",
            }
        )
        for direction_label, quarter_turns, slug in directions:
            record = build_direction_record(base_record, direction_label, quarter_turns)
            path = trace_path(traces_dir, base_record.angle_deg, slug)
            if args.from_traces:
                record, rows, payloads, context, stops = load_trace(path)
            else:
                rows, payloads, context = run_animation_replay(
                    record, parameters,
                    pitch_mm=args.pitch_mm, route_spacing_mm=args.route_spacing_mm,
                    checkpoint_step_mm=args.checkpoint_step_mm,
                    max_observations=args.max_observations,
                    base_threshold=base_threshold,
                    beta_amplitude=beta_amplitude, beta_phase=beta_phase,
                )
                stops = compute_stops(rows, policy, uncertainty_threshold)
                save_trace(path, record, rows, payloads, context, stops)

            all_checkpoint_rows.extend(
                annotate_checkpoint_rows(record, rows, stops, direction_label, qc_excluded)
            )
            stop_rows.extend(flatten_stop_rows(base_record, stops, direction_label, qc_excluded))
            cases.append(
                {
                    "record": record,
                    "rows": rows,
                    "payloads": payloads,
                    "context": context,
                    "stops": stops,
                    "direction_label": direction_label,
                    "qc_entry": qc_entry,
                }
            )

            if not args.skip_video:
                output_path = videos_dir / f"table_scan2_{angle_key:03d}deg_{slug}_early_stop.mp4"
                build_animation(
                    record, context, rows, payloads, stops, qc_entry, direction_label,
                    uncertainty_threshold, output_path, fps=args.fps, dpi=args.dpi,
                )
                print(f"wrote {output_path}")

    write_csv(tables_dir / "checkpoint_predictions.csv", all_checkpoint_rows, fieldnames=CHECKPOINT_FIELDS)
    write_csv(
        tables_dir / "stop_checkpoints.csv", stop_rows,
        fieldnames=[
            "angle_deg", "direction", "qc_excluded", "criterion", "selected_distance_mm",
            "route_length_mm", "saved_distance_fraction", "centroid_offset_distance_mm",
            "reference_label", "predicted_label",
        ],
    )
    write_csv(
        tables_dir / "quality_flags.csv", quality_rows,
        fieldnames=["angle_deg", "scan_id", "qc_excluded", "reason", "evidence"],
    )

    if not args.no_figures:
        plot_amplitude_phase_at_stop_grid(cases, figures_dir / "amplitude_phase_at_stop_grid.png")
        plot_centroid_convergence_overlay(all_checkpoint_rows, figures_dir / "centroid_convergence_overlay.png")
        plot_saved_distance_by_criterion(stop_rows, figures_dir / "saved_distance_by_stop_criterion.png")
        plot_qc_diagnostic(records, quality_flags, figures_dir / "qc_excluded_vs_valid_diagnostic.png")
        print(f"wrote figures to {figures_dir}")

    run_metadata = {
        "source_results": str(source_results),
        "deployment_artifact": str(Path(args.deployment_artifact).resolve()),
        "angles": requested_angles,
        "directions": [item[0] for item in directions],
        "checkpoint_step_mm": args.checkpoint_step_mm,
        "max_observations": args.max_observations,
        "stop_policy": args.stop_policy,
        "base_threshold": base_threshold,
        "beta_amplitude": beta_amplitude,
        "beta_phase": beta_phase,
        "uncertainty_threshold": uncertainty_threshold,
        "qc_excluded_angles": list(QC_EXCLUDED_ANGLES),
        "physically_measured_direction": "-Y",
        "case_count": len(cases),
        "air_gap_rule": "amplitude_error_log <= base_threshold OR phase_error_log <= base_threshold",
    }
    (output_dir / "run_metadata.json").write_text(json.dumps(run_metadata, indent=2) + "\n")
    print(f"wrote {output_dir / 'run_metadata.json'}")


def run_raw_mode(args):
    """Same replay/video pipeline, applied directly to raw scan files -- one
    video per file, no rotation sweep, no QC lookup (these are new physical
    acquisitions, not part of the table_scan2 QC manifest)."""
    output_dir = Path(args.output_dir).resolve()
    videos_dir = output_dir / "videos"
    figures_dir = output_dir / "figures"
    tables_dir = output_dir / "tables"
    traces_dir = output_dir / "traces"
    for directory in (output_dir, videos_dir, figures_dir, tables_dir, traces_dir):
        directory.mkdir(parents=True, exist_ok=True)

    if args.raw_scan_files:
        records = load_raw_scan_files(args.raw_scan_files)
    else:
        records = load_raw_scan_dirs(args.raw_scan_dirs, args.sample_per_folder, args.seed)
    if not records:
        raise RuntimeError("no raw scan records loaded")
    print(f"loaded {len(records)} raw scan(s): " + ", ".join(f"{r.source_group}/{r.scan_id}" for r in records))

    artifact, parameters, defaults = load_deployment_kernel(args.deployment_artifact)
    base_threshold = args.base_threshold if args.base_threshold is not None else defaults["base_threshold"]
    beta_amplitude = args.beta_amplitude if args.beta_amplitude is not None else defaults["beta_amplitude"]
    beta_phase = args.beta_phase if args.beta_phase is not None else defaults["beta_phase"]
    uncertainty_threshold = (
        args.uncertainty_threshold if args.uncertainty_threshold is not None else defaults["uncertainty_threshold"]
    )
    policy = next(item for item in POLICIES if item["name"] == args.stop_policy)

    all_checkpoint_rows = []
    stop_rows = []

    for record in records:
        key = f"{record.source_group}__{record.scan_id}"
        path = traces_dir / f"{key}.pkl"
        if args.from_traces:
            record, rows, payloads, context, stops = load_trace(path)
        else:
            rows, payloads, context = run_animation_replay(
                record, parameters,
                pitch_mm=args.pitch_mm, route_spacing_mm=args.route_spacing_mm,
                checkpoint_step_mm=args.checkpoint_step_mm,
                max_observations=args.max_observations,
                base_threshold=base_threshold,
                beta_amplitude=beta_amplitude, beta_phase=beta_phase,
            )
            stops = compute_stops(rows, policy, uncertainty_threshold)
            save_trace(path, record, rows, payloads, context, stops)

        all_checkpoint_rows.extend(annotate_checkpoint_rows(record, rows, stops, "physical", False))
        stop_rows.extend(flatten_stop_rows(record, stops, "physical", False))

        if not args.skip_video:
            output_path = videos_dir / f"{key}_early_stop.mp4"
            build_animation(
                record, context, rows, payloads, stops, None, "physical",
                uncertainty_threshold, output_path, fps=args.fps, dpi=args.dpi,
                synthetic_direction=False,
            )
            print(f"wrote {output_path}")

    write_csv(tables_dir / "checkpoint_predictions.csv", all_checkpoint_rows, fieldnames=CHECKPOINT_FIELDS)
    write_csv(
        tables_dir / "stop_checkpoints.csv", stop_rows,
        fieldnames=[
            "angle_deg", "direction", "qc_excluded", "criterion", "selected_distance_mm",
            "route_length_mm", "saved_distance_fraction", "centroid_offset_distance_mm",
            "reference_label", "predicted_label",
        ],
    )
    if not args.no_figures:
        plot_centroid_convergence_overlay(all_checkpoint_rows, figures_dir / "centroid_convergence_overlay.png")
        plot_saved_distance_by_criterion(stop_rows, figures_dir / "saved_distance_by_stop_criterion.png")
        print(f"wrote figures to {figures_dir}")

    run_metadata = {
        "mode": "raw_scan",
        "deployment_artifact": str(Path(args.deployment_artifact).resolve()),
        "raw_scan_files": [str(Path(p)) for p in args.raw_scan_files] if args.raw_scan_files else None,
        "raw_scan_dirs": [str(Path(p)) for p in args.raw_scan_dirs] if args.raw_scan_dirs else None,
        "sample_per_folder": args.sample_per_folder,
        "seed": args.seed,
        "checkpoint_step_mm": args.checkpoint_step_mm,
        "max_observations": args.max_observations,
        "stop_policy": args.stop_policy,
        "base_threshold": base_threshold,
        "beta_amplitude": beta_amplitude,
        "beta_phase": beta_phase,
        "uncertainty_threshold": uncertainty_threshold,
        "case_count": len(records),
        "air_gap_rule": "amplitude_error_log <= base_threshold OR phase_error_log <= base_threshold",
    }
    (output_dir / "run_metadata.json").write_text(json.dumps(run_metadata, indent=2) + "\n")
    print(f"wrote {output_dir / 'run_metadata.json'}")


if __name__ == "__main__":
    main()
