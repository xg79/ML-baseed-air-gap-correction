#!/usr/bin/env python3
import argparse
import json
import sys
from datetime import datetime, timezone
from pathlib import Path

import numpy as np

from gp_common import load_config, load_severity_dataset, write_csv
from plot_route_experiment import (
    plot_positive_stop_summary,
    plot_route_geometry,
    plot_route_progress_summary,
)
from route_common import (
    build_replay_surface,
    build_routes,
    derive_positive_stop_rows,
    evenly_subsample,
    evaluate_direct_observations,
    evaluate_route_reconstruction,
    prefix_indices,
    reconstruct_route_prefix,
    route_coverage,
    route_distance_budgets,
    summarize_positive_stop_rows,
    summarize_route_rows,
)


PROJECT_ROOT = Path(__file__).resolve().parents[2]
DEFAULT_CONFIG = (
    Path(__file__).resolve().parents[1]
    / "configs"
    / "route_experiment.yaml"
)


def resolve_project_path(path):
    path = Path(path)
    return path if path.is_absolute() else PROJECT_ROOT / path


def eligible_severity_files(config, severity_dir):
    allowed = {
        str(region).strip().lower()
        for region in config["data"]["allowed_region_types"]
    }
    selected = []
    for path in sorted(Path(severity_dir).glob("*_severity.npz")):
        dataset = load_severity_dataset(path)
        metadata = dataset.get("metadata", {})
        region = str(metadata.get("region_type", "")).strip().lower()
        if region not in allowed:
            continue
        if "excised" in dataset["source_file"].lower():
            continue
        selected.append(path)
    return selected


def geometry_row(dataset, route, coverage, spot_size_mm):
    metadata = dataset.get("metadata", {})
    width, height = np.ptp(dataset["coords"], axis=0)
    measured_raster_length = float(
        np.sum(
            np.linalg.norm(
                np.diff(dataset["coords"], axis=0), axis=1
            )
        )
    )
    return {
        "scan_id": dataset["scan_id"],
        "patient_id": metadata.get("patient_id", ""),
        "region_type": metadata.get("region_type", ""),
        "route": route.name,
        "route_design": route.design,
        "width_mm": float(width),
        "height_mm": float(height),
        "spot_size_mm": float(spot_size_mm),
        "nominal_pitch_mm": route.nominal_pitch_mm,
        "full_route_length_mm": route.length_mm,
        "measured_raster_path_length_mm": measured_raster_length,
        "route_fraction_of_measured_raster": (
            route.length_mm / measured_raster_length
        ),
        "full_spot_coverage_fraction": coverage["coverage_fraction"],
        "maximum_distance_to_path_mm": coverage[
            "maximum_uncovered_distance_mm"
        ],
        "simulated_from_full_raster": 1,
    }


def mean_field(rows, name):
    values = [
        float(row[name])
        for row in rows
        if row.get(name, "") not in {"", None}
    ]
    return float(np.mean(values)) if values else float("nan")


def summarize_geometry_rows(rows):
    groups = {}
    for row in rows:
        groups.setdefault(row["route"], []).append(row)
    summary = []
    for route, group in sorted(groups.items()):
        summary.append(
            {
                "route": route,
                "route_design": group[0]["route_design"],
                "n_scans": len(group),
                "mean_full_route_length_mm": mean_field(
                    group, "full_route_length_mm"
                ),
                "mean_measured_raster_path_length_mm": mean_field(
                    group, "measured_raster_path_length_mm"
                ),
                "mean_route_fraction_of_measured_raster": mean_field(
                    group, "route_fraction_of_measured_raster"
                ),
                "mean_nominal_pitch_mm": mean_field(
                    group, "nominal_pitch_mm"
                ),
                "mean_spot_coverage_fraction": mean_field(
                    group, "full_spot_coverage_fraction"
                ),
                "worst_maximum_distance_to_path_mm": max(
                    float(row["maximum_distance_to_path_mm"])
                    for row in group
                ),
                "spot_size_mm": mean_field(group, "spot_size_mm"),
                "simulated_from_full_raster": 1,
            }
        )
    return summary


