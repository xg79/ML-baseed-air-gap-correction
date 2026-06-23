#!/usr/bin/env python3
"""Plot trajectory and one selected feature from a processed THz scan."""

import argparse
from pathlib import Path

import matplotlib.pyplot as plt
import numpy as np


def load_processed_scan(path, feature_name):
    with np.load(str(path), allow_pickle=False) as data:
        missing = [
            key
            for key in ("coords", "features", "feature_names")
            if key not in data.files
        ]
        if missing:
            raise ValueError("Input is missing required arrays: {}".format(missing))

        coords = np.asarray(data["coords"], dtype=float)
        features = np.asarray(data["features"], dtype=float)
        feature_names = np.asarray(data["feature_names"]).astype(str)

    matches = np.flatnonzero(feature_names == feature_name)
    if matches.size == 0:
        raise ValueError(
            "Unknown feature '{}'. Available features: {}".format(
                feature_name, ", ".join(feature_names)
            )
        )
    if coords.shape != (features.shape[0], 2):
        raise ValueError("coords and features contain different sample counts")
    return coords, features[:, matches[0]], feature_names


def create_figure(coords, values, feature_name):
    sample_index = np.arange(coords.shape[0])
    figure, axes = plt.subplots(1, 3, figsize=(15, 4.5))

    axes[0].plot(coords[:, 0], coords[:, 1], "-o", markersize=2, linewidth=1)
    axes[0].scatter(coords[0, 0], coords[0, 1], color="green", label="start")
    axes[0].scatter(coords[-1, 0], coords[-1, 1], color="red", label="end")
    axes[0].set_title("Scan trajectory")
    axes[0].set_xlabel("X coordinate")
    axes[0].set_ylabel("Y coordinate")
    axes[0].axis("equal")
    axes[0].legend()

    axes[1].plot(sample_index, values, linewidth=1)
    axes[1].set_title("{} along trajectory".format(feature_name))
    axes[1].set_xlabel("Sample index")
    axes[1].set_ylabel(feature_name)
    axes[1].grid(alpha=0.3)

    scatter = axes[2].scatter(
        coords[:, 0], coords[:, 1], c=values, cmap="viridis", s=18
    )
    axes[2].set_title("Spatial feature map")
    axes[2].set_xlabel("X coordinate")
    axes[2].set_ylabel("Y coordinate")
    axes[2].axis("equal")
    figure.colorbar(scatter, ax=axes[2], label=feature_name)

    figure.tight_layout()
    return figure


def _build_parser():
    parser = argparse.ArgumentParser(
        description="Plot a selected feature from a processed THz scan."
    )
    parser.add_argument("--input", required=True, type=Path)
    parser.add_argument("--feature", default="peak_to_peak")
    parser.add_argument("--output", type=Path, help="Optional PNG/PDF output path.")
    parser.add_argument(
        "--no-show",
        action="store_true",
        help="Do not open an interactive plot window.",
    )
    return parser


def main(argv=None):
    args = _build_parser().parse_args(argv)
    try:
        coords, values, _ = load_processed_scan(args.input, args.feature)
        figure = create_figure(coords, values, args.feature)
    except (OSError, ValueError, KeyError) as exc:
        print("Plotting failed: {}".format(exc))
        return 1

    if args.output:
        args.output.parent.mkdir(parents=True, exist_ok=True)
        figure.savefig(str(args.output), dpi=160)
        print("Saved plot: {}".format(args.output))
    if not args.no_show:
        plt.show()
    else:
        plt.close(figure)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
