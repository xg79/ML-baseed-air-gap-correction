import argparse
from pathlib import Path

import numpy as np

from hospital_airgap_utils import (
    BASE_THRESHOLD,
    classify_scan,
    compute_waveform_features,
    discover_npz_files,
    labelability_reason,
    load_scan_arrays,
    parse_scan_metadata,
    segment_zigzag_lines,
    write_csv,
)


FIELDNAMES = [
    "scan_id",
    "date_folder",
    "patient_id",
    "region_type",
    "relative_path",
    "raw_file_path",
    "label_status",
    "pseudo_label",
    "air_gap_ratio",
    "centroid_x",
    "centroid_y",
    "air_gap_cluster_size",
    "num_air_points",
    "total_samples",
    "num_lines",
    "rule_confidence",
    "needs_manual_review",
    "review_reason",
    "training_candidate",
    "training_exclude_reason",
    "manual_review_priority",
    "manual_label",
    "manual_notes",
]


def training_status(region_type, label_status):
    if label_status != "pseudo_labeled":
        return "false", "not_pseudo_labeled", "not_labelable"
    if region_type == "excised_ROI":
        return "false", "excised_tissue_not_training", "skip_excised"
    if region_type not in {"ROI", "control"}:
        return "false", f"region_not_used_for_training:{region_type}", "low_priority"
    return "true", "", ""


def process_file(path, root, label_dir):
    meta = parse_scan_metadata(path, root)
    arrays = load_scan_arrays(path)
    reason = labelability_reason(arrays)
    row = {
        **meta,
        "label_status": "not_labelable" if reason else "pseudo_labeled",
        "pseudo_label": "not_labelable" if reason else "",
        "air_gap_ratio": "",
        "centroid_x": "",
        "centroid_y": "",
        "air_gap_cluster_size": "",
        "num_air_points": "",
        "total_samples": "",
        "num_lines": "",
        "rule_confidence": "",
        "needs_manual_review": "true" if reason else "",
        "review_reason": reason,
        "training_candidate": "",
        "training_exclude_reason": "",
        "manual_review_priority": "",
        "manual_label": "",
        "manual_notes": "",
    }
    if reason:
        training_candidate, training_exclude_reason, review_priority = training_status(
            meta["region_type"], row["label_status"]
        )
        row["training_candidate"] = training_candidate
        row["training_exclude_reason"] = training_exclude_reason
        row["manual_review_priority"] = review_priority
        row["needs_manual_review"] = "false"
        if meta["region_type"] == "excised_ROI":
            row["review_reason"] = f"excluded_excised_tissue;{reason}"
        return row

    coords = arrays["coords"][:, :2]
    features = compute_waveform_features(arrays["wfs"], arrays["ref"], arrays["time"])
    line_id, starts, ends, line_summary = segment_zigzag_lines(coords)
    num_lines = int(line_id.max() + 1)
    scan_label = classify_scan(coords, features["air_flags"], num_lines)

    row.update(
        {
            "pseudo_label": scan_label["pseudo_label"],
            "air_gap_ratio": f"{scan_label['air_gap_ratio']:.6f}",
            "centroid_x": scan_label["centroid_x"],
            "centroid_y": scan_label["centroid_y"],
            "air_gap_cluster_size": scan_label["air_gap_cluster_size"],
            "num_air_points": scan_label["num_air_points"],
            "total_samples": len(coords),
            "num_lines": num_lines,
            "rule_confidence": f"{scan_label['rule_confidence']:.6f}",
            "needs_manual_review": str(bool(scan_label["needs_manual_review"])).lower(),
            "review_reason": scan_label["review_reason"],
        }
    )
    training_candidate, training_exclude_reason, review_priority = training_status(
        meta["region_type"], row["label_status"]
    )
    if review_priority == "skip_excised":
        row["needs_manual_review"] = "false"
        row["review_reason"] = "excluded_excised_tissue"
    elif not review_priority:
        review_priority = "review" if row["needs_manual_review"] == "true" else "spot_check"
    row["training_candidate"] = training_candidate
    row["training_exclude_reason"] = training_exclude_reason
    row["manual_review_priority"] = review_priority

    out_path = Path(label_dir) / f"{meta['scan_id']}_airgap.npz"
    out_path.parent.mkdir(parents=True, exist_ok=True)
    np.savez(
        out_path,
        scan_id=meta["scan_id"],
        source_file=str(Path(path).resolve()),
        coords=coords.astype(np.float32),
        line_id_per_sample=line_id,
        line_start_indices=starts,
        line_end_indices=ends,
        line_summary=line_summary,
        features=features["features"],
        feature_names=features["feature_names"],
        amp_rmse=features["amp_rmse"],
        phase_rmse=features["phase_rmse"],
        air_flags=features["air_flags"],
        air_score=features["air_score"],
        base_threshold=BASE_THRESHOLD,
        pseudo_label=scan_label["pseudo_label"],
        air_gap_ratio=scan_label["air_gap_ratio"],
        centroid_x=scan_label["centroid_x"] if scan_label["centroid_x"] != "" else np.nan,
        centroid_y=scan_label["centroid_y"] if scan_label["centroid_y"] != "" else np.nan,
        rule_confidence=scan_label["rule_confidence"],
    )
    return row


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("--root", default=".")
    parser.add_argument("--output", default="analysis/hospital_data/hospital_pseudolabels.csv")
    parser.add_argument("--label-dir", default="data/hospital_processed/airgap_labels")
    parser.add_argument("--max-files", type=int, default=None)
    args = parser.parse_args()

    root = Path(args.root).resolve()
    files = discover_npz_files(root)
    if args.max_files:
        files = files[: args.max_files]

    rows = []
    for i, path in enumerate(files, start=1):
        row = process_file(path, root, args.label_dir)
        rows.append(row)
        print(
            f"[{i}/{len(files)}] {row['relative_path']} -> "
            f"{row['pseudo_label']} ({row['review_reason']})"
        )

    write_csv(args.output, rows, FIELDNAMES)
    print(f"wrote {args.output}")


if __name__ == "__main__":
    main()
