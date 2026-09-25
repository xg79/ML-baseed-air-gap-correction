#!/usr/bin/env python3
"""Plot the 2D force-derived prior surfaces for every table_scan2 angle.

For each table_scan2 acquisition, a force transient is detected from its
matching force bag (force_prior.detect_contact_transient) and converted into a
gap direction. That direction defines a 0-1 "force possibility field"
(force_prior.directional_probability) that is high in the inferred gap
direction (away from the contact point) and low near it. This is the same
field that DirectionalFeatureMean uses to build the deterministic amplitude/
phase GP prior mean in run_force_prior_replay.py -- this script only
visualizes it, it does not fit or replay anything.

All 6 angles (0/4/8/12/16/20 deg) are plotted, including the 3 QC-excluded
ones (0/4/8 deg are excluded from THz GP training because of anomalous THz
surfaces, not because of the force data -- their force transients are still
usable diagnostics).

Two figures are produced:
- force_possibility_field.png: the dimensionless 0-1 force field itself, one
  panel per angle, sharing a fixed [0, 1] colorbar so all angles are directly
  comparable.
- force_prior_mean_surfaces.png: the actual amplitude/phase prior-mean
  surfaces fed into the GP (DirectionalFeatureMean output, in feature units),
  one row per feature, one column per angle, each row sharing one colorbar
  scale across all 6 angles.
"""

import argparse
import csv
import json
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
if str(HERE) not in sys.path:
    sys.path.insert(0, str(HERE))

from compare_original_client_outer_in import (  # noqa: E402
    rectangular_spiral_vertices,
    sample_polyline,
)
from force_prior import (  # noqa: E402
    DirectionalFeatureMean,
    detect_contact_transient,
    directional_probability,
    read_force_bag,
)
from render_table_scan2_early_stop_video import (  # noqa: E402
    ALL_ANGLES,
    QC_EXCLUDED_ANGLES,
    load_quality_flags,
    load_table_scan2_records,
)
from run_directional_uncertainty_experiment import (  # noqa: E402
    load_surface_records,
)
from run_force_prior_replay import (  # noqa: E402
    fit_directional_slopes,
    load_deployment_parameters,
    matching_force_bag,
)

DEFAULT_SOURCE_RESULTS = (
    PROJECT_ROOT / "hospital_airgap_gp" / "results" / "table_scan_gp_outer_in_qc_filtered"
)
DEFAULT_DEPLOYMENT_ARTIFACT = (
    PROJECT_ROOT
    / "hospital_airgap_gp"
    / "results"
    / "directional_uncertainty_stop"
    / "final_deployment_gp_parameters.json"
)
DEFAULT_BAG_DIR = PROJECT_ROOT / "table_scan2"
DEFAULT_OUTPUT_DIR = HERE / "results" / "force_prior_surfaces"
FEATURES = ("amplitude_error_log", "phase_error_log")


def direction_for(transient, direction_source):
    """gap = force_prior.py's default (-contact_direction); force = the raw force
    vector direction itself (+contact_direction), i.e. the sign-flipped variant."""
    if direction_source == "gap":
        return transient.gap_direction_image_xy
    if direction_source == "force":
        return transient.contact_direction_image_xy
    raise ValueError(f"unknown direction_source: {direction_source}")


def collect_force_fields(records, bag_dir, force_topic, pitch_mm, route_spacing_mm, direction_source):
    """Detect the force transient and build the geometric fields for every record."""
    fields = {}
    for record in records:
        angle_key = int(round(record.angle_deg))
        xx, yy = np.meshgrid(record.x_axis, record.y_axis)
        query_coordinates = np.column_stack([xx.ravel(), yy.ravel()])
        bounds = (
            float(record.x_axis[0]), float(record.x_axis[-1]),
            float(record.y_axis[0]), float(record.y_axis[-1]),
        )
        vertices = rectangular_spiral_vertices(bounds, pitch_mm)
        route_points, _ = sample_polyline(vertices, route_spacing_mm)
        try:
            bag_path = matching_force_bag(bag_dir, record.scan_id)
            trace = read_force_bag(bag_path, force_topic)
            transient = detect_contact_transient(trace)
        except Exception as error:  # noqa: BLE001
            fields[angle_key] = {"record": record, "error": str(error)}
            continue
        direction = direction_for(transient, direction_source)
        relative = directional_probability(
            query_coordinates, direction, bounds, profile_power=1.0
        ).reshape(xx.shape)
        fields[angle_key] = {
            "record": record,
            "bag_path": str(bag_path),
            "transient": transient,
            "direction": direction,
            "bounds": bounds,
            "route_points": route_points,
            "query_coordinates": query_coordinates,
            "relative_gap_probability": relative,
            "shape": xx.shape,
        }
    return fields


