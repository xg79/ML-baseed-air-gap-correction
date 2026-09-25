#!/usr/bin/env python3
import argparse
import csv
import json
import sys
from datetime import datetime, timezone
from pathlib import Path

from gp_common import (
    PROJECT_ROOT,
    aggregate_rows,
    build_severity_dataset,
    evaluate_reconstruction,
    load_config,
    load_severity_dataset,
    make_sparse_selection,
    reconstruct_methods,
    save_gp_output,
    save_sparse_selection,
    scan_paths_from_manifest,
    write_csv,
)
from plot_gp_results import plot_gp_result


DEFAULT_CONFIG = Path(__file__).resolve().parents[1] / "configs" / "gp_config.yaml"


def project_path(value):
    path = Path(value)
    return path if path.is_absolute() else PROJECT_ROOT / path


def infer_allowed_region(path, allowed_region_types):
    allowed = {
        str(region).strip().lower(): str(region).strip()
        for region in allowed_region_types
    }
    if any("excised" in part.lower() for part in path.parts):
        return None
    candidates = [path.stem, *reversed(path.parent.parts)]
    for candidate in candidates:
        normalized = candidate.strip().lower()
        for region_lower, configured_name in allowed.items():
            if normalized == region_lower or normalized.startswith(
                region_lower + "_"
            ):
                return configured_name
    return None


def discover_input_scans(input_dir, allowed_region_types):
    scans = []
    for path in sorted(Path(input_dir).resolve().rglob("*.npz")):
        region_type = infer_allowed_region(path, allowed_region_types)
        if region_type is None:
            continue
        try:
            with path.open("rb"):
                pass
        except OSError:
            continue
        scans.append(
            {
                "scan_id": path.stem,
                "raw_file_path": path,
                "date_folder": "",
                "patient_id": "",
                "region_type": region_type,
            }
        )
    return scans


def write_run_report(path, summary, scan_count, config, target, errors):
    gp_rows = [row for row in summary if row["method"] == "gp"]
    best_by_count = {}
    for row in gp_rows:
        line_count = int(row["line_count"])
        current = best_by_count.get(line_count)
        if current is None or float(row["mean_rmse"]) < float(
            current["mean_rmse"]
        ):
            best_by_count[line_count] = row

    lines = [
        "# GP Sparse-Line Reconstruction Run",
        "",
        f"- Generated: {datetime.now(timezone.utc).isoformat()}",
        f"- Scans evaluated: {scan_count}",
        (
            "- Allowed regions: "
            f"`{', '.join(config['data'].get('allowed_region_types', ['control', 'ROI']))}` "
            "(paths containing `excised` are rejected)"
        ),
        f"- Target: `{target}`",
        (
            "- Severity threshold: "
            f"`{config['evaluation']['severity_threshold']}` "
            f"({config['evaluation'].get('threshold_source', 'fixed')})"
        ),
        f"- Skipped or failed scan/configuration operations: {len(errors)}",
        "",
        "## Best GP field RMSE at each line count",
        "",
        "| Lines | Pattern | Scan fraction | RMSE | Centroid error (mm) | "
        "Direction agreement | False-safe rate* | 95% coverage |",
        "|---:|---|---:|---:|---:|---:|---:|---:|",
    ]
    for line_count, row in sorted(best_by_count.items()):
        def number(name, digits=3):
            value = row.get(name, "")
            return "n/a" if value == "" else f"{float(value):.{digits}f}"

        lines.append(
            f"| {line_count} | {row['pattern']} | "
            f"{number('mean_scan_fraction')} | {number('mean_rmse')} | "
            f"{number('mean_centroid_error_mm', 2)} | "
            f"{number('direction_agreement')} | "
            f"{number('false_safe_rate')} | {number('coverage_95')} |"
        )

    eight_line_rows = [
        row for row in summary if int(row["line_count"]) == 8
    ]
    lines.extend(
        [
            "",
            "## Eight-line method comparison",
            "",
            "| Pattern | Method | RMSE | Centroid error (mm) | "
            "Direction agreement | False-safe rate* |",
            "|---|---|---:|---:|---:|---:|",
        ]
    )
    for row in eight_line_rows:
        def number(name, digits=3):
            value = row.get(name, "")
            return "n/a" if value == "" else f"{float(value):.{digits}f}"

        lines.append(
            f"| {row['pattern']} | {row['method']} | "
            f"{number('mean_rmse')} | "
            f"{number('mean_centroid_error_mm', 2)} | "
            f"{number('direction_agreement')} | "
            f"{number('false_safe_rate')} |"
        )

    lines.extend(
        [
            "",
            "\\* False-safe rate is conditional on scans whose full measured "
            "severity reference indicates an action rather than good contact.",
            "",
            "## Interpretation limits",
            "",
            "The full measured scan is a retrospective reference, not an "
            "independent optical air-gap ground truth. The GP reconstructs the "
            "existing THz rule-based severity field and cannot by itself "
            "separate correctable probe tilt from scars, dry skin, local "
            "topography, or other tissue effects.",
            "",
            "Rows with different line counts reuse the same scan and must not "
            "be treated as independent samples. Kernel settings and the fixed "
            "severity threshold were not tuned on held-out patients in this "
            "proof of concept.",
            "",
        ]
    )
    path = Path(path)
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text("\n".join(lines))


