#!/usr/bin/env python3
"""Replay fixed kernels with different runtime force-mean strengths."""

from __future__ import annotations

import argparse
import csv
import json
from pathlib import Path
import sys

import numpy as np


PROJECT_ROOT = Path(__file__).resolve().parents[2]
SCRIPT_DIR = Path(__file__).resolve().parent
if str(SCRIPT_DIR) not in sys.path:
    sys.path.insert(0, str(SCRIPT_DIR))

import train_four_direction_force_gp as training  # noqa: E402


DEFAULT_RESULT_ROOT = (
    PROJECT_ROOT
    / "hospital_airgap_gp"
    / "results"
    / "four_direction_force_gp_v2"
)
DEFAULT_ARTIFACT = (
    DEFAULT_RESULT_ROOT / "training" / "amplitude_phase_force_prior_v2.json"
)
DEFAULT_STRENGTHS = (0.0, 0.1, 0.25, 0.5, 0.75, 1.0)


def load_parameters(path: Path):
    with path.open() as stream:
        artifact = json.load(stream)
    kernels = {}
    means = {}
    for feature in training.FEATURES:
        values = artifact["gp"][feature]
        kernels[feature] = {
            "lengthscale_x": float(values["lengthscale_x_normalized"]),
            "lengthscale_y": float(values["lengthscale_y_normalized"]),
            "signal_std": float(values["signal_std_normalized"]),
            "noise_std": float(values["noise_std_normalized"]),
        }
        means[feature] = {
            "target_mean": float(values["target_mean"]),
            "target_std": float(values["target_std"]),
            "force_directional_slope": float(
                artifact["force_prior"]["feature_directional_slopes"][feature]
            ),
            "prior_strength": 1.0,
        }
    betas = {
        "amplitude_error_log": float(
            artifact["uncertainty"]["beta_amplitude"]
        ),
        "phase_error_log": float(artifact["uncertainty"]["beta_phase"]),
    }
    return artifact, kernels, means, betas


def write_csv(path: Path, rows: list[dict]):
    path.parent.mkdir(parents=True, exist_ok=True)
    with path.open("w", newline="") as stream:
        writer = csv.DictWriter(stream, fieldnames=list(rows[0]))
        writer.writeheader()
        writer.writerows(rows)


def run_strength_sweep(records, kernels, means, betas, bounds, strengths):
    _, _, query, _ = training.query_grid(bounds, 0.5)
    rows = []
    for record_index, record in enumerate(records, start=1):
        true_amplitude = training.interpolate_surface(
            record, query, "amplitude_error_log"
        )
        true_phase = training.interpolate_surface(
            record, query, "phase_error_log"
        )
        true_mask = (true_amplitude <= training.BASE_THRESHOLD) | (
            true_phase <= training.BASE_THRESHOLD
        )
        true_centroid = training.centroid_values(query, true_mask)
        for budget in training.CHECKPOINTS_MM:
            indices = np.flatnonzero(
                record.cumulative_distance <= budget + 1e-9
            )
            observed = record.route_coords[indices]
            bases = {
                feature: training.kernel_basis(
                    observed, query, kernels[feature], bounds
                )
                for feature in training.FEATURES
            }
            for strength in strengths:
                scaled_means = {
                    feature: {
                        **means[feature],
                        "prior_strength": strength,
                    }
                    for feature in training.FEATURES
                }
                amplitude = training.predict_feature(
                    record,
                    observed,
                    record.amplitude_route[indices],
                    query,
                    kernels["amplitude_error_log"],
                    scaled_means["amplitude_error_log"],
                    bases["amplitude_error_log"],
                    bounds,
                    "runtime_force",
                )
                phase = training.predict_feature(
                    record,
                    observed,
                    record.phase_route[indices],
                    query,
                    kernels["phase_error_log"],
                    scaled_means["phase_error_log"],
                    bases["phase_error_log"],
                    bounds,
                    "runtime_force",
                )
                predicted_mask = (
                    amplitude["mean"] <= training.BASE_THRESHOLD
                ) | (phase["mean"] <= training.BASE_THRESHOLD)
                predicted_centroid = training.centroid_values(
                    query, predicted_mask
                )
                amplitude_lower = amplitude["mean"] - betas[
                    "amplitude_error_log"
                ] * amplitude["latent_std"]
                amplitude_upper = amplitude["mean"] + betas[
                    "amplitude_error_log"
                ] * amplitude["latent_std"]
                phase_lower = phase["mean"] - betas[
                    "phase_error_log"
                ] * phase["latent_std"]
                phase_upper = phase["mean"] + betas[
                    "phase_error_log"
                ] * phase["latent_std"]
                uncertain = ~(
                    (amplitude_upper <= training.BASE_THRESHOLD)
                    | (phase_upper <= training.BASE_THRESHOLD)
                    | (
                        (amplitude_lower > training.BASE_THRESHOLD)
                        & (phase_lower > training.BASE_THRESHOLD)
                    )
                )
                rows.append(
                    {
                        "dataset_id": record.dataset_id,
                        "scan_id": record.scan_id,
                        "angle_deg": record.angle_deg,
                        "force_quality_eligible": record.force_quality_eligible,
                        "force_strength": strength,
                        "distance_mm": budget,
                        **training.mask_scores(true_mask, predicted_mask),
                        **training.centroid_metrics(
                            true_centroid, predicted_centroid
                        ),
                        "uncertain_fraction": float(np.mean(uncertain)),
                    }
                )
        print(
            "[strength replay %02d/%02d] %s"
            % (record_index, len(records), record.scan_id)
        )
    return rows


