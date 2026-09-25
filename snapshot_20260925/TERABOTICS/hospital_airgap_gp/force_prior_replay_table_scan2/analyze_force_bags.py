#!/usr/bin/env python3
"""Extract table_scan2 force transients into isolated diagnostics."""

from __future__ import annotations

import argparse
import csv
import json
import re
import sys
from pathlib import Path

import matplotlib

matplotlib.use("Agg")
import matplotlib.pyplot as plt
import numpy as np


HERE = Path(__file__).resolve().parent
PROJECT_ROOT = HERE.parents[1]
SCRIPTS = PROJECT_ROOT / "hospital_airgap_gp" / "scripts"
if str(SCRIPTS) not in sys.path:
    sys.path.insert(0, str(SCRIPTS))

from force_prior import detect_contact_transient, read_force_bag  # noqa: E402
from run_table_scan_gp_experiment import field_descriptor  # noqa: E402


ANGLE_PATTERN = re.compile(r"plane_x_(\d+)deg")


def angle_from_name(path: Path) -> int:
    match = ANGLE_PATTERN.search(path.name)
    if not match:
        raise ValueError(f"cannot parse angle from {path.name}")
    return int(match.group(1))


def matching_surface(surface_dir: Path, angle: int) -> Path:
    matches = sorted(surface_dir.glob(f"table_scan2__plane_x_{angle:03d}deg*surface.npz"))
    if len(matches) != 1:
        raise ValueError(f"expected one {angle}-degree surface, found {len(matches)}")
    return matches[0]


def thz_reference(surface_path: Path) -> dict:
    with np.load(surface_path, allow_pickle=False) as data:
        x_axis = np.asarray(data["x_axis"], dtype=np.float64)
        y_axis = np.asarray(data["y_axis"], dtype=np.float64)
        amplitude = np.asarray(data["amplitude_error_log"], dtype=np.float64)
        phase = np.asarray(data["phase_error_log"], dtype=np.float64)
    xx, yy = np.meshgrid(x_axis, y_axis)
    coordinates = np.column_stack([xx.ravel(), yy.ravel()])
    air_mask = (amplitude.ravel() <= -1.5) | (phase.ravel() <= -1.5)
    descriptor = field_descriptor(coordinates, air_mask)
    return {
        "x_axis": x_axis,
        "y_axis": y_axis,
        "air_mask": air_mask.reshape(amplitude.shape),
        "descriptor": descriptor,
    }


def force_windows(trace, estimate):
    time_s = trace.time_s
    return {
        "baseline": (
            (time_s >= estimate.contact_onset_time_s - 0.25)
            & (time_s < estimate.contact_onset_time_s - 0.05)
        ),
        "settled": (
            (time_s >= estimate.z_overshoot_time_s + 0.15)
            & (time_s <= estimate.z_overshoot_time_s + 0.35)
        ),
    }


def plot_diagnostic(trace, estimate, reference, output_path):
    time_s = trace.time_s
    force = trace.force_xyz
    windows = force_windows(trace, estimate)
    fig, axes = plt.subplots(1, 3, figsize=(16, 4.8))

    axes[0].plot(time_s, force[:, 0], label="Fx", linewidth=1.1)
    axes[0].plot(time_s, force[:, 1], label="Fy", linewidth=1.1)
    axes[0].plot(time_s, force[:, 2], label="Fz", linewidth=1.3)
    axes[0].axvspan(
        time_s[windows["baseline"]][0],
        time_s[windows["baseline"]][-1],
        color="tab:blue",
        alpha=0.12,
        label="baseline",
    )
    axes[0].axvspan(
        time_s[windows["settled"]][0],
        time_s[windows["settled"]][-1],
        color="tab:green",
        alpha=0.12,
        label="settled response",
    )
    axes[0].axvline(
        estimate.contact_onset_time_s,
        color="black",
        linestyle="--",
        linewidth=1.0,
        label="contact onset",
    )
    axes[0].axvline(
        estimate.z_overshoot_time_s,
        color="tab:red",
        linestyle=":",
        linewidth=1.2,
        label="Fz overshoot",
    )
    axes[0].set_xlabel("Time (s)")
    axes[0].set_ylabel("Recorded force units")
    axes[0].grid(alpha=0.25)
    axes[0].legend(fontsize=8, ncol=2)

    baseline = np.asarray(estimate.baseline_force_xyz)
    axes[1].plot(time_s, force[:, 0] - baseline[0], label="dFx sensor")
    axes[1].plot(time_s, -(force[:, 1] - baseline[1]), label="dFy image")
    axes[1].plot(time_s, force[:, 2] - baseline[2], label="dFz")
    axes[1].axvline(estimate.contact_onset_time_s, color="black", linestyle="--")
    axes[1].axvline(estimate.z_overshoot_time_s, color="tab:red", linestyle=":")
    axes[1].set_xlabel("Time (s)")
    axes[1].set_ylabel("Baseline-relative force")
    axes[1].grid(alpha=0.25)
    axes[1].legend(fontsize=8)

    extent = [
        reference["x_axis"][0],
        reference["x_axis"][-1],
        reference["y_axis"][0],
        reference["y_axis"][-1],
    ]
    axes[2].imshow(
        reference["air_mask"],
        origin="lower",
        extent=extent,
        cmap="Greys",
        vmin=0,
        vmax=1,
        interpolation="nearest",
    )
    direction = np.asarray(estimate.gap_direction_image_xy)
    axes[2].arrow(
        0.0,
        0.0,
        7.0 * direction[0],
        7.0 * direction[1],
        width=0.20,
        head_width=0.9,
        color="tab:red",
        length_includes_head=True,
        label="force gap direction",
    )
    centroid = reference["descriptor"]["centroid"]
    if centroid is not None:
        axes[2].scatter(
            [centroid[0]], [centroid[1]], marker="x", s=80, color="tab:cyan"
        )
    axes[2].set_xlabel("Image X (mm)")
    axes[2].set_ylabel("Image Y (mm)")
    axes[2].set_title("Full THz original-client mask")
    axes[2].set_aspect("equal")
    axes[2].grid(alpha=0.15)

    angle = angle_from_name(trace.bag_path)
    dx, dy, dz = estimate.delta_force_sensor_xyz
    gx, gy = estimate.gap_direction_image_xy
    fig.suptitle(
        f"{angle} deg: dF=({dx:.3f}, {dy:.3f}, {dz:.3f}), "
        f"force gap direction=({gx:.2f}, {gy:.2f})"
    )
    fig.tight_layout()
    output_path.parent.mkdir(parents=True, exist_ok=True)
    fig.savefig(output_path, dpi=170)
    plt.close(fig)


