import argparse
import os
from pathlib import Path

os.environ.setdefault("MPLCONFIGDIR", "/tmp/matplotlib")
import matplotlib

matplotlib.use("Agg")
import matplotlib.pyplot as plt
import numpy as np

from hospital_airgap_utils import ensure_parent, read_csv, truthy


def plot_one(row, label_dir, out_dir, first_n_lines):
    label_path = Path(label_dir) / f"{row['scan_id']}_airgap.npz"
    if not label_path.exists():
        return False, "missing_label_npz"

    data = np.load(label_path, allow_pickle=True)
    coords = data["coords"]
    line_id = data["line_id_per_sample"]
    air_flags = data["air_flags"].astype(bool)
    air_score = data["air_score"]
    centroid_x = float(data["centroid_x"])
    centroid_y = float(data["centroid_y"])
    early_mask = line_id < first_n_lines

    out_path = Path(out_dir) / f"{row['scan_id']}.png"
    ensure_parent(out_path)

    plt.figure(figsize=(7, 6))
    scores = np.clip(air_score, -2.0, 2.0)
    scatter = plt.scatter(coords[:, 0], coords[:, 1], c=scores, s=5, cmap="coolwarm", alpha=0.75)
    if np.any(early_mask):
        plt.scatter(
            coords[early_mask, 0],
            coords[early_mask, 1],
            facecolors="none",
            edgecolors="black",
            s=14,
            linewidths=0.35,
            label=f"first {first_n_lines} lines",
        )
    if np.any(air_flags):
        plt.scatter(
            coords[air_flags, 0],
            coords[air_flags, 1],
            facecolors="none",
            edgecolors="yellow",
            s=18,
            linewidths=0.35,
            label="rule air",
        )
    if np.isfinite(centroid_x) and np.isfinite(centroid_y):
        plt.scatter([centroid_x], [centroid_y], c="black", marker="*", s=140, label="centroid")

    display_label = row.get("label_11class") or row["pseudo_label"]
    title_bits = [
        display_label,
        f"pseudo={row['pseudo_label']}",
        f"ratio={row['air_gap_ratio']}",
        f"conf={row['rule_confidence']}",
        f"review={row['needs_manual_review']}",
    ]
    if row.get("training_candidate"):
        title_bits.append(f"train={row['training_candidate']}")
    plt.title(f"{row['scan_id']}\n" + " | ".join(title_bits))
    plt.xlabel("x")
    plt.ylabel("y")
    plt.axis("equal")
    plt.colorbar(scatter, label="air score (positive = air-like)")
    plt.legend(loc="best", fontsize=8)
    plt.tight_layout()
    plt.savefig(out_path, dpi=180)
    plt.close()
    return True, str(out_path)


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("--csv", default="analysis/hospital_data/hospital_pseudolabels.csv")
    parser.add_argument("--label-dir", default="data/hospital_processed/airgap_labels")
    parser.add_argument("--out-dir", default="analysis/hospital_data/manual_review_plots")
    parser.add_argument("--first-n-lines", type=int, default=8)
    parser.add_argument("--only-review", action="store_true")
    parser.add_argument("--max-files", type=int, default=None)
    args = parser.parse_args()

    rows = [row for row in read_csv(args.csv) if row["label_status"] == "pseudo_labeled"]
    if args.only_review:
        rows = [row for row in rows if truthy(row["needs_manual_review"])]
    if args.max_files:
        rows = rows[: args.max_files]

    ok = 0
    for row in rows:
        success, message = plot_one(row, args.label_dir, args.out_dir, args.first_n_lines)
        ok += int(success)
        print(f"{row['scan_id']}: {message}")
    print(f"wrote {ok} plots to {args.out_dir}")


if __name__ == "__main__":
    main()
