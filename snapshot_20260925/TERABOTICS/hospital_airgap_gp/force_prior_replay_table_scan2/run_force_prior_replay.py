#!/usr/bin/env python3
"""Replay table_scan2 outer-in scans with and without a force mean prior.

The shared amplitude and phase kernels are not retuned here.  Both methods use
the same all-10 kernel artifact, route observations, and original-client OR
threshold.  The only experimental variable is the deterministic GP mean.
"""

from __future__ import annotations

import argparse
import csv
import json
import math
import re
import sys
from pathlib import Path

import matplotlib

matplotlib.use("Agg")
import matplotlib.animation as animation
import matplotlib.pyplot as plt
from matplotlib.colors import ListedColormap
import numpy as np


HERE = Path(__file__).resolve().parent
PROJECT_ROOT = HERE.parents[1]
SCRIPTS = PROJECT_ROOT / "hospital_airgap_gp" / "scripts"
if str(SCRIPTS) not in sys.path:
    sys.path.insert(0, str(SCRIPTS))

from compare_original_client_outer_in import (  # noqa: E402
    rectangular_spiral_vertices,
    sample_polyline,
)
from force_prior import (  # noqa: E402
    DirectionalFeatureMean,
    detect_contact_transient,
    directional_probability,
    predict_prefix,
    prepare_prefix_geometry,
    prepare_prefix_targets,
    read_force_bag,
)
from run_directional_uncertainty_experiment import (  # noqa: E402
    load_surface_records,
)
from run_table_scan_gp_experiment import (  # noqa: E402
    centroid_offsets,
    field_descriptor,
    mask_metrics,
    sample_surface,
    surface_interpolator,
)


FEATURES = ("amplitude_error_log", "phase_error_log")
ANGLE_PATTERN = re.compile(r"plane_x_(\d+)deg")


def write_csv(path: Path, rows: list[dict]):
    path.parent.mkdir(parents=True, exist_ok=True)
    with path.open("w", newline="") as stream:
        writer = csv.DictWriter(stream, fieldnames=list(rows[0]))
        writer.writeheader()
        writer.writerows(rows)


def load_deployment_parameters(path: Path) -> tuple[dict, dict]:
    with Path(path).open() as stream:
        artifact = json.load(stream)
    parameters = {}
    for feature in FEATURES:
        kernel = artifact["kernels"][feature]
        parameters[feature] = {
            "lengthscale_x": float(kernel["lengthscale_x"]),
            "lengthscale_y": float(kernel["lengthscale_y"]),
            "signal_std": float(kernel["signal_std"]),
            "noise_std": float(kernel["noise_std"]),
            "target_mean": float(kernel["target_mean"]),
            "target_std": float(kernel["target_std"]),
        }
    return artifact, parameters


def fit_directional_slopes(records, gap_direction=(0.0, 1.0)):
    """Fit within-scan slopes on table_scan only, excluding table_scan2 truth."""

    rows = []
    pooled = {}
    training = [record for record in records if record.source_group == "table_scan"]
    if not training:
        raise RuntimeError("no table_scan records available for prior calibration")
    for feature in FEATURES:
        numerator = 0.0
        denominator = 0.0
        per_scan_slopes = []
        for record in training:
            xx, yy = np.meshgrid(record.x_axis, record.y_axis)
            coordinates = np.column_stack([xx.ravel(), yy.ravel()])
            bounds = (
                float(record.x_axis[0]),
                float(record.x_axis[-1]),
                float(record.y_axis[0]),
                float(record.y_axis[-1]),
            )
            relative = directional_probability(
                coordinates, gap_direction, bounds
            )
            values = np.asarray(getattr(record, feature), dtype=np.float64).ravel()
            centered_relative = relative - float(np.mean(relative))
            centered_values = values - float(np.mean(values))
            local_denominator = float(centered_relative @ centered_relative)
            local_numerator = float(centered_relative @ centered_values)
            slope = local_numerator / local_denominator
            numerator += local_numerator
            denominator += local_denominator
            per_scan_slopes.append(slope)
            rows.append(
                {
                    "feature": feature,
                    "source_group": record.source_group,
                    "scan_id": record.scan_id,
                    "angle_deg": record.angle_deg,
                    "within_scan_slope": slope,
                    "known_gap_direction_x": gap_direction[0],
                    "known_gap_direction_y": gap_direction[1],
                }
            )
        slope = numerator / denominator
        pooled[feature] = {
            "contact_to_gap_slope": float(slope),
            "per_scan_median_slope": float(np.median(per_scan_slopes)),
            "per_scan_mean_slope": float(np.mean(per_scan_slopes)),
            "training_scan_count": len(training),
            "training_source_group": "table_scan_only",
            "known_gap_direction_image_xy": list(gap_direction),
            "fit": "pooled within-scan centered least squares",
        }
    return pooled, rows


