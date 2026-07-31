#!/usr/bin/env python3
"""Estimate within-scan spatial autocorrelation of THz severity."""

import argparse
import json
import math
from datetime import datetime, timezone
from pathlib import Path

import matplotlib

matplotlib.use("Agg")
import matplotlib.pyplot as plt
import numpy as np

from gp_common import load_config, load_severity_dataset, write_csv


PROJECT_ROOT = Path(__file__).resolve().parents[2]
DEFAULT_CONFIG = Path(__file__).resolve().parents[1] / "configs" / "route_experiment.yaml"
DEFAULT_OUTPUT = Path(__file__).resolve().parents[1] / "results" / "spatial_correlation"
BIN_EDGES_MM = np.asarray(
    [0.0, 0.75, 1.5, 2.5, 3.5, 5.0, 7.0, 10.0, 15.0, np.inf],
    dtype=np.float64,
)


def resolve_project_path(path):
    path = Path(path)
    return path if path.is_absolute() else PROJECT_ROOT / path


def eligible_files(config, severity_dir):
    allowed = {
        str(region).strip().lower()
        for region in config["data"]["allowed_region_types"]
    }
    selected = []
    for path in sorted(Path(severity_dir).glob("*_severity.npz")):
        dataset = load_severity_dataset(path)
        region = str(dataset.get("metadata", {}).get("region_type", "")).lower()
        if region not in allowed:
            continue
        if "excised" in dataset["source_file"].lower():
            continue
        selected.append(path)
    return selected


def empty_stats():
    # count, sum_x, sum_y, sum_x2, sum_y2, sum_xy, sum_abs_difference
    return np.zeros((len(BIN_EDGES_MM) - 1, 7), dtype=np.float64)


def scan_pair_stats(coords, severity, pair_count, rng):
    coords = np.asarray(coords, dtype=np.float64)
    severity = np.asarray(severity, dtype=np.float64)
    standard_deviation = float(np.std(severity))
    if len(coords) < 2 or standard_deviation < 1e-12:
        return empty_stats()
    standardized = (severity - np.mean(severity)) / standard_deviation
    first = rng.integers(0, len(coords), size=pair_count)
    second = rng.integers(0, len(coords) - 1, size=pair_count)
    second += second >= first
    distances = np.linalg.norm(coords[first] - coords[second], axis=1)
    bins = np.digitize(distances, BIN_EDGES_MM[1:-1], right=False)
    x = standardized[first]
    y = standardized[second]
    stats = empty_stats()
    for bin_index in range(len(stats)):
        mask = bins == bin_index
        if not np.any(mask):
            continue
        xb = x[mask]
        yb = y[mask]
        stats[bin_index] = (
            len(xb),
            np.sum(xb),
            np.sum(yb),
            np.sum(xb * xb),
            np.sum(yb * yb),
            np.sum(xb * yb),
            np.sum(np.abs(xb - yb)),
        )
    return stats


def correlation_from_stats(stats):
    count, sx, sy, sx2, sy2, sxy, sad = stats
    if count < 3:
        return float("nan"), float("nan")
    covariance = sxy - sx * sy / count
    variance_x = sx2 - sx * sx / count
    variance_y = sy2 - sy * sy / count
    denominator = math.sqrt(max(variance_x * variance_y, 0.0))
    correlation = covariance / denominator if denominator > 1e-12 else float("nan")
    return float(correlation), float(sad / count)


def aggregate_patient_stats(records, region):
    patients = {}
    scan_count = 0
    for record in records:
        if region != "all" and record["region_type"] != region:
            continue
        key = record["patient_id"] or record["scan_id"]
        patients.setdefault(key, empty_stats())
        patients[key] += record["stats"]
        scan_count += 1
    return patients, scan_count


def bootstrap_intervals(patient_stats, replicates, rng):
    arrays = list(patient_stats.values())
    correlations = [[] for _ in range(len(BIN_EDGES_MM) - 1)]
    absolute_differences = [[] for _ in range(len(BIN_EDGES_MM) - 1)]
    if not arrays:
        return correlations, absolute_differences
    stacked = np.stack(arrays)
    for _ in range(replicates):
        indices = rng.integers(0, len(stacked), size=len(stacked))
        aggregate = np.sum(stacked[indices], axis=0)
        for bin_index, stats in enumerate(aggregate):
            correlation, difference = correlation_from_stats(stats)
            if math.isfinite(correlation):
                correlations[bin_index].append(correlation)
            if math.isfinite(difference):
                absolute_differences[bin_index].append(difference)
    return correlations, absolute_differences


def quantile_interval(values):
    if not values:
        return "", ""
    low, high = np.quantile(values, [0.025, 0.975])
    return float(low), float(high)