def plot_force_possibility_field(fields, quality_flags, direction_source, output_path):
    angles = sorted(fields)
    direction_label = (
        "gap direction (-force vector, force_prior.py default)"
        if direction_source == "gap"
        else "raw force vector direction (sign-flipped vs. default)"
    )
    figure, axes = plt.subplots(2, 3, figsize=(15, 10), constrained_layout=True)
    for index, angle in enumerate(angles):
        axis = axes.ravel()[index]
        entry = fields[angle]
        record = entry["record"]
        xx, yy = np.meshgrid(record.x_axis, record.y_axis)
        if "error" in entry:
            axis.text(0.5, 0.5, f"force detection failed:\n{entry['error']}",
                      ha="center", va="center", fontsize=8, wrap=True)
            axis.set_title(f"{angle} deg", fontsize=10)
            axis.set_xticks([])
            axis.set_yticks([])
            continue
        image = axis.pcolormesh(
            xx, yy, entry["relative_gap_probability"], shading="auto",
            cmap="viridis", vmin=0.0, vmax=1.0,
        )
        axis.plot(
            entry["route_points"][:, 0], entry["route_points"][:, 1],
            color="white", alpha=0.35, linewidth=0.6,
        )
        transient = entry["transient"]
        center = np.array([np.mean(record.x_axis), np.mean(record.y_axis)])
        direction = entry["direction"]
        arrow_length = 0.35 * float(np.ptp(record.x_axis))
        axis.arrow(
            center[0], center[1],
            direction[0] * arrow_length, direction[1] * arrow_length,
            color="red", width=0.05, head_width=0.6, length_includes_head=True, zorder=5,
        )
        axis.set_aspect("equal", adjustable="box")
        axis.set_xlabel("Stage x (mm)", fontsize=8)
        axis.set_ylabel("Stage y (mm)", fontsize=8)
        title = f"{angle} deg | SNR={transient.xy_jump_snr:.1f}"
        axis.set_title(title, fontsize=9)
        if angle in QC_EXCLUDED_ANGLES:
            for spine in axis.spines.values():
                spine.set_edgecolor("#b30000")
                spine.set_linewidth(2.5)
    figure.colorbar(
        image, ax=axes, fraction=0.03, pad=0.02,
        label="Force-derived possibility (0=at contact, 1=fully in arrow direction)",
    )
    figure.suptitle(
        f"Force possibility field (directional_probability), all table_scan2 angles\n"
        f"Red arrow = {direction_label}; red border = QC-excluded angle",
        fontsize=12,
    )
    output_path = Path(output_path)
    output_path.parent.mkdir(parents=True, exist_ok=True)
    figure.savefig(output_path, dpi=160, bbox_inches="tight")
    plt.close(figure)