def matching_force_bag(bag_dir: Path, scan_id: str) -> Path:
    prefix = scan_id.removesuffix("_thz")
    matches = sorted(Path(bag_dir).glob(f"{prefix}_contact*_force_xyz.bag"))
    if len(matches) != 1:
        raise ValueError(
            f"expected one force bag matching {scan_id}, found {len(matches)}"
        )
    return matches[0]


def confidence_maps(
    amplitude_mean,
    amplitude_std,
    phase_mean,
    phase_std,
    beta_amplitude,
    beta_phase,
    threshold,
):
    amplitude_lower = amplitude_mean - beta_amplitude * amplitude_std
    amplitude_upper = amplitude_mean + beta_amplitude * amplitude_std
    phase_lower = phase_mean - beta_phase * phase_std
    phase_upper = phase_mean + beta_phase * phase_std
    definite_air = (amplitude_upper <= threshold) | (phase_upper <= threshold)
    definite_good = (amplitude_lower > threshold) & (phase_lower > threshold)
    uncertain = ~(definite_air | definite_good)
    mean_air = (amplitude_mean <= threshold) | (phase_mean <= threshold)
    state = np.ones(len(mean_air), dtype=np.uint8)
    state[definite_good] = 0
    state[definite_air] = 2
    return {
        "amplitude_lower": amplitude_lower,
        "amplitude_upper": amplitude_upper,
        "phase_lower": phase_lower,
        "phase_upper": phase_upper,
        "definite_air": definite_air,
        "definite_good": definite_good,
        "uncertain": uncertain,
        "mean_air": mean_air,
        "state": state,
    }


def stable_threshold_distance(distances, values, threshold):
    values = np.asarray(values, dtype=np.float64)
    satisfies = values <= float(threshold)
    suffix_all = np.logical_and.accumulate(satisfies[::-1])[::-1]
    indices = np.flatnonzero(suffix_all)
    return float("nan") if len(indices) == 0 else float(distances[indices[0]])


def integrated_error(distances, errors):
    distances = np.asarray(distances, dtype=np.float64)
    errors = np.asarray(errors, dtype=np.float64)
    valid = np.isfinite(errors)
    if np.sum(valid) < 2:
        return float("nan")
    first = int(np.flatnonzero(valid)[0])
    filled = errors.copy()
    filled[:first] = errors[first]
    for index in range(first + 1, len(filled)):
        if not np.isfinite(filled[index]):
            filled[index] = filled[index - 1]
    return float(np.trapezoid(filled, distances) / distances[-1])


