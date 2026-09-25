#!/usr/bin/env python3
"""Replay or export the saved Air Gap GP monitoring animation."""

import argparse
import json
from pathlib import Path

import numpy as np


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("input", help="airgap_detection.npz")
    parser.add_argument(
        "--output",
        help="Optional .gif or .mp4 output; omit for an interactive replay",
    )
    parser.add_argument("--fps", type=float, default=4.0)
    parser.add_argument("--frame-step", type=int, default=1)
    args = parser.parse_args()

    import matplotlib.pyplot as plt
    from matplotlib.animation import FuncAnimation
    from matplotlib.colors import ListedColormap

    source = Path(args.input).expanduser()
    with np.load(str(source), allow_pickle=False) as saved:
        coordinates = np.asarray(saved["coords"], dtype=float)
        vertices = np.asarray(saved["route_vertices"], dtype=float)
        query = np.asarray(saved["query_coords"], dtype=float)
        decisions = np.asarray(saved["monitor_decision_state"], dtype=np.uint8)
        gap_probability = np.asarray(
            saved["monitor_gap_probability"], dtype=float
        )
        amplitude_width = np.asarray(
            saved["monitor_amplitude_width"], dtype=float
        )
        phase_width = np.asarray(saved["monitor_phase_width"], dtype=float)
        centroids = np.asarray(saved["monitor_centroid"], dtype=float)
        history = json.loads(str(saved["monitor_predictions"].item()))
        early_stop_executed = bool(int(saved["early_stop_executed"]))
        client_config = json.loads(str(saved["client_config"].item()))
        early_stop_enabled = bool(client_config.get("early_stop_enabled", False))

    frame_count = min(
        len(history), len(decisions), len(gap_probability),
        len(amplitude_width), len(phase_width), len(centroids),
    )
    if frame_count == 0:
        raise RuntimeError("This NPZ has no saved monitoring frames")
    frame_indices = list(range(0, frame_count, max(1, args.frame_step)))
    if frame_indices[-1] != frame_count - 1:
        frame_indices.append(frame_count - 1)

    x_values = np.unique(query[:, 0])
    y_values = np.unique(query[:, 1])
    shape = (len(y_values), len(x_values))
    if shape[0] * shape[1] != len(query):
        raise RuntimeError("Saved query coordinates are not a regular grid")
    extent = [x_values.min(), x_values.max(), y_values.min(), y_values.max()]

    figure, axes = plt.subplots(2, 2, figsize=(12, 10), constrained_layout=True)
    route_axis, decision_axis, amplitude_axis, phase_axis = axes.ravel()
    for axis in axes.ravel():
        axis.set_xlim(extent[0], extent[1])
        axis.set_ylim(extent[2], extent[3])
        axis.set_aspect("equal", adjustable="box")
        axis.set_xlabel("THz X (mm)")
        axis.set_ylabel("THz Y (mm)")

    route_axis.plot(vertices[:, 0], vertices[:, 1], color="0.75", linewidth=1)
    actual_line, = route_axis.plot([], [], color="tab:blue", linewidth=1.5)
    current_point = route_axis.scatter([], [], c="red", s=35)
    route_axis.set_title("Acquired route")

    decision_image = decision_axis.imshow(
        decisions[0].reshape(shape),
        origin="lower",
        extent=extent,
        cmap=ListedColormap(["#2166ac", "#000000", "#fdae61"]),
        vmin=0,
        vmax=2,
        interpolation="nearest",
    )
    decision_centroid = decision_axis.scatter(
        [], [], c="white", marker="x", s=100, linewidths=2,
        label="legacy centroid",
    )
    shadow_centroid = decision_axis.scatter(
        [], [], facecolors="none", edgecolors="cyan", marker="o", s=90,
        linewidths=2, label="confidence centroid",
    )
    shadow_direction, = decision_axis.plot(
        [], [], color="cyan", linewidth=2, label="shadow direction"
    )
    decision_axis.legend(loc="lower left", fontsize=8)
    figure.colorbar(decision_image, ax=decision_axis, ticks=[0, 1, 2])

    amp_max = max(1e-12, float(np.nanmax(amplitude_width)))
    phase_max = max(1e-12, float(np.nanmax(phase_width)))
    amplitude_image = amplitude_axis.imshow(
        amplitude_width[0].reshape(shape), origin="lower", extent=extent,
        cmap="viridis", vmin=0, vmax=amp_max, interpolation="nearest",
    )
    phase_image = phase_axis.imshow(
        phase_width[0].reshape(shape), origin="lower", extent=extent,
        cmap="viridis", vmin=0, vmax=phase_max, interpolation="nearest",
    )
    figure.colorbar(amplitude_image, ax=amplitude_axis, label="amplitude beta*std")
    figure.colorbar(phase_image, ax=phase_axis, label="phase beta*std")
    amplitude_axis.set_title("Amplitude uncertainty")
    phase_axis.set_title("Phase uncertainty")

    def update(frame_number):
        index = frame_indices[frame_number]
        summary = history[index]
        observation_count = min(
            len(coordinates), int(summary.get("observation_count", 0))
        )
        path = coordinates[:observation_count]
        actual_line.set_data(path[:, 0], path[:, 1])
        current_point.set_offsets(
            path[-1:].reshape(-1, 2) if len(path) else np.empty((0, 2))
        )
        decision_image.set_data(decisions[index].reshape(shape))
        amplitude_image.set_data(amplitude_width[index].reshape(shape))
        phase_image.set_data(phase_width[index].reshape(shape))
        centroid = centroids[index]
        decision_centroid.set_offsets(
            centroid.reshape(1, 2)
            if np.all(np.isfinite(centroid))
            else np.empty((0, 2))
        )
        shadow = summary.get("shadow_correction") or {}
        soft_centroid = shadow.get("soft_centroid_thz_mm")
        shadow_centroid.set_offsets(
            np.asarray(soft_centroid, dtype=float).reshape(1, 2)
            if soft_centroid is not None
            else np.empty((0, 2))
        )
        direction = shadow.get("direction_thz_xy")
        if direction is None:
            shadow_direction.set_data([], [])
        else:
            direction = np.asarray(direction, dtype=float)
            shadow_direction.set_data(
                [0.0, 6.0 * direction[0]],
                [0.0, 6.0 * direction[1]],
            )
        candidate = bool(summary.get("candidate_stop", False))
        decision_axis.set_title(
            "{} | centroid=({}, {})\nair={:.3f}, U={:.3f}, {} | shadow={}".format(
                summary.get("direction", "unknown"),
                summary.get("centroid_x_mm"),
                summary.get("centroid_y_mm"),
                float(summary.get("gap_area_fraction", float("nan"))),
                float(summary.get("uncertainty_fraction", float("nan"))),
                "STOP READY" if candidate and early_stop_enabled
                else "WOULD STOP" if candidate
                else "continue",
                shadow.get("strategy", "unavailable"),
            )
        )
        figure.suptitle(
            "Air Gap replay | frame {}/{} | distance {:.1f} mm | samples {} | "
            "early stop {}".format(
                index + 1,
                frame_count,
                float(summary.get("distance_mm", float("nan"))),
                observation_count,
                "executed" if early_stop_executed
                else "enabled" if early_stop_enabled
                else "disabled",
            )
        )
        return (
            actual_line, current_point, decision_image, decision_centroid,
            shadow_centroid, shadow_direction, amplitude_image, phase_image,
        )

    animation = FuncAnimation(
        figure,
        update,
        frames=len(frame_indices),
        interval=1000.0 / max(0.1, args.fps),
        repeat=False,
        blit=False,
    )
    if args.output:
        destination = Path(args.output).expanduser()
        destination.parent.mkdir(parents=True, exist_ok=True)
        suffix = destination.suffix.lower()
        writer = "pillow" if suffix == ".gif" else "ffmpeg"
        animation.save(str(destination), writer=writer, fps=args.fps)
        print(str(destination.resolve()))
    else:
        plt.show()


if __name__ == "__main__":
    main()