def summarize(rows, strengths):
    summary = []
    for strength in strengths:
        for budget in training.CHECKPOINTS_MM:
            selected = [
                row
                for row in rows
                if row["force_strength"] == strength
                and row["distance_mm"] == budget
            ]
            summary.append(
                {
                    "force_strength": strength,
                    "distance_mm": budget,
                    "scan_count": len(selected),
                    "mean_mask_f1": training.finite_mean(
                        [row["mask_f1"] for row in selected]
                    ),
                    "mean_mask_iou": training.finite_mean(
                        [row["mask_iou"] for row in selected]
                    ),
                    "median_centroid_offset_mm": training.finite_median(
                        [row["centroid_offset_mm"] for row in selected]
                    ),
                    "p90_centroid_offset_mm": training.finite_quantile(
                        [row["centroid_offset_mm"] for row in selected], 0.9
                    ),
                    "mean_uncertain_fraction": training.finite_mean(
                        [row["uncertain_fraction"] for row in selected]
                    ),
                }
            )
    return summary


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--artifact", type=Path, default=DEFAULT_ARTIFACT)
    parser.add_argument("--result-root", type=Path, default=DEFAULT_RESULT_ROOT)
    parser.add_argument(
        "--strengths",
        type=float,
        nargs="+",
        default=DEFAULT_STRENGTHS,
    )
    args = parser.parse_args()
    manifest = training.load_manifest(training.DEFAULT_CONFIG)
    records = training.load_records(manifest, args.result_root)
    _, kernels, means, betas = load_parameters(args.artifact)
    bounds = tuple(
        float(value)
        for value in manifest["route"]["full_prediction_bounds_mm"]
    )
    strengths = tuple(float(value) for value in args.strengths)
    rows = run_strength_sweep(
        records, kernels, means, betas, bounds, strengths
    )
    summary = summarize(rows, strengths)
    table_dir = args.result_root / "training" / "tables"
    write_csv(table_dir / "force_strength_ablation_details.csv", rows)
    write_csv(table_dir / "force_strength_ablation_summary.csv", summary)
    for row in summary:
        if row["distance_mm"] == training.CHECKPOINTS_MM[-1]:
            print(
                "strength=%.2f F1=%.4f centroid=%.3f mm uncertain=%.1f%%"
                % (
                    row["force_strength"],
                    row["mean_mask_f1"],
                    row["median_centroid_offset_mm"],
                    100.0 * row["mean_uncertain_fraction"],
                )
            )


if __name__ == "__main__":
    main()