def write_csv(path: Path, rows: list[dict]):
    path.parent.mkdir(parents=True, exist_ok=True)
    with path.open("w", newline="") as stream:
        writer = csv.DictWriter(stream, fieldnames=list(rows[0]))
        writer.writeheader()
        writer.writerows(rows)


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("--bag-dir", type=Path, default=PROJECT_ROOT / "table_scan2")
    parser.add_argument(
        "--surface-dir",
        type=Path,
        default=(
            PROJECT_ROOT
            / "hospital_airgap_gp/results/table_scan_gp_outer_in_qc_filtered/preprocessed_surfaces"
        ),
    )
    parser.add_argument("--topic", default="/force_xyz/biased")
    parser.add_argument("--output-dir", type=Path, default=HERE / "results/force_diagnostics")
    args = parser.parse_args()

    args.output_dir.mkdir(parents=True, exist_ok=True)
    rows = []
    details = {}
    excluded_angles = {0, 4, 8}
    for bag_path in sorted(args.bag_dir.glob("*force_xyz.bag")):
        angle = angle_from_name(bag_path)
        trace = read_force_bag(bag_path, args.topic)
        estimate = detect_contact_transient(trace)
        surface_path = matching_surface(args.surface_dir, angle)
        reference = thz_reference(surface_path)
        centroid = reference["descriptor"]["centroid"]
        centroid = (float("nan"), float("nan")) if centroid is None else centroid
        dx, dy, dz = estimate.delta_force_sensor_xyz
        dix, diy = estimate.delta_force_image_xy
        cix, ciy = estimate.contact_direction_image_xy
        gix, giy = estimate.gap_direction_image_xy
        rows.append(
            {
                "angle_deg": angle,
                "bag_file": str(bag_path.resolve()),
                "topic": args.topic,
                "frame_id": trace.frame_id,
                "sample_count": len(trace.time_s),
                "duration_s": float(trace.time_s[-1]),
                "contact_onset_s": estimate.contact_onset_time_s,
                "z_overshoot_s": estimate.z_overshoot_time_s,
                "dx_sensor": dx,
                "dy_sensor": dy,
                "dz_sensor": dz,
                "dx_image": dix,
                "dy_image": diy,
                "contact_direction_x_image": cix,
                "contact_direction_y_image": ciy,
                "gap_direction_x_image": gix,
                "gap_direction_y_image": giy,
                "xy_jump_magnitude": estimate.xy_jump_magnitude,
                "xy_baseline_noise_scale": estimate.xy_baseline_noise_scale,
                "xy_jump_snr": estimate.xy_jump_snr,
                "settled_direction_concentration": (
                    estimate.settled_direction_concentration
                ),
                "z_derivative_robust_score": estimate.z_derivative_robust_score,
                "thz_centroid_x_mm": centroid[0],
                "thz_centroid_y_mm": centroid[1],
                "retained_for_gp_replay": int(angle not in excluded_angles),
            }
        )
        details[str(angle)] = {
            "trace": {
                "bag_path": str(trace.bag_path),
                "topic": trace.topic,
                "frame_id": trace.frame_id,
                "sample_count": len(trace.time_s),
                "duration_s": float(trace.time_s[-1]),
            },
            "contact": estimate.serializable(),
            "thz_reference": {
                "surface_path": str(surface_path.resolve()),
                "label": reference["descriptor"]["label"],
                "air_fraction": reference["descriptor"]["fraction"],
                "centroid": None
                if reference["descriptor"]["centroid"] is None
                else [float(value) for value in reference["descriptor"]["centroid"]],
            },
            "retained_for_gp_replay": angle not in excluded_angles,
        }
        plot_diagnostic(
            trace,
            estimate,
            reference,
            args.output_dir / "figures" / f"force_contact_{angle:03d}deg.png",
        )
        print(
            f"[{angle:02d} deg] onset={estimate.contact_onset_time_s:.3f}s "
            f"dF=({dx:.3f},{dy:.3f},{dz:.3f}) "
            f"gap_image=({gix:.3f},{giy:.3f})"
        )

    write_csv(args.output_dir / "force_contact_estimates.csv", rows)
    with (args.output_dir / "force_contact_estimates.json").open("w") as stream:
        json.dump(
            {
                "coordinate_conversion": "image_x=force_x, image_y=-force_y",
                "gap_direction": "opposite of persistent contact-force direction",
                "force_strength_usage": "direction only; absolute calibration unavailable",
                "records": details,
            },
            stream,
            indent=2,
        )


if __name__ == "__main__":
    main()