def plot_prior_mean_surfaces(fields, slopes, prior_strength, direction_source, flip_prior_sign, output_path):
    angles = sorted(angle for angle in fields if "error" not in fields[angle])
    prior_maps = {feature: {} for feature in FEATURES}
    sign = -1.0 if flip_prior_sign else 1.0
    for angle in angles:
        entry = fields[angle]
        record = entry["record"]
        for feature in FEATURES:
            mean_function = DirectionalFeatureMean(
                global_mean=0.0,
                contact_to_gap_slope=sign * slopes[feature]["contact_to_gap_slope"],
                gap_direction_image_xy=entry["direction"],
                bounds=entry["bounds"],
                strength=prior_strength,
            )
            prior_maps[feature][angle] = mean_function(
                entry["query_coordinates"]
            ).reshape(entry["shape"])

    figure, axes = plt.subplots(2, len(angles), figsize=(2.6 * len(angles), 7.5), constrained_layout=True)
    for row, feature in enumerate(FEATURES):
        values = np.concatenate([prior_maps[feature][angle].ravel() for angle in angles])
        vmin, vmax = float(np.min(values)), float(np.max(values))
        image = None
        for column, angle in enumerate(angles):
            axis = axes[row, column]
            record = fields[angle]["record"]
            xx, yy = np.meshgrid(record.x_axis, record.y_axis)
            image = axis.pcolormesh(
                xx, yy, prior_maps[feature][angle], shading="auto",
                cmap="magma_r", vmin=vmin, vmax=vmax,
            )
            axis.set_aspect("equal", adjustable="box")
            axis.set_xticks([])
            axis.set_yticks([])
            if row == 0:
                axis.set_title(f"{angle} deg", fontsize=10)
            if column == 0:
                axis.set_ylabel(feature, fontsize=9)
            if angle in QC_EXCLUDED_ANGLES:
                for spine in axis.spines.values():
                    spine.set_edgecolor("#b30000")
                    spine.set_linewidth(2.5)
        figure.colorbar(image, ax=axes[row, :].tolist(), fraction=0.025, pad=0.01, label=feature)
    direction_note = (
        "gap direction (-force vector, force_prior.py default)"
        if direction_source == "gap"
        else "raw force vector direction (sign-flipped vs. default)"
    )
    slope_note = "contact_to_gap_slope SIGN FLIPPED" if flip_prior_sign else "contact_to_gap_slope as fitted (unflipped)"
    figure.suptitle(
        f"Force-prior GP mean surfaces (DirectionalFeatureMean), direction = {direction_note}\n"
        f"{slope_note}; shared colorbar per feature row; global_mean fixed at 0 to isolate the directional shape",
        fontsize=12,
    )
    output_path = Path(output_path)
    output_path.parent.mkdir(parents=True, exist_ok=True)
    figure.savefig(output_path, dpi=160, bbox_inches="tight")
    plt.close(figure)