def write_results_report(path, geometry, summary, policy_summary, scan_count):
    def formatted(row, field, digits=3):
        value = row.get(field, "")
        if value in {"", None}:
            return "n/a"
        return f"{float(value):.{digits}f}"

    geometry_groups = {}
    for row in geometry:
        geometry_groups.setdefault(row["route"], []).append(row)
    endpoint_rows = [
        row
        for row in summary
        if row["checkpoint"] == "full" and row["method"] == "gp"
    ]
    endpoint_rows.sort(key=lambda row: row["route"])
    equal_distance_rows = [
        row
        for row in summary
        if row["checkpoint"] == "200"
        and row["method"] == "gp"
        and row["route"]
        in {
            "zigzag_12",
            "spiral_overlap",
            "hybrid_perimeter_zigzag",
        }
    ]
    equal_distance_rows.sort(key=lambda row: row["route"])
    policy_summary = sorted(
        policy_summary, key=lambda row: (row["route"], row["method"])
    )

    lines = [
        "# Continuous Route Experiment",
        "",
        f"- Generated: {datetime.now(timezone.utc).isoformat()}",
        f"- Scans: {scan_count} control/ROI scans; excised scans excluded",
        "- Sensor spot diameter: 3.0 mm",
        "- Route observations: simulated replay from the complete measured "
        "hospital raster",
        "",
        "## Full Route Geometry",
        "",
        "| Route | Mean length (mm) | Fraction of measured raster | "
        "Mean pitch (mm) | Mean 3 mm spot coverage | "
        "Worst max distance (mm) |",
        "|---|---:|---:|---:|---:|---:|",
    ]
    for route, group in sorted(geometry_groups.items()):
        lines.append(
            f"| {route} | {mean_field(group, 'full_route_length_mm'):.1f} | "
            f"{mean_field(group, 'route_fraction_of_measured_raster'):.3f} | "
            f"{mean_field(group, 'nominal_pitch_mm'):.2f} | "
            f"{mean_field(group, 'full_spot_coverage_fraction'):.3f} | "
            f"{max(float(row['maximum_distance_to_path_mm']) for row in group):.2f} |"
        )

    lines.extend(
        [
            "",
            "## Equal 200 mm Stage Budget",
            "",
            "| Route | Spot coverage | RMSE | Centroid error (mm) | "
            "Direction agreement | Missed action |",
            "|---|---:|---:|---:|---:|---:|",
        ]
    )
    for row in equal_distance_rows:
        lines.append(
            f"| {row['route']} | "
            f"{formatted(row, 'mean_spot_coverage_fraction')} | "
            f"{formatted(row, 'mean_full_field_rmse')} | "
            f"{formatted(row, 'mean_centroid_error_mm', 2)} | "
            f"{formatted(row, 'direction_agreement')} | "
            f"{formatted(row, 'missed_action_rate')} |"
        )

    lines.extend(
        [
            "",
            "## GP At Full Route",
            "",
            "| Route | Distance (mm) | Spot coverage | RMSE | "
            "Centroid error (mm) | Direction agreement | Missed action |",
            "|---|---:|---:|---:|---:|---:|---:|",
        ]
    )
    for row in endpoint_rows:
        lines.append(
            f"| {row['route']} | "
            f"{formatted(row, 'mean_actual_distance_mm', 1)} | "
            f"{formatted(row, 'mean_spot_coverage_fraction')} | "
            f"{formatted(row, 'mean_full_field_rmse')} | "
            f"{formatted(row, 'mean_centroid_error_mm', 2)} | "
            f"{formatted(row, 'direction_agreement')} | "
            f"{formatted(row, 'missed_action_rate')} |"
        )

    lines.extend(
        [
            "",
            "## Conservative Positive-Stop Policy",
            "",
            "The policy never declares good contact early. It stops only after "
            "two consecutive checkpoints predict the same actionable "
            "direction and measured severity exceeds the fixed threshold. "
            "The GP policy additionally requires peak gap probability of at "
            "least 0.95; the direct policy requires at least five gap-like "
            "points and a top-five mean severity of at least 2.0.",
            "",
            "| Route | Method | Mean selected distance (mm) | Early stop | "
            "Correct early / action scans | Wrong early / action scans | "
            "False early / no-action scans |",
            "|---|---|---:|---:|---:|---:|---:|",
        ]
    )
    for row in policy_summary:
        lines.append(
            f"| {row['route']} | {row['method']} | "
            f"{formatted(row, 'mean_selected_distance_mm', 1)} | "
            f"{formatted(row, 'early_positive_stop_rate')} | "
            f"{formatted(row, 'correct_early_action_rate_among_actions')} | "
            f"{formatted(row, 'wrong_early_action_rate_among_actions')} | "
            f"{formatted(row, 'false_early_action_rate_among_no_action')} |"
        )

    lines.extend(
        [
            "",
            "## Interpretation Boundary",
            "",
            "The spiral was not physically acquired in hospital. Its values are "
            "sampled from a linear interpolation of the complete 1 mm raster, "
            "so this is a route-planning replay, not independent evidence that "
            "the spiral will achieve the same clinical performance.",
            "",
            "The action reference is still the complete THz severity field, "
            "not a manual correctable-versus-non-correctable label. The policy "
            "therefore cannot yet be used as a robot controller.",
            "",
        ]
    )
    path = Path(path)
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text("\n".join(lines))


