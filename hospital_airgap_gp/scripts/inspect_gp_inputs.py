#!/usr/bin/env python3
import argparse
import json
from pathlib import Path

import matplotlib

matplotlib.use("Agg")
import matplotlib.pyplot as plt
import numpy as np

from gp_common import labelability_reason, load_scan_arrays, segment_zigzag_lines


def inspect_file(path, output_dir):
    path = Path(path).resolve()
    output_dir = Path(output_dir)
    output_dir.mkdir(parents=True, exist_ok=True)

    raw = np.load(path, allow_pickle=True)
    arrays = load_scan_arrays(path)
    original_shapes = {
        key: {
            "shape": list(np.asarray(raw[key]).shape),
            "dtype": str(np.asarray(raw[key]).dtype),
        }
        for key in raw.files
    }
    original_wfs = np.asarray(raw["wfs"]) if "wfs" in raw.files else None
    reference = arrays["ref"]
    if original_wfs is None:
        orientation = "missing"
    elif original_wfs.ndim == 1:
        orientation = "flattened"
    elif reference is not None and original_wfs.shape[1] == len(reference):
        orientation = "N_x_T"
    elif reference is not None and original_wfs.shape[0] == len(reference):
        orientation = "T_x_N"
    else:
        orientation = "undetermined"

    reason = labelability_reason(arrays)
    report = {
        "source_file": str(path),
        "keys": list(raw.files),
        "arrays": original_shapes,
        "original_wfs_orientation": orientation,
        "normalized_wfs_shape": None
        if arrays["wfs"] is None
        else list(arrays["wfs"].shape),
        "coords_valid_n_by_2": bool(
            arrays["coords"] is not None
            and arrays["coords"].ndim == 2
            and arrays["coords"].shape[1] >= 2
        ),
        "labelability_error": reason,
    }

    if reason:
        report["estimated_zigzag_lines"] = None
    else:
        coords = np.asarray(arrays["coords"][:, :2], dtype=np.float64)
        line_ids, _, _, summary = segment_zigzag_lines(coords)
        report["estimated_zigzag_lines"] = int(len(summary))
        report["line_sample_counts"] = summary[:, 4].astype(int).tolist()

        figure, axis = plt.subplots(figsize=(7, 6), constrained_layout=True)
        axis.plot(coords[:, 0], coords[:, 1], color="0.75", linewidth=0.7)
        points = axis.scatter(
            coords[:, 0],
            coords[:, 1],
            c=line_ids,
            cmap="turbo",
            s=5,
        )
        figure.colorbar(points, ax=axis, label="Detected line ID")
        axis.set(
            title=f"{path.stem}: measured zigzag trajectory",
            xlabel="x (mm)",
            ylabel="y (mm)",
            aspect="equal",
        )
        figure.savefig(output_dir / f"{path.stem}_trajectory.png", dpi=180)
        plt.close(figure)

    report_path = output_dir / f"{path.stem}_inspection.json"
    report_path.write_text(json.dumps(report, indent=2) + "\n")
    print(json.dumps(report, indent=2))
    print(f"Saved: {report_path}")
    return report


def main():
    parser = argparse.ArgumentParser(
        description="Inspect raw hospital THz scan geometry and array layout."
    )
    parser.add_argument("--input", nargs="+", required=True)
    parser.add_argument("--output-dir", "--output_dir", required=True)
    args = parser.parse_args()
    for path in args.input:
        inspect_file(path, args.output_dir)


if __name__ == "__main__":
    main()