def summarize(records, replicates, rng):
    rows = []
    for region in ("all", "control", "roi"):
        patient_stats, scan_count = aggregate_patient_stats(records, region)
        if not patient_stats:
            continue
        aggregate = np.sum(np.stack(list(patient_stats.values())), axis=0)
        boot_corr, boot_difference = bootstrap_intervals(
            patient_stats, replicates, rng
        )
        for index, stats in enumerate(aggregate):
            correlation, difference = correlation_from_stats(stats)
            corr_low, corr_high = quantile_interval(boot_corr[index])
            diff_low, diff_high = quantile_interval(boot_difference[index])
            lower = BIN_EDGES_MM[index]
            upper = BIN_EDGES_MM[index + 1]
            rows.append(
                {
                    "region": region,
                    "distance_bin_lower_mm": float(lower),
                    "distance_bin_upper_mm": "" if np.isinf(upper) else float(upper),
                    "distance_bin_label": (
                        f"{lower:g}+" if np.isinf(upper) else f"{lower:g}-{upper:g}"
                    ),
                    "pair_count": int(stats[0]),
                    "n_patients": len(patient_stats),
                    "n_scans": scan_count,
                    "severity_correlation": correlation,
                    "severity_correlation_ci_low": corr_low,
                    "severity_correlation_ci_high": corr_high,
                    "mean_absolute_standardized_difference": difference,
                    "mean_absolute_difference_ci_low": diff_low,
                    "mean_absolute_difference_ci_high": diff_high,
                }
            )
    return rows


def plot_results(rows, path):
    fig, ax = plt.subplots(figsize=(9, 5.5))
    styles = {
        "all": ("#222222", "o"),
        "control": ("#1f77b4", "s"),
        "roi": ("#d62728", "^"),
    }
    for region, (color, marker) in styles.items():
        group = [row for row in rows if row["region"] == region]
        if not group:
            continue
        x = []
        for row in group:
            lower = float(row["distance_bin_lower_mm"])
            upper = row["distance_bin_upper_mm"]
            x.append(lower + 2.5 if upper == "" else (lower + float(upper)) / 2.0)
        y = np.asarray([float(row["severity_correlation"]) for row in group])
        low = np.asarray([float(row["severity_correlation_ci_low"]) for row in group])
        high = np.asarray([float(row["severity_correlation_ci_high"]) for row in group])
        ax.plot(x, y, color=color, marker=marker, linewidth=1.8, label=region)
        ax.fill_between(x, low, high, color=color, alpha=0.10)
    ax.axhline(0.0, color="#777777", linewidth=1.0)
    ax.axhline(math.exp(-1.0), color="#999999", linewidth=1.0, linestyle="--")
    ax.set_xlabel("Point separation (mm; final bin shown at 17.5 mm)")
    ax.set_ylabel("Within-scan standardized severity correlation")
    ax.set_title("Hospital THz severity spatial autocorrelation")
    ax.grid(alpha=0.25)
    ax.legend()
    fig.tight_layout()
    path.parent.mkdir(parents=True, exist_ok=True)
    fig.savefig(path, dpi=180)
    plt.close(fig)


def main():
    parser = argparse.ArgumentParser(
        description="Estimate patient-bootstrap THz severity spatial correlation."
    )
    parser.add_argument("--config", default=str(DEFAULT_CONFIG))
    parser.add_argument("--severity-dir")
    parser.add_argument("--output-dir", default=str(DEFAULT_OUTPUT))
    parser.add_argument("--pairs-per-scan", type=int, default=100000)
    parser.add_argument("--bootstrap-replicates", type=int, default=2000)
    parser.add_argument("--seed", type=int, default=20260731)
    parser.add_argument("--max-scans", type=int)
    args = parser.parse_args()

    config = load_config(args.config)
    severity_dir = resolve_project_path(
        args.severity_dir or config["data"]["severity_dir"]
    )
    files = eligible_files(config, severity_dir)
    if args.max_scans is not None:
        files = files[: args.max_scans]
    if not files:
        raise SystemExit("No eligible control/ROI severity datasets found.")

    rng = np.random.default_rng(args.seed)
    records = []
    for index, path in enumerate(files, start=1):
        dataset = load_severity_dataset(path)
        metadata = dataset.get("metadata", {})
        records.append(
            {
                "scan_id": dataset["scan_id"],
                "patient_id": metadata.get("patient_id", ""),
                "region_type": str(metadata.get("region_type", "")).lower(),
                "stats": scan_pair_stats(
                    dataset["coords"],
                    dataset["severity"],
                    args.pairs_per_scan,
                    rng,
                ),
            }
        )
        if index % 20 == 0 or index == len(files):
            print(f"Spatial pairs: {index}/{len(files)} scans")

    rows = summarize(records, args.bootstrap_replicates, rng)
    output_dir = Path(args.output_dir).resolve()
    output_dir.mkdir(parents=True, exist_ok=True)
    write_csv(output_dir / "spatial_correlation_bootstrap.csv", rows)
    plot_results(rows, output_dir / "spatial_correlation.png")
    metadata = {
        "generated_utc": datetime.now(timezone.utc).isoformat(),
        "scans": len(records),
        "patients": len(
            {record["patient_id"] or record["scan_id"] for record in records}
        ),
        "regions": sorted({record["region_type"] for record in records}),
        "excised_scan_count": 0,
        "pairs_per_scan": args.pairs_per_scan,
        "bootstrap_replicates": args.bootstrap_replicates,
        "bootstrap_unit": "patient_id_with_scan_id_fallback",
        "seed": args.seed,
        "target": "within-scan standardized combined_severity",
        "interpretation": (
            "empirical spatial association of rule-derived severity; not clinical "
            "air-gap truth and not evidence that gap locations transfer between scans"
        ),
        "contains_per_scan_or_patient_identifiers": False,
    }
    (output_dir / "analysis_metadata.json").write_text(
        json.dumps(metadata, indent=2) + "\n"
    )
    print(json.dumps(metadata, indent=2))


if __name__ == "__main__":
    main()
