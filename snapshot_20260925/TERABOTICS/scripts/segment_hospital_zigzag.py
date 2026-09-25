import argparse
import os
from pathlib import Path

os.environ.setdefault("MPLCONFIGDIR", "/tmp/matplotlib")
import matplotlib

matplotlib.use("Agg")
import matplotlib.pyplot as plt
import numpy as np

from hospital_airgap_utils import (
    discover_npz_files,
    ensure_parent,
    labelability_reason,
    load_scan_arrays,
    parse_scan_metadata,
    segment_zigzag_lines,
)


def save_segment_plot(coords, line_id, starts, ends, out_path, title):
    ensure_parent(out_path)
    plt.figure(figsize=(6, 5))
    plt.scatter(coords[:, 0], coords[:, 1], c=line_id, s=4, cmap="tab20")
    plt.scatter(coords[starts, 0], coords[starts, 1], c="black", s=24, marker="o", label="line start")
    plt.scatter(coords[ends, 0], coords[ends, 1], c="red", s=24, marker="x", label="line end")
    plt.title(title)
    plt.xlabel("x")
    plt.ylabel("y")
    plt.axis("equal")
    plt.legend(loc="best", fontsize=8)
    plt.tight_layout()
    plt.savefig(out_path, dpi=180)
    plt.close()


def process_file(path, root, out_dir, plot_dir):
    arrays = load_scan_arrays(path)
    reason = labelability_reason(arrays)
    if reason:
        return False, reason

    meta = parse_scan_metadata(path, root)
    coords = arrays["coords"][:, :2]
    line_id, starts, ends, summary = segment_zigzag_lines(coords)
    out_path = Path(out_dir) / f"{meta['scan_id']}_segmented.npz"
    ensure_parent(out_path)
    np.savez(
        out_path,
        coords=coords.astype(np.float32),
        wfs=arrays["wfs"].astype(np.float32),
        time=arrays["time"].astype(np.float32),
        ref_start=arrays["ref"].astype(np.float32),
        line_id_per_sample=line_id,
        num_lines=int(line_id.max() + 1),
        line_start_indices=starts,
        line_end_indices=ends,
        line_summary=summary,
        line_summary_columns=np.asarray(["line_id", "y_level", "start", "end", "num_samples"]),
        source_file=str(Path(path).resolve()),
        scan_id=meta["scan_id"],
    )
    save_segment_plot(
        coords,
        line_id,
        starts,
        ends,
        Path(plot_dir) / f"{meta['scan_id']}_segmentation.png",
        f"{meta['scan_id']} ({int(line_id.max() + 1)} lines)",
    )
    return True, str(out_path)


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("--root", default=".")
    parser.add_argument("--input", nargs="*", default=[])
    parser.add_argument("--out-dir", default="data/hospital_processed/segmented")
    parser.add_argument("--plot-dir", default="analysis/hospital_data/segmentation_plots")
    parser.add_argument("--max-files", type=int, default=None)
    args = parser.parse_args()

    root = Path(args.root).resolve()
    files = [Path(p).resolve() for p in args.input] if args.input else discover_npz_files(root)
    if args.max_files:
        files = files[: args.max_files]

    ok = 0
    skipped = 0
    for path in files:
        success, message = process_file(path, root, args.out_dir, args.plot_dir)
        if success:
            ok += 1
            print(f"segmented {path}: {message}")
        else:
            skipped += 1
            print(f"skipped {path}: {message}")
    print(f"done: segmented={ok}, skipped={skipped}")


if __name__ == "__main__":
    main()

