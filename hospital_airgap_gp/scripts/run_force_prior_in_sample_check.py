#!/usr/bin/env python3
"""Train the shared GP kernel on the force-bagged scans and test on those same scans.

Deliberately no leave-one-scan-out: fit one shared kernel on every scan that has
a usable force-prior bag, then replay each of those same scans' sparse outer-in
route (the same route-sampling machinery used for training and for the LOSO
harness) to see how the trained kernel and force prior predict the data they
were fit on.
"""

import argparse
import json
import sys
from pathlib import Path

import numpy as np

SCRIPT_DIR = Path(__file__).resolve().parent
if str(SCRIPT_DIR) not in sys.path:
    sys.path.insert(0, str(SCRIPT_DIR))

from run_table_scan_gp_experiment import (  # noqa: E402
    DEFAULT_EXCLUSION_MANIFEST,
    DEFAULT_INPUT_DIRS,
    FEATURES,
    METHODS,
    ORIGINAL_BASE_THRESHOLD,
    POLICIES,
    apply_early_stop_policy,
    apply_quality_exclusions,
    fit_force_prior_slopes,
    force_prior_gap_directions,
    load_exclusion_manifest,
    preprocess_scans,
    run_fold_predictions,
    summarize_checkpoints,
    summarize_early_stop,
    tune_shared_kernel,
    write_csv,
)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--input-dir", action="append", dest="input_dirs")
    parser.add_argument(
        "--output-dir",
        default=str(
            Path(__file__).resolve().parents[1]
            / "results"
            / "force_prior_in_sample_check"
        ),
    )
    parser.add_argument("--surface-grid-spacing-mm", type=float, default=0.5)
    parser.add_argument("--pitch-mm", type=float, default=4.0)
    parser.add_argument("--route-spacing-mm", type=float, default=0.5)
    parser.add_argument("--checkpoint-step-mm", type=float, default=25.0)
    parser.add_argument("--max-observations", type=int, default=192)
    parser.add_argument("--base-threshold", type=float, default=ORIGINAL_BASE_THRESHOLD)
    parser.add_argument("--optimizer-maxiter", type=int, default=80)
    parser.add_argument("--optimizer-restarts", type=int, default=3)
    parser.add_argument("--force-prior-strength", type=float, default=1.0)
    parser.add_argument(
        "--route-inset-mm",
        type=float,
        default=0.0,
        help=(
            "If >0, skip the outer rim and jump straight from the fixed "
            "start point to an inset square this many mm in from each edge, "
            "instead of the default full outer-in spiral."
        ),
    )
    parser.add_argument(
        "--exclusion-manifest", default=str(DEFAULT_EXCLUSION_MANIFEST)
    )
    args = parser.parse_args()

    input_dirs = [
        Path(path).resolve() for path in (args.input_dirs or DEFAULT_INPUT_DIRS)
    ]
    output_dir = Path(args.output_dir).resolve()
    table_dir = output_dir / "tables"
    table_dir.mkdir(parents=True, exist_ok=True)

    all_records, _ = preprocess_scans(
        input_dirs, output_dir, args.surface_grid_spacing_mm
    )
    exclusions, _ = load_exclusion_manifest(args.exclusion_manifest)
    records, _ = apply_quality_exclusions(all_records, exclusions)

    slopes = fit_force_prior_slopes(records)
    gap_directions = force_prior_gap_directions(records)
    force_records = [
        record for record in records if record.scan_id in gap_directions
    ]
    if not force_records:
        raise RuntimeError("no scans have a usable force-prior bag")
    print(
        f"training + testing in-sample on {len(force_records)} force-bagged "
        f"scan(s): {', '.join(record.scan_id for record in force_records)}"
    )

    tuned_parameters = {
        feature: tune_shared_kernel(
            force_records,
            feature,
            args.pitch_mm,
            args.route_spacing_mm,
            args.max_observations,
            gap_directions,
            slopes,
            args.force_prior_strength,
            args.optimizer_maxiter,
            args.optimizer_restarts,
            route_inset_mm=args.route_inset_mm,
        )
        for feature in FEATURES
    }
    for feature, parameters in tuned_parameters.items():
        print(
            f"{feature}: lengthscale={parameters['lengthscale_x_mm']:.2f}mm "
            f"signal_std={parameters['signal_std']:.3f} "
            f"noise_std={parameters['noise_std']:.3f}"
        )

    # Deployment artifact: same "kernels[feature] = {lengthscale_x,
    # lengthscale_y, signal_std, noise_std, target_mean, target_std}" shape
    # run_force_prior_replay.py's load_deployment_parameters() expects.
    kernel_artifact = {"kernels": {}}
    for feature, parameters in tuned_parameters.items():
        values = np.concatenate(
            [
                np.asarray(getattr(record, feature), dtype=np.float64).ravel()
                for record in force_records
            ]
        )
        values = values[np.isfinite(values)]
        kernel_artifact["kernels"][feature] = {
            **parameters,
            "target_mean": float(np.mean(values)),
            "target_std": float(np.std(values)),
            "target_scaling": "pooled_force_prior_training_surfaces",
        }
    kernel_artifact["training"] = {
        "route_inset_mm": args.route_inset_mm,
        "pitch_mm": args.pitch_mm,
        "route_spacing_mm": args.route_spacing_mm,
        "max_observations": args.max_observations,
        "force_prior_strength": args.force_prior_strength,
        "force_prior_training_scan_ids": [
            f"{record.source_group}/{record.scan_id}" for record in force_records
        ],
    }
    kernel_artifact_path = output_dir / "trained_table_gp_kernel.json"
    kernel_artifact_path.write_text(json.dumps(kernel_artifact, indent=2))
    print(f"Kernel artifact written to {kernel_artifact_path}")

    checkpoint_rows = []
    for record in force_records:
        rows, _, _ = run_fold_predictions(
            record,
            tuned_parameters,
            args.pitch_mm,
            args.route_spacing_mm,
            args.checkpoint_step_mm,
            args.max_observations,
            args.base_threshold,
            route_inset_mm=args.route_inset_mm,
        )
        checkpoint_rows.extend(rows)

    early_rows = []
    for record in force_records:
        for method in METHODS:
            scan_method_rows = [
                row
                for row in checkpoint_rows
                if row["scan_id"] == record.scan_id and row["method"] == method
            ]
            for policy in POLICIES:
                early_rows.append(apply_early_stop_policy(scan_method_rows, policy))

    checkpoint_summary = summarize_checkpoints(checkpoint_rows)
    early_summary = summarize_early_stop(early_rows)

    write_csv(table_dir / "checkpoint_predictions.csv", checkpoint_rows)
    write_csv(table_dir / "checkpoint_summary.csv", checkpoint_summary)
    write_csv(table_dir / "early_stop_per_scan.csv", early_rows)
    write_csv(table_dir / "early_stop_summary.csv", early_summary)

    full_rows = [row for row in checkpoint_rows if row["checkpoint"] == "full"]
    for method in METHODS:
        method_rows = [row for row in full_rows if row["method"] == method]
        correct = sum(int(row["exact_label_correct"]) for row in method_rows)
        print(
            f"{method:6s} full-route exact_label_accuracy="
            f"{correct}/{len(method_rows)} "
            f"({100 * correct / len(method_rows):.0f}%)"
        )

    for row in early_summary:
        if row["policy"] != "balanced":
            continue
        print(
            f"{row['method']:6s} balanced: "
            f"mean_saved={float(row['mean_saved_distance_fraction']) * 100:.1f}% "
            f"exact_label_accuracy={float(row['exact_label_accuracy']) * 100:.0f}%"
        )

    print(f"Results written to {output_dir}")


if __name__ == "__main__":
    main()