def create_uncertainty_video(
    output_path: Path,
    baseline_uncertain: np.ndarray,
    force_uncertain: np.ndarray,
    distances: np.ndarray,
    x_axis: np.ndarray,
    y_axis: np.ndarray,
    angle_deg: float,
    fps: int,
):
    output_path.parent.mkdir(parents=True, exist_ok=True)
    extent = [x_axis[0], x_axis[-1], y_axis[0], y_axis[-1]]
    cmap = ListedColormap(["white", "black"])
    fig, axes = plt.subplots(1, 2, figsize=(9.5, 4.5), sharex=True, sharey=True)
    images = []
    titles = []
    for axis, initial, title in zip(
        axes,
        (baseline_uncertain[0], force_uncertain[0]),
        ("THz-only mean", "Force directional mean prior"),
    ):
        images.append(
            axis.imshow(
                initial,
                origin="lower",
                extent=extent,
                cmap=cmap,
                vmin=0,
                vmax=1,
                interpolation="nearest",
            )
        )
        titles.append(axis.set_title(title))
        axis.set_xlabel("Image X (mm)")
        axis.set_aspect("equal")
    axes[0].set_ylabel("Image Y (mm)")
    fig.suptitle("")
    fig.tight_layout(rect=[0, 0, 1, 0.92])

    def update(index):
        images[0].set_data(baseline_uncertain[index])
        images[1].set_data(force_uncertain[index])
        fractions = (
            float(np.mean(baseline_uncertain[index])),
            float(np.mean(force_uncertain[index])),
        )
        titles[0].set_text(f"THz-only uncertain={fractions[0]:.3f}")
        titles[1].set_text(f"Force-prior uncertain={fractions[1]:.3f}")
        fig.suptitle(
            f"{angle_deg:.0f} deg, full replay (no stop): "
            f"distance={distances[index]:.1f} mm"
        )
        return [*images, *titles]

    movie = animation.FuncAnimation(
        fig, update, frames=len(distances), interval=1000 / fps, blit=False
    )
    writer = animation.FFMpegWriter(
        fps=fps,
        codec="libx264",
        bitrate=1800,
        extra_args=["-pix_fmt", "yuv420p"],
    )
    # 9.5 x 4.5 inches at 120 dpi gives even H.264 dimensions (1140 x 540).
    movie.save(output_path, writer=writer, dpi=120)
    plt.close(fig)


def plot_scan_curves(rows, angle, output_path):
    fig, axes = plt.subplots(3, 1, figsize=(9, 9), sharex=True)
    for method, label, color in (
        ("thz_only", "THz-only", "tab:blue"),
        ("force_prior", "Force prior", "tab:orange"),
    ):
        selected = [row for row in rows if row["method"] == method]
        distance = [row["distance_mm"] for row in selected]
        axes[0].plot(
            distance,
            [row["uncertainty_fraction"] for row in selected],
            label=label,
            color=color,
        )
        axes[1].plot(
            distance,
            [row["centroid_offset_distance_mm"] for row in selected],
            label=label,
            color=color,
        )
        axes[2].plot(
            distance,
            [row["mask_iou"] for row in selected],
            label=label,
            color=color,
        )
    axes[0].axhline(0.5, color="black", linestyle="--", linewidth=1)
    axes[0].set_ylabel("Uncertain grid fraction")
    axes[1].axhline(1.5, color="black", linestyle="--", linewidth=1)
    axes[1].set_ylabel("Centroid offset (mm)")
    axes[2].set_ylabel("Mask IoU")
    axes[2].set_xlabel("Scanned route distance (mm)")
    for axis in axes:
        axis.grid(alpha=0.25)
        axis.legend()
    fig.suptitle(f"{angle:.0f} deg: force-prior replay comparison")
    fig.tight_layout()
    output_path.parent.mkdir(parents=True, exist_ok=True)
    fig.savefig(output_path, dpi=170)
    plt.close(fig)


