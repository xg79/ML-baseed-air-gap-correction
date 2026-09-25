import argparse
import os
from pathlib import Path

os.environ.setdefault("MPLCONFIGDIR", "/tmp/matplotlib")
import matplotlib

matplotlib.use("Agg")
import matplotlib.pyplot as plt
import numpy as np

from hospital_airgap_utils import discover_npz_files, ensure_parent, load_scan_arrays


def describe_file(path):
    arrays = load_scan_arrays(path)
    lines = [f"### `{path}`", ""]
    lines.append(f"- keys: `{', '.join(arrays['keys'])}`")
    for key in ["time", "coords", "wfs", "ref"]:
        value = arrays[key]
        if value is None:
            lines.append(f"- {key}: missing")
        else:
            lines.append(f"- {key}: shape `{value.shape}`, dtype `{value.dtype}`")
    wfs = arrays["wfs"]
    ref = arrays["ref"]
    if wfs is not None and ref is not None and wfs.ndim == 2:
        orientation = "N x T" if wfs.shape[1] == len(ref) else "unknown"
        lines.append(f"- detected waveform orientation: `{orientation}`")
    lines.append("")
    return arrays, "\n".join(lines)


def save_trajectory_plot(path, arrays, out_dir):
    coords = arrays["coords"]
    if coords is None or coords.ndim != 2 or coords.shape[1] < 2:
        return None
    out_path = Path(out_dir) / (Path(path).stem + "_trajectory.png")
    ensure_parent(out_path)
    plt.figure(figsize=(6, 5))
    plt.scatter(coords[:, 0], coords[:, 1], c=np.arange(len(coords)), s=4, cmap="viridis")
    plt.xlabel("x")
    plt.ylabel("y")
    plt.title(Path(path).name)
    plt.axis("equal")
    plt.colorbar(label="sample index")
    plt.tight_layout()
    plt.savefig(out_path, dpi=180)
    plt.close()
    return out_path


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("--root", default=".")
    parser.add_argument("--input", nargs="*", default=[])
    parser.add_argument("--max-files", type=int, default=12)
    parser.add_argument("--out", default="analysis/hospital_data/inspection_summary.md")
    args = parser.parse_args()

    root = Path(args.root).resolve()
    if args.input:
        files = [Path(p).resolve() for p in args.input]
    else:
        files = discover_npz_files(root)[: args.max_files]

    report = ["# Hospital THz Data Inspection", ""]
    plot_dir = Path(args.out).parent / "inspection_plots"
    for path in files:
        arrays, text = describe_file(path)
        report.append(text)
        plot = save_trajectory_plot(path, arrays, plot_dir)
        if plot:
            report.append(f"- trajectory plot: `{plot}`\n")

    ensure_parent(args.out)
    Path(args.out).write_text("\n".join(report), encoding="utf-8")
    print(f"wrote {args.out}")


if __name__ == "__main__":
    main()