def main():
    parser = argparse.ArgumentParser(
        description="Compare continuous zig-zag and outer-in spiral routes."
    )
    parser.add_argument("--config", default=str(DEFAULT_CONFIG))
    parser.add_argument("--severity-dir")
    parser.add_argument("--output-dir")
    parser.add_argument("--max-scans", type=int)
    parser.add_argument("--no-figures", action="store_true")
    args = parser.parse_args()

    config = load_config(args.config)
    severity_dir = resolve_project_path(
        args.severity_dir or config["data"]["severity_dir"]
    )
    output_dir = (
        Path(args.output_dir).resolve()
        if args.output_dir
        else Path(__file__).resolve().parents[1]
        / "results"
        / "route_experiment"
    )
    table_dir = output_dir / "tables"
    figure_dir = output_dir / "figures"
    route_output_dir = output_dir / "route_definitions"
    for directory in [table_dir, figure_dir, route_output_dir]:
        directory.mkdir(parents=True, exist_ok=True)

    severity_files = eligible_severity_files(
        config, severity_dir
    )
    if args.max_scans is not None:
        severity_files = severity_files[: args.max_scans]
    if not severity_files:
        raise SystemExit("No eligible control/ROI severity datasets found.")

    spot_size = float(config["sensor"]["spot_size_mm"])
    route_config = config["routes"]
    evaluation_config = dict(config["evaluation"])
    evaluation_config["spot_size_mm"] = spot_size
    model_config = config["model"]
    max_observations = int(model_config["max_observations"])
    progress_step = float(route_config["progress_step_mm"])
    progress_every = int(config["runtime"]["progress_every"])
    max_figures = int(config["runtime"]["max_route_figures"])

    geometry_rows = []
    metric_rows = []
    errors = []
    figure_count = 0
    print(
        f"Route replay: {len(severity_files)} scans, spot={spot_size} mm, "
        f"checkpoint={progress_step} mm"
    )
    for scan_index, severity_path in enumerate(severity_files, start=1):
        try:
            dataset = load_severity_dataset(severity_path)
            replay = build_replay_surface(
                dataset["coords"], dataset["severity"]
            )
            routes = build_routes(
                dataset["coords"], route_config, spot_size
            )
            zigzag_12_length = routes["zigzag_12"].length_mm

            if not args.no_figures and figure_count < max_figures:
                plot_route_geometry(
                    dataset,
                    routes,
                    figure_dir
                    / f"{dataset['scan_id']}__route_geometry.png",
                )
                figure_count += 1

            np.savez_compressed(
                route_output_dir / f"{dataset['scan_id']}__routes.npz",
                scan_id=dataset["scan_id"],
                **{
                    f"{name}__points": route.points.astype(np.float32)
                    for name, route in routes.items()
                },
                **{
                    f"{name}__distance": route.cumulative_distance.astype(
                        np.float32
                    )
                    for name, route in routes.items()
                },
            )

            for route in routes.values():
                full_coverage = route_coverage(
                    dataset["coords"], route.points, spot_size
                )
                geometry_rows.append(
                    geometry_row(
                        dataset, route, full_coverage, spot_size
                    )
                )
                route_values = replay(route.points)
                budgets = route_distance_budgets(
                    route, progress_step
                )
                for budget in budgets:
                    traversed_indices = prefix_indices(route, budget)
                    model_indices = evenly_subsample(
                        traversed_indices, max_observations
                    )
                    traversed_points = route.points[traversed_indices]
                    traversed_values = route_values[traversed_indices]
                    observed_points = route.points[model_indices]
                    observed_values = route_values[model_indices]
                    coverage = route_coverage(
                        dataset["coords"],
                        traversed_points,
                        spot_size,
                    )
                    reconstructions = reconstruct_route_prefix(
                        dataset["coords"],
                        observed_points,
                        observed_values,
                        model_config,
                    )
                    checkpoint = (
                        "full"
                        if budget >= route.length_mm - 1e-6
                        else str(int(round(budget)))
                    )
                    for method, reconstruction in reconstructions.items():
                        metric_rows.append(
                            evaluate_route_reconstruction(
                                dataset,
                                route,
                                budget,
                                checkpoint,
                                traversed_points,
                                traversed_values,
                                observed_points,
                                observed_values,
                                coverage,
                                method,
                                reconstruction,
                                evaluation_config,
                                zigzag_12_length,
                            )
                        )
                    metric_rows.append(
                        evaluate_direct_observations(
                            dataset,
                            route,
                            budget,
                            checkpoint,
                            traversed_points,
                            traversed_values,
                            coverage,
                            evaluation_config,
                            zigzag_12_length,
                        )
                    )
        except Exception as exc:
            errors.append(
                {
                    "scan_id": severity_path.stem,
                    "error": repr(exc),
                }
            )
            print(
                f"Warning: {severity_path.name}: {exc}",
                file=sys.stderr,
            )

        if scan_index % progress_every == 0 or scan_index == len(
            severity_files
        ):
            write_csv(table_dir / "route_geometry.csv", geometry_rows)
            write_csv(table_dir / "route_progress_per_scan.csv", metric_rows)
            print(
                f"[{scan_index}/{len(severity_files)}] "
                f"metric_rows={len(metric_rows)}, errors={len(errors)}"
            )

    progress_summary = summarize_route_rows(metric_rows)
    policy_rows = []
    for method in ("direct", "gp"):
        policy_rows.extend(
            derive_positive_stop_rows(
                metric_rows,
                config["early_positive_stop"],
                method=method,
            )
        )
    policy_summary = summarize_positive_stop_rows(policy_rows)
    geometry_summary = summarize_geometry_rows(geometry_rows)
    write_csv(table_dir / "route_geometry.csv", geometry_rows)
    write_csv(
        table_dir / "route_geometry_summary.csv", geometry_summary
    )
    write_csv(table_dir / "route_progress_per_scan.csv", metric_rows)
    write_csv(
        table_dir / "route_progress_summary.csv", progress_summary
    )
    write_csv(
        table_dir / "positive_stop_per_scan.csv", policy_rows
    )
    write_csv(
        table_dir / "positive_stop_summary.csv", policy_summary
    )
    policy_sweep_summary = []
    policy_sweep_per_scan = []
    for policy_variant in config.get(
        "early_positive_stop_sweep", []
    ):
        for method in ("direct", "gp"):
            variant_rows = derive_positive_stop_rows(
                metric_rows, policy_variant, method=method
            )
            for row in variant_rows:
                per_scan_row = dict(row)
                per_scan_row["policy"] = policy_variant["name"]
                per_scan_row["stable_checkpoints"] = policy_variant[
                    "stable_checkpoints"
                ]
                per_scan_row["minimum_distance_mm"] = policy_variant[
                    "minimum_distance_mm"
                ]
                per_scan_row[
                    "minimum_peak_gap_probability"
                ] = policy_variant.get(
                    "minimum_peak_gap_probability", ""
                )
                per_scan_row[
                    "minimum_direct_top5_severity"
                ] = policy_variant.get(
                    "minimum_direct_top5_severity", ""
                )
                per_scan_row[
                    "minimum_direct_gap_points"
                ] = policy_variant.get(
                    "minimum_direct_gap_points", ""
                )
                policy_sweep_per_scan.append(per_scan_row)
            for row in summarize_positive_stop_rows(variant_rows):
                sweep_row = dict(row)
                sweep_row["policy"] = policy_variant["name"]
                sweep_row["stable_checkpoints"] = policy_variant[
                    "stable_checkpoints"
                ]
                sweep_row["minimum_distance_mm"] = policy_variant[
                    "minimum_distance_mm"
                ]
                sweep_row[
                    "minimum_peak_gap_probability"
                ] = policy_variant.get(
                    "minimum_peak_gap_probability", ""
                )
                sweep_row[
                    "minimum_direct_top5_severity"
                ] = policy_variant.get(
                    "minimum_direct_top5_severity", ""
                )
                sweep_row[
                    "minimum_direct_gap_points"
                ] = policy_variant.get(
                    "minimum_direct_gap_points", ""
                )
                policy_sweep_summary.append(sweep_row)
    write_csv(
        table_dir / "positive_stop_policy_per_scan.csv",
        policy_sweep_per_scan,
    )
    write_csv(
        table_dir / "positive_stop_policy_sweep.csv",
        policy_sweep_summary,
    )
    write_csv(
        table_dir / "route_experiment_errors.csv",
        errors,
        fieldnames=["scan_id", "error"],
    )

    if not args.no_figures:
        plot_route_progress_summary(
            progress_summary,
            figure_dir / "route_progress_summary.png",
        )
        plot_positive_stop_summary(
            policy_summary,
            figure_dir / "positive_stop_summary.png",
        )
    write_results_report(
        output_dir / "ROUTE_EXPERIMENT_RESULTS.md",
        geometry_rows,
        progress_summary,
        policy_summary,
        len({row["scan_id"] for row in metric_rows}),
    )
    metadata = {
        "config": str(Path(args.config).resolve()),
        "scans_requested": len(severity_files),
        "scans_evaluated": len(
            {row["scan_id"] for row in metric_rows}
        ),
        "allowed_region_types": config["data"]["allowed_region_types"],
        "excised_scan_count": 0,
        "spot_size_mm": spot_size,
        "spot_size_interpretation": "diameter",
        "path_sample_spacing_mm": float(
            route_config["path_sample_spacing_mm"]
        ),
        "progress_step_mm": progress_step,
        "max_model_observations": max_observations,
        "replay_interpolation": "linear_with_nearest_boundary_fill",
        "action_reference": "complete_measured_thz_severity_field",
        "decision_methods": {
            "direct": "descriptor_from_traversed_measurements_only_no_map",
            "gp": "matern_5_2_field_reconstruction_from_same_route_prefix",
        },
        "policy_sweep": [
            variant["name"]
            for variant in config.get(
                "early_positive_stop_sweep", []
            )
        ],
        "routes": sorted(
            {row["route"] for row in geometry_rows}
        ),
        "metric_rows": len(metric_rows),
        "errors": len(errors),
        "simulated_from_full_raster": True,
    }
    (output_dir / "run_metadata.json").write_text(
        json.dumps(metadata, indent=2) + "\n"
    )
    print(f"Saved route experiment: {output_dir}")
    print(json.dumps(metadata, indent=2))


if __name__ == "__main__":
    main()