def replay_record(
    record,
    parameters,
    transient,
    slopes,
    *,
    pitch_mm,
    route_spacing_mm,
    threshold,
    beta_amplitude,
    beta_phase,
    prior_strength,
):
    xx, yy = np.meshgrid(record.x_axis, record.y_axis)
    query_coordinates = np.column_stack([xx.ravel(), yy.ravel()])
    shape = xx.shape
    true_amplitude = record.amplitude_error_log.ravel()
    true_phase = record.phase_error_log.ravel()
    true_mask = (true_amplitude <= threshold) | (true_phase <= threshold)
    reference = field_descriptor(query_coordinates, true_mask)
    bounds = (
        float(record.x_axis[0]),
        float(record.x_axis[-1]),
        float(record.y_axis[0]),
        float(record.y_axis[-1]),
    )
    vertices = rectangular_spiral_vertices(bounds, pitch_mm)
    route_coordinates, cumulative_distance = sample_polyline(
        vertices, route_spacing_mm
    )
    route_values = {
        feature: sample_surface(
            surface_interpolator(record, feature), route_coordinates
        )
        for feature in FEATURES
    }

    geometries = {
        feature: prepare_prefix_geometry(
            route_coordinates, query_coordinates, parameters[feature]
        )
        for feature in FEATURES
    }
    mean_functions = {"thz_only": {}, "force_prior": {}}
    targets = {"thz_only": {}, "force_prior": {}}
    prior_maps = {}
    for feature in FEATURES:
        target_mean = parameters[feature]["target_mean"]
        baseline_mean = lambda coordinates, value=target_mean: np.full(
            len(coordinates), value, dtype=np.float64
        )
        force_mean = DirectionalFeatureMean(
            global_mean=target_mean,
            contact_to_gap_slope=slopes[feature]["contact_to_gap_slope"],
            gap_direction_image_xy=transient.gap_direction_image_xy,
            bounds=bounds,
            strength=prior_strength,
        )
        mean_functions["thz_only"][feature] = baseline_mean
        mean_functions["force_prior"][feature] = force_mean
        prior_maps[feature] = force_mean(query_coordinates).reshape(shape)
        for method in ("thz_only", "force_prior"):
            targets[method][feature] = prepare_prefix_targets(
                geometries[feature],
                route_coordinates,
                route_values[feature],
                query_coordinates,
                mean_functions[method][feature],
                parameters[feature]["target_std"],
            )

    rows = []
    trace = {
        method: {
            "decision_state": np.empty((len(route_coordinates), *shape), dtype=np.uint8),
            "uncertainty_fraction": np.empty(len(route_coordinates)),
            "centroid": np.full((len(route_coordinates), 2), np.nan),
            "centroid_offset": np.full(len(route_coordinates), np.nan),
        }
        for method in ("thz_only", "force_prior")
    }
    for prefix_count in range(1, len(route_coordinates) + 1):
        posteriors = {}
        for method in ("thz_only", "force_prior"):
            posteriors[method] = {
                feature: predict_prefix(
                    geometries[feature],
                    targets[method][feature],
                    prefix_count,
                )
                for feature in FEATURES
            }
            amplitude = posteriors[method]["amplitude_error_log"]
            phase = posteriors[method]["phase_error_log"]
            maps = confidence_maps(
                amplitude.mean,
                amplitude.latent_std,
                phase.mean,
                phase.latent_std,
                beta_amplitude,
                beta_phase,
                threshold,
            )
            descriptor = field_descriptor(query_coordinates, maps["mean_air"])
            offset_x, offset_y, offset_distance = centroid_offsets(
                reference["centroid"], descriptor["centroid"]
            )
            metrics = mask_metrics(true_mask, maps["mean_air"])
            certain_wrong = (maps["definite_air"] & ~true_mask) | (
                maps["definite_good"] & true_mask
            )
            index = prefix_count - 1
            trace[method]["decision_state"][index] = maps["state"].reshape(shape)
            trace[method]["uncertainty_fraction"][index] = float(
                np.mean(maps["uncertain"])
            )
            trace[method]["centroid_offset"][index] = offset_distance
            if descriptor["centroid"] is not None:
                trace[method]["centroid"][index] = descriptor["centroid"]
            rows.append(
                {
                    "scan_id": record.scan_id,
                    "source_group": record.source_group,
                    "angle_deg": record.angle_deg,
                    "method": method,
                    "prefix_index": prefix_count,
                    "distance_mm": float(cumulative_distance[index]),
                    "distance_fraction": float(
                        cumulative_distance[index] / cumulative_distance[-1]
                    ),
                    "route_length_mm": float(cumulative_distance[-1]),
                    "model_observations": prefix_count,
                    "uncertainty_fraction": float(np.mean(maps["uncertain"])),
                    "definite_air_fraction": float(
                        np.mean(maps["definite_air"])
                    ),
                    "definite_good_fraction": float(
                        np.mean(maps["definite_good"])
                    ),
                    "certain_wrong_fraction": float(np.mean(certain_wrong)),
                    "amplitude_coverage": float(
                        np.mean(
                            np.abs(amplitude.mean - true_amplitude)
                            <= beta_amplitude * amplitude.latent_std
                        )
                    ),
                    "phase_coverage": float(
                        np.mean(
                            np.abs(phase.mean - true_phase)
                            <= beta_phase * phase.latent_std
                        )
                    ),
                    "reference_label": reference["label"],
                    "predicted_label": descriptor["label"],
                    "binary_correct": int(
                        (reference["label"] == "good_contact")
                        == (descriptor["label"] == "good_contact")
                    ),
                    "reference_centroid_x_mm": reference["centroid"][0]
                    if reference["centroid"] is not None
                    else "",
                    "reference_centroid_y_mm": reference["centroid"][1]
                    if reference["centroid"] is not None
                    else "",
                    "predicted_centroid_x_mm": descriptor["centroid"][0]
                    if descriptor["centroid"] is not None
                    else "",
                    "predicted_centroid_y_mm": descriptor["centroid"][1]
                    if descriptor["centroid"] is not None
                    else "",
                    "centroid_offset_x_mm": offset_x,
                    "centroid_offset_y_mm": offset_y,
                    "centroid_offset_distance_mm": offset_distance,
                    "amplitude_rmse": float(
                        np.sqrt(np.mean((amplitude.mean - true_amplitude) ** 2))
                    ),
                    "phase_rmse": float(
                        np.sqrt(np.mean((phase.mean - true_phase) ** 2))
                    ),
                    **metrics,
                }
            )

        np.testing.assert_allclose(
            posteriors["thz_only"]["amplitude_error_log"].latent_std,
            posteriors["force_prior"]["amplitude_error_log"].latent_std,
            atol=1e-12,
        )
        np.testing.assert_allclose(
            posteriors["thz_only"]["phase_error_log"].latent_std,
            posteriors["force_prior"]["phase_error_log"].latent_std,
            atol=1e-12,
        )

    context = {
        "query_coordinates": query_coordinates,
        "shape": shape,
        "x_axis": record.x_axis,
        "y_axis": record.y_axis,
        "true_mask": true_mask.reshape(shape),
        "reference": reference,
        "route_coordinates": route_coordinates,
        "cumulative_distance": cumulative_distance,
        "prior_maps": prior_maps,
        "trace": trace,
    }
    return rows, context