def write_diagnostics_table(fields, quality_flags, output_path):
    rows = []
    for angle in sorted(fields):
        entry = fields[angle]
        record = entry["record"]
        row = {
            "angle_deg": record.angle_deg,
            "scan_id": record.scan_id,
            "qc_excluded": "1" if angle in QC_EXCLUDED_ANGLES else "0",
        }
        if "error" in entry:
            row["force_detection_error"] = entry["error"]
        else:
            transient = entry["transient"]
            row.update(
                {
                    "force_detection_error": "",
                    "gap_direction_x": transient.gap_direction_image_xy[0],
                    "gap_direction_y": transient.gap_direction_image_xy[1],
                    "xy_jump_magnitude": transient.xy_jump_magnitude,
                    "xy_jump_snr": transient.xy_jump_snr,
                    "settled_direction_concentration": transient.settled_direction_concentration,
                    "bag_path": entry["bag_path"],
                }
            )
        rows.append(row)
    fieldnames = [
        "angle_deg", "scan_id", "qc_excluded", "force_detection_error",
        "gap_direction_x", "gap_direction_y", "xy_jump_magnitude",
        "xy_jump_snr", "settled_direction_concentration", "bag_path",
    ]
    output_path = Path(output_path)
    output_path.parent.mkdir(parents=True, exist_ok=True)
    with output_path.open("w", newline="") as stream:
        writer = csv.DictWriter(stream, fieldnames=fieldnames)
        writer.writeheader()
        for row in rows:
            writer.writerow({key: row.get(key, "") for key in fieldnames})


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--source-results", default=str(DEFAULT_SOURCE_RESULTS))
    parser.add_argument("--deployment-artifact", default=str(DEFAULT_DEPLOYMENT_ARTIFACT))
    parser.add_argument("--bag-dir", default=str(DEFAULT_BAG_DIR))
    parser.add_argument("--force-topic", default="/force_xyz/biased")
    parser.add_argument("--output-dir", default=str(DEFAULT_OUTPUT_DIR))
    parser.add_argument("--pitch-mm", type=float, default=4.0)
    parser.add_argument("--route-spacing-mm", type=float, default=0.5)
    parser.add_argument("--prior-strength", type=float, default=1.0)
    parser.add_argument(
        "--direction-source", choices=["gap", "force"], default="gap",
        help=(
            "'gap' = force_prior.py default (-contact_direction, high on the side "
            "opposite the force jump); confirmed correct. 'force' = sign-flipped "
            "direction variant, kept only for reference."
        ),
    )
    parser.add_argument(
        "--flip-prior-sign", action="store_true",
        help=(
            "Negate contact_to_gap_slope before building DirectionalFeatureMean, "
            "i.e. flip the sign of the amplitude/phase prior values themselves "
            "(independent of --direction-source, which controls the direction vector)."
        ),
    )
    args = parser.parse_args()

    output_dir = Path(args.output_dir).resolve()
    figures_dir = output_dir / "figures"
    tables_dir = output_dir / "tables"
    suffix = "" if args.direction_source == "gap" else "_force_direction"
    prior_suffix = suffix + ("_sign_flipped" if args.flip_prior_sign else "")

    source_results = Path(args.source_results).resolve()
    records = load_table_scan2_records(source_results)
    quality_flags = load_quality_flags(source_results)

    # contact_to_gap_slope is fitted on table_scan only (known gap direction),
    # exactly as in run_force_prior_replay.fit_directional_slopes.
    all_records = load_surface_records(source_results)
    slopes, _ = fit_directional_slopes(all_records)

    fields = collect_force_fields(
        records, Path(args.bag_dir), args.force_topic, args.pitch_mm, args.route_spacing_mm,
        args.direction_source,
    )

    for angle, entry in sorted(fields.items()):
        if "error" in entry:
            print(f"{angle} deg: force detection FAILED -- {entry['error']}")
        else:
            transient = entry["transient"]
            print(
                f"{angle} deg: gap_direction=({transient.gap_direction_image_xy[0]:.3f},"
                f"{transient.gap_direction_image_xy[1]:.3f}) "
                f"plotted_direction=({entry['direction'][0]:.3f},{entry['direction'][1]:.3f}) "
                f"SNR={transient.xy_jump_snr:.2f}"
            )

    plot_force_possibility_field(
        fields, quality_flags, args.direction_source,
        figures_dir / f"force_possibility_field{suffix}.png",
    )
    successful = {angle: entry for angle, entry in fields.items() if "error" not in entry}
    if successful:
        plot_prior_mean_surfaces(
            successful, slopes, args.prior_strength, args.direction_source, args.flip_prior_sign,
            figures_dir / f"force_prior_mean_surfaces{prior_suffix}.png",
        )
    write_diagnostics_table(fields, quality_flags, tables_dir / f"force_transient_diagnostics{suffix}.csv")

    (output_dir / "run_metadata.json").write_text(
        json.dumps(
            {
                "source_results": str(source_results),
                "bag_dir": str(Path(args.bag_dir).resolve()),
                "force_topic": args.force_topic,
                "direction_source": args.direction_source,
                "flip_prior_sign": args.flip_prior_sign,
                "angles": sorted(fields),
                "qc_excluded_angles": list(QC_EXCLUDED_ANGLES),
                "contact_to_gap_slopes": {
                    feature: slopes[feature]["contact_to_gap_slope"] for feature in FEATURES
                },
                "note": (
                    "force_possibility_field is the dimensionless 0-1 directional_probability "
                    "field; force_prior_mean_surfaces is that field mapped through "
                    "DirectionalFeatureMean into amplitude/phase feature units "
                    "(global_mean fixed at 0 here to isolate the directional shape)."
                ),
            },
            indent=2,
        )
        + "\n"
    )
    print(f"wrote figures to {figures_dir}")
    print(f"wrote {output_dir / 'run_metadata.json'}")


if __name__ == "__main__":
    main()
