#!/usr/bin/env python3
"""Render uncertainty-only videos from saved replay traces."""

import argparse
from pathlib import Path

import numpy as np

from run_force_prior_replay import create_uncertainty_video


HERE = Path(__file__).resolve().parent


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("--replay-dir", type=Path, default=HERE / "results/replay")
    parser.add_argument("--fps", type=int, default=15)
    args = parser.parse_args()
    output_dir = args.replay_dir / "videos"
    output_dir.mkdir(parents=True, exist_ok=True)
    traces = sorted((args.replay_dir / "traces").glob("*.npz"))
    if not traces:
        raise RuntimeError(f"no traces found under {args.replay_dir}")
    for index, path in enumerate(traces, start=1):
        with np.load(path, allow_pickle=False) as data:
            angle = float(data["angle_deg"])
            create_uncertainty_video(
                output_dir / f"uncertainty_{int(round(angle)):03d}deg.mp4",
                np.asarray(data["baseline_decision_state"] == 1),
                np.asarray(data["force_decision_state"] == 1),
                np.asarray(data["cumulative_distance_mm"], dtype=np.float64),
                np.asarray(data["x_axis"], dtype=np.float64),
                np.asarray(data["y_axis"], dtype=np.float64),
                angle,
                args.fps,
            )
        print(f"[{index}/{len(traces)}] rendered {path.stem}")


if __name__ == "__main__":
    main()

