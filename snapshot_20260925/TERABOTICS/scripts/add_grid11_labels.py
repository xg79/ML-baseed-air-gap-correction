import argparse
import csv
import math
from pathlib import Path

import numpy as np


GRID_LABELS = [
    "bottom_left_gap",
    "bottom_center_gap",
    "bottom_right_gap",
    "middle_left_gap",
    "middle_center_gap",
    "middle_right_gap",
    "top_left_gap",
    "top_center_gap",
    "top_right_gap",
]


def read_csv(path):
    with open(path, newline="") as f:
        return list(csv.DictReader(f))


def write_csv(path, rows, fieldnames):
    Path(path).parent.mkdir(parents=True, exist_ok=True)
    with open(path, "w", newline="") as f:
        writer = csv.DictWriter(f, fieldnames=fieldnames)
        writer.writeheader()
        writer.writerows(rows)


def parse_float(value):
    try:
        out = float(value)
    except (TypeError, ValueError):
        return None
    return out if math.isfinite(out) else None


def load_scan_bounds(row, label_dir):
    label_path = Path(label_dir) / f"{row['scan_id']}_airgap.npz"
    if not label_path.exists():
        return None
    data = np.load(label_path, allow_pickle=True)
    coords = np.asarray(data["coords"], dtype=np.float64)
    return (
        float(np.nanmin(coords[:, 0])),
        float(np.nanmax(coords[:, 0])),
        float(np.nanmin(coords[:, 1])),
        float(np.nanmax(coords[:, 1])),
    )


def bin_value(value, low, high, names):
    span = high - low
    if span <= 0:
        return "center"
    first_cut = low + span / 3.0
    second_cut = low + 2.0 * span / 3.0
    if value < first_cut:
        return names[0]
    if value > second_cut:
        return names[2]
    return names[1]


def grid_label_for_row(row, label_dir):
    pseudo_label = row.get("pseudo_label", "")
    if pseudo_label == "not_labelable":
        return "not_labelable", "", "", "", ""
    if pseudo_label == "good_contact":
        return "good_contact", "", "", "", ""
    if pseudo_label == "global_gap":
        return "global_gap", "", "", "", ""

    centroid_x = parse_float(row.get("centroid_x"))
    centroid_y = parse_float(row.get("centroid_y"))
    if centroid_x is None or centroid_y is None:
        return "unresolved", "", "", "", "missing_centroid"

    bounds = load_scan_bounds(row, label_dir)
    if bounds is None:
        # Most scans are approximately [-11, 11] in both axes; use this only as fallback.
        bounds = (-11.0, 11.0, -11.0, 11.0)
        note = "fallback_bounds"
    else:
        note = ""

    x_min, x_max, y_min, y_max = bounds
    x_bin = bin_value(centroid_x, x_min, x_max, ["left", "center", "right"])
    y_bin = bin_value(centroid_y, y_min, y_max, ["bottom", "middle", "top"])
    grid_label = f"{y_bin}_{x_bin}_gap"
    return grid_label, x_bin, y_bin, f"{x_min:.6g},{x_max:.6g},{y_min:.6g},{y_max:.6g}", note


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("--input", default="analysis/hospital_data/hospital_pseudolabels.csv")
    parser.add_argument("--label-dir", default="data/hospital_processed/airgap_labels")
    parser.add_argument("--output", default="analysis/hospital_data/hospital_pseudolabels_grid11.csv")
    args = parser.parse_args()

    rows = read_csv(args.input)
    output_rows = []
    for row in rows:
        label_11class, x_bin, y_bin, bounds, note = grid_label_for_row(row, args.label_dir)
        row = dict(row)
        row["label_11class"] = label_11class
        row["grid3x3_x_bin"] = x_bin
        row["grid3x3_y_bin"] = y_bin
        row["grid3x3_bounds_xy"] = bounds
        row["grid3x3_note"] = note
        row["manual_label_11class"] = ""
        row["manual_notes_11class"] = ""
        output_rows.append(row)

    fieldnames = list(output_rows[0].keys()) if output_rows else []
    write_csv(args.output, output_rows, fieldnames)
    print(f"wrote {args.output}")
    print("11-class labels:")
    counts = {}
    for row in output_rows:
        label = row["label_11class"]
        counts[label] = counts.get(label, 0) + 1
    for label, count in sorted(counts.items(), key=lambda item: (-item[1], item[0])):
        print(f"  {label}: {count}")


if __name__ == "__main__":
    main()