def main():
    parser = argparse.ArgumentParser(
        description="Run the hospital sparse-line GP proof-of-concept."
    )
    parser.add_argument("--config", default=str(DEFAULT_CONFIG))
    source = parser.add_mutually_exclusive_group()
    source.add_argument("--manifest")
    source.add_argument("--input-dir", "--input_dir")
    parser.add_argument("--output-dir", "--output_dir")
    parser.add_argument("--target")
    parser.add_argument(
        "--patterns",
        nargs="+",
        choices=["prefix", "uniform", "progressive"],
    )
    parser.add_argument(
        "--line-counts", "--line_counts", nargs="+", type=int
    )
    parser.add_argument("--max-scans", "--max_scans", type=int)
    parser.add_argument("--points-per-line", type=int)
    parser.add_argument("--no-plots", action="store_true")
    parser.add_argument("--force", action="store_true")
    args = parser.parse_args()

    config = load_config(args.config)
    gp_root = Path(__file__).resolve().parents[1]
    output_dir = (
        Path(args.output_dir).resolve()
        if args.output_dir
        else gp_root / "results"
    )
    target = args.target or config["severity"]["target"]
    patterns = args.patterns or config["patterns"]["names"]
    line_counts = [
        int(value)
        for value in (
            args.line_counts or config["patterns"]["line_counts"]
        )
    ]
    points_per_line = (
        args.points_per_line
        if args.points_per_line is not None
        else int(config["selection"]["points_per_line"])
    )

    allowed_region_types = config["data"].get(
        "allowed_region_types", ["control", "ROI"]
    )
    if args.input_dir:
        scans = discover_input_scans(
            args.input_dir, allowed_region_types
        )
    else:
        manifest = project_path(
            args.manifest or config["data"]["manifest"]
        )
        scans = scan_paths_from_manifest(
            manifest,
            bool(config["data"].get("require_training_use", True)),
            allowed_region_types,
        )
    if args.max_scans is not None:
        scans = scans[: args.max_scans]
    if not scans:
        raise SystemExit("No usable input scans were found.")

    feature_dir = project_path(config["data"]["processed_feature_dir"])
    severity_dir = output_dir / "gp_outputs" / "severity"
    selection_dir = output_dir / "gp_outputs" / "selections"
    reconstruction_dir = output_dir / "gp_outputs" / "reconstructions"
    figure_dir = output_dir / "figures"
    table_dir = output_dir / "tables"
    for directory in [
        severity_dir,
        selection_dir,
        reconstruction_dir,
        figure_dir,
        table_dir,
    ]:
        directory.mkdir(parents=True, exist_ok=True)

    all_rows = []
    errors = []
    plot_count = 0
    save_counts = {
        int(value)
        for value in config["runtime"].get("save_output_line_counts", [])
    }
    plot_counts = {
        int(value)
        for value in config["runtime"].get("plot_line_counts", [])
    }
    plot_patterns = set(
        config["runtime"].get("plot_patterns", patterns)
    )
    max_plots = int(config["runtime"].get("max_plots", 0))
    progress_every = int(config["runtime"].get("progress_every", 5))

    print(
        f"Running {len(scans)} scans, patterns={patterns}, "
        f"line_counts={line_counts}, points_per_line={points_per_line}"
    )
    for scan_index, scan in enumerate(scans, start=1):
        scan_id = scan["scan_id"]
        severity_path = severity_dir / f"{scan_id}_severity.npz"
        processed_feature = feature_dir / f"{scan_id}_airgap.npz"
        try:
            if args.force or not severity_path.exists():
                build_severity_dataset(
                    scan["raw_file_path"],
                    severity_path,
                    scan_id,
                    cached_feature_path=processed_feature,
                    metadata={
                        "date_folder": scan.get("date_folder", ""),
                        "patient_id": scan.get("patient_id", ""),
                        "region_type": scan.get("region_type", ""),
                    },
                )
            dataset = load_severity_dataset(severity_path, target)
        except Exception as exc:
            errors.append(
                {
                    "scan_id": scan_id,
                    "stage": "build_or_load_severity",
                    "pattern": "",
                    "line_count": "",
                    "error": repr(exc),
                }
            )
            print(f"[{scan_index}/{len(scans)}] Skip {scan_id}: {exc}")
            continue

        full_line_count = len(dataset["line_summary"])
        for pattern in patterns:
            for line_count in line_counts:
                if line_count >= full_line_count:
                    errors.append(
                        {
                            "scan_id": scan_id,
                            "stage": "selection_skipped",
                            "pattern": pattern,
                            "line_count": line_count,
                            "error": (
                                f"requires held-out line; full scan has "
                                f"{full_line_count}"
                            ),
                        }
                    )
                    continue
                try:
                    selection = make_sparse_selection(
                        dataset, pattern, line_count, points_per_line
                    )
                    selection_path = (
                        selection_dir
                        / f"{scan_id}__{pattern}{line_count}_selection.npz"
                    )
                    save_sparse_selection(
                        selection_path, selection, dataset["scan_id"]
                    )
                    reconstructions = reconstruct_methods(
                        dataset, selection, config
                    )
                    for method, reconstruction in reconstructions.items():
                        all_rows.append(
                            evaluate_reconstruction(
                                dataset,
                                selection,
                                method,
                                reconstruction,
                                config["evaluation"],
                            )
                        )

                    gp_result = reconstructions["gp"]
                    if line_count in save_counts:
                        gp_output = (
                            reconstruction_dir
                            / f"{scan_id}__{pattern}{line_count}_gp.npz"
                        )
                        save_gp_output(
                            gp_output,
                            dataset,
                            selection,
                            gp_result,
                            config["evaluation"],
                        )
                    should_plot = (
                        not args.no_plots
                        and plot_count < max_plots
                        and line_count in plot_counts
                        and pattern in plot_patterns
                    )
                    if should_plot:
                        plot_gp_result(
                            dataset,
                            selection,
                            gp_result,
                            config["evaluation"],
                            figure_dir
                            / f"{scan_id}__{pattern}{line_count}_gp.png",
                        )
                        plot_count += 1
                except Exception as exc:
                    errors.append(
                        {
                            "scan_id": scan_id,
                            "stage": "fit_or_evaluate",
                            "pattern": pattern,
                            "line_count": line_count,
                            "error": repr(exc),
                        }
                    )
                    print(
                        f"Warning: {scan_id} {pattern}/{line_count}: {exc}",
                        file=sys.stderr,
                    )

        if scan_index % progress_every == 0 or scan_index == len(scans):
            write_csv(table_dir / "gp_reconstruction_per_scan.csv", all_rows)
            print(
                f"[{scan_index}/{len(scans)}] rows={len(all_rows)}, "
                f"errors={len(errors)}"
            )

    summary = aggregate_rows(all_rows)
    write_csv(table_dir / "gp_reconstruction_per_scan.csv", all_rows)
    write_csv(table_dir / "gp_reconstruction_summary.csv", summary)
    write_csv(
        table_dir / "gp_pipeline_errors.csv",
        errors,
        fieldnames=["scan_id", "stage", "pattern", "line_count", "error"],
    )
    write_run_report(
        output_dir / "GP_RECONSTRUCTION_RESULTS.md",
        summary,
        len({row["scan_id"] for row in all_rows}),
        config,
        target,
        errors,
    )
    run_metadata = {
        "config": str(Path(args.config).resolve()),
        "scans_requested": len(scans),
        "scans_evaluated": len({row["scan_id"] for row in all_rows}),
        "patterns": patterns,
        "line_counts": line_counts,
        "points_per_line": points_per_line,
        "target": target,
        "allowed_region_types": allowed_region_types,
        "per_configuration_rows": len(all_rows),
        "errors_or_skips": len(errors),
    }
    (output_dir / "run_metadata.json").write_text(
        json.dumps(run_metadata, indent=2) + "\n"
    )
    print(f"Saved results under: {output_dir}")
    print(json.dumps(run_metadata, indent=2))


if __name__ == "__main__":
    main()