def summarize_scan(record, rows, context, transient, uncertainty_threshold):
    summary = {
        "scan_id": record.scan_id,
        "angle_deg": record.angle_deg,
        "force_gap_direction_x_image": transient.gap_direction_image_xy[0],
        "force_gap_direction_y_image": transient.gap_direction_image_xy[1],
        "force_xy_jump_magnitude": transient.xy_jump_magnitude,
        "reference_label": context["reference"]["label"],
        "reference_centroid_x_mm": context["reference"]["centroid"][0],
        "reference_centroid_y_mm": context["reference"]["centroid"][1],
        "route_length_mm": float(context["cumulative_distance"][-1]),
    }
    distances = context["cumulative_distance"]
    for method in ("thz_only", "force_prior"):
        selected = [row for row in rows if row["method"] == method]
        offsets = np.asarray(
            [row["centroid_offset_distance_mm"] for row in selected],
            dtype=np.float64,
        )
        uncertainty = np.asarray(
            [row["uncertainty_fraction"] for row in selected], dtype=np.float64
        )
        prefix = "baseline" if method == "thz_only" else "force"
        summary[f"{prefix}_centroid_error_auc_mm"] = integrated_error(
            distances, offsets
        )
        summary[f"{prefix}_final_centroid_offset_mm"] = float(offsets[-1])
        summary[f"{prefix}_final_mask_iou"] = float(selected[-1]["mask_iou"])
        summary[f"{prefix}_final_uncertainty_fraction"] = float(uncertainty[-1])
        summary[f"{prefix}_stable_uncertainty_le_{uncertainty_threshold}_distance_mm"] = (
            stable_threshold_distance(distances, uncertainty, uncertainty_threshold)
        )
        summary[f"{prefix}_stable_centroid_le_1.5mm_distance_mm"] = (
            stable_threshold_distance(distances, offsets, 1.5)
        )
    summary["centroid_auc_improvement_mm"] = (
        summary["baseline_centroid_error_auc_mm"]
        - summary["force_centroid_error_auc_mm"]
    )
    summary["final_centroid_improvement_mm"] = (
        summary["baseline_final_centroid_offset_mm"]
        - summary["force_final_centroid_offset_mm"]
    )
    return summary


def save_trace(path: Path, context, record, transient):
    path.parent.mkdir(parents=True, exist_ok=True)
    baseline = context["trace"]["thz_only"]
    force = context["trace"]["force_prior"]
    np.savez_compressed(
        path,
        scan_id=record.scan_id,
        angle_deg=record.angle_deg,
        x_axis=context["x_axis"],
        y_axis=context["y_axis"],
        route_coordinates=context["route_coordinates"],
        cumulative_distance_mm=context["cumulative_distance"],
        true_air_mask=context["true_mask"].astype(np.uint8),
        force_gap_direction_image_xy=np.asarray(
            transient.gap_direction_image_xy, dtype=np.float64
        ),
        amplitude_force_prior_mean=context["prior_maps"]["amplitude_error_log"],
        phase_force_prior_mean=context["prior_maps"]["phase_error_log"],
        baseline_decision_state=baseline["decision_state"],
        force_decision_state=force["decision_state"],
        baseline_uncertainty_fraction=baseline["uncertainty_fraction"],
        force_uncertainty_fraction=force["uncertainty_fraction"],
        baseline_centroid_mm=baseline["centroid"],
        force_centroid_mm=force["centroid"],
        baseline_centroid_offset_mm=baseline["centroid_offset"],
        force_centroid_offset_mm=force["centroid_offset"],
        decision_state_meaning=np.asarray(
            ["0=definite_good", "1=uncertain", "2=definite_air"]
        ),
    )


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument(
        "--source-results",
        type=Path,
        default=(
            PROJECT_ROOT
            / "hospital_airgap_gp/results/table_scan_gp_outer_in_qc_filtered"
        ),
    )
    parser.add_argument(
        "--deployment-artifact",
        type=Path,
        default=(
            PROJECT_ROOT
            / "hospital_airgap_gp/results/directional_uncertainty_stop/final_deployment_gp_parameters.json"
        ),
    )
    parser.add_argument("--bag-dir", type=Path, default=PROJECT_ROOT / "table_scan2")
    parser.add_argument("--force-topic", default="/force_xyz/biased")
    parser.add_argument("--output-dir", type=Path, default=HERE / "results/replay")
    parser.add_argument("--pitch-mm", type=float, default=4.0)
    parser.add_argument("--route-spacing-mm", type=float, default=0.5)
    parser.add_argument("--prior-strength", type=float, default=1.0)
    parser.add_argument("--uncertainty-threshold", type=float, default=0.5)
    parser.add_argument("--video-fps", type=int, default=15)
    parser.add_argument("--skip-video", action="store_true")
    args = parser.parse_args()

    args.output_dir.mkdir(parents=True, exist_ok=True)
    records = load_surface_records(args.source_results)
    artifact, parameters = load_deployment_parameters(args.deployment_artifact)
    slopes, slope_rows = fit_directional_slopes(records)
    write_csv(args.output_dir / "tables/prior_training_slopes.csv", slope_rows)

    retained = [
        record for record in records if record.source_group == "table_scan2"
    ]
    if len(retained) != 3:
        raise RuntimeError(f"expected three retained table_scan2 scans, got {len(retained)}")
    beta_amplitude = float(artifact["uncertainty"]["beta_amplitude"])
    beta_phase = float(artifact["uncertainty"]["beta_phase"])
    threshold = float(artifact["original_client_rule"]["base_threshold"])
    all_rows = []
    summaries = []
    force_records = {}
    for index, record in enumerate(retained, start=1):
        bag_path = matching_force_bag(args.bag_dir, record.scan_id)
        force_trace = read_force_bag(bag_path, args.force_topic)
        transient = detect_contact_transient(force_trace)
        force_records[record.scan_id] = {
            "bag_path": str(bag_path.resolve()),
            "contact": transient.serializable(),
        }
        print(
            f"[{index}/{len(retained)}] replay {record.scan_id}; "
            f"force gap=({transient.gap_direction_image_xy[0]:.3f},"
            f"{transient.gap_direction_image_xy[1]:.3f})"
        )
        rows, context = replay_record(
            record,
            parameters,
            transient,
            slopes,
            pitch_mm=args.pitch_mm,
            route_spacing_mm=args.route_spacing_mm,
            threshold=threshold,
            beta_amplitude=beta_amplitude,
            beta_phase=beta_phase,
            prior_strength=args.prior_strength,
        )
        all_rows.extend(rows)
        summaries.append(
            summarize_scan(
                record,
                rows,
                context,
                transient,
                args.uncertainty_threshold,
            )
        )
        angle = int(round(record.angle_deg))
        save_trace(
            args.output_dir / "traces" / f"{record.scan_id}.npz",
            context,
            record,
            transient,
        )
        plot_scan_curves(
            rows,
            record.angle_deg,
            args.output_dir / "figures" / f"comparison_{angle:03d}deg.png",
        )
        if not args.skip_video:
            baseline_uncertain = (
                context["trace"]["thz_only"]["decision_state"] == 1
            )
            force_uncertain = (
                context["trace"]["force_prior"]["decision_state"] == 1
            )
            create_uncertainty_video(
                args.output_dir / "videos" / f"uncertainty_{angle:03d}deg.mp4",
                baseline_uncertain,
                force_uncertain,
                context["cumulative_distance"],
                context["x_axis"],
                context["y_axis"],
                record.angle_deg,
                args.video_fps,
            )

    write_csv(args.output_dir / "tables/prefix_metrics.csv", all_rows)
    write_csv(args.output_dir / "tables/per_scan_summary.csv", summaries)
    aggregate = {
        "scan_count": len(summaries),
        "mean_centroid_auc_improvement_mm": float(
            np.nanmean([row["centroid_auc_improvement_mm"] for row in summaries])
        ),
        "mean_final_centroid_improvement_mm": float(
            np.nanmean([row["final_centroid_improvement_mm"] for row in summaries])
        ),
        "force_prior_better_centroid_auc_count": int(
            np.sum([row["centroid_auc_improvement_mm"] > 0 for row in summaries])
        ),
        "force_prior_better_final_centroid_count": int(
            np.sum([row["final_centroid_improvement_mm"] > 0 for row in summaries])
        ),
    }
    metadata = {
        "experiment": "table_scan2 force directional mean prior replay",
        "output_isolated_from_previous_results": True,
        "kernel_artifact": str(args.deployment_artifact.resolve()),
        "kernel_training": "joint retained table_scan + table_scan2, 10 scans",
        "validation_warning": (
            "table_scan2 replay is in-sample for the shared kernel and is not "
            "an independent generalization estimate"
        ),
        "prior_calibration": {
            "directional_feature_slopes": slopes,
            "source": "seven table_scan surfaces only",
            "force_strength": args.prior_strength,
            "force_magnitude_used": False,
            "reason": "absolute force-to-air-gap calibration is not yet available",
        },
        "force_records": force_records,
        "coordinates": {
            "image": "+X right, +Y up",
            "force_to_image": "x_image=x_force, y_image=-y_force",
            "gap_direction": "opposite persistent contact-force direction",
        },
        "gp": {
            "features": list(FEATURES),
            "severity_used": False,
            "mean_prior_only": True,
            "kernel_changed_by_force": False,
            "latent_std_changed_by_force": False,
            "decision_uncertainty_can_change": True,
        },
        "route": {
            "type": "continuous rectangular outer-in",
            "pitch_mm": args.pitch_mm,
            "update_spacing_mm": args.route_spacing_mm,
            "early_stop_executed": False,
        },
        "decision": {
            "threshold": threshold,
            "rule": "amplitude <= threshold OR phase <= threshold",
            "beta_amplitude": beta_amplitude,
            "beta_phase": beta_phase,
            "candidate_uncertainty_fraction_threshold": args.uncertainty_threshold,
        },
        "aggregate": aggregate,
    }
    with (args.output_dir / "run_metadata.json").open("w") as stream:
        json.dump(metadata, stream, indent=2)
    print(json.dumps(aggregate, indent=2))


if __name__ == "__main__":
    main()
