#!/usr/bin/env python3
import argparse
from collections import Counter
import csv
import json
from pathlib import Path
import sys

import matplotlib

matplotlib.use("Agg")
import matplotlib.pyplot as plt
import numpy as np

SCRIPT_DIR = Path(__file__).resolve().parent
if str(SCRIPT_DIR) not in sys.path:
    sys.path.insert(0, str(SCRIPT_DIR))

from synthetic_thz_common import (  # noqa: E402
    add_calibrated_spectral_noise,
    build_reflection_libraries,
    build_scenario_fields,
    build_scenario_manifest,
    build_skin_profiles,
    compact_features_from_selected,
    field_axes,
    frequency_spot_sigmas_pixels,
    generate_waveform_examples,
    ground_truth_spot_score,
    load_config,
    profiles_as_json,
    spot_averaged_selected_reflections,
    state_map_from_fields,
)
from thz_physics_model import (  # noqa: E402
    compact_spectral_features,
    frequency_dependent_spot_fwhm_mm,
    prepare_calibration,
    reflection_to_waveform,
    skin_reflection,
    spectral_feature_indices,
)


def parse_args():
    parser = argparse.ArgumentParser(
        description="Generate synthetic 2D THz air-gap fields."
    )
    parser.add_argument(
        "--config",
        default=str(
            SCRIPT_DIR.parent / "configs" / "synthetic_thz_config.yaml"
        ),
    )
    parser.add_argument(
        "--output-dir",
        default=str(
            SCRIPT_DIR.parent / "results" / "synthetic_thz"
        ),
    )
    return parser.parse_args()


def write_csv(path, rows):
    path = Path(path)
    path.parent.mkdir(parents=True, exist_ok=True)
    with path.open("w", newline="") as handle:
        writer = csv.DictWriter(handle, fieldnames=list(rows[0]))
        writer.writeheader()
        writer.writerows(rows)


def physics_validation(
    output_dir, calibration, profile, feature_indices, config
):
    validation_dir = output_dir / "physics_validation"
    validation_dir.mkdir(parents=True, exist_ok=True)
    parameters = {
        "d0_m": profile.d0_um * 1e-6,
        "H1": profile.H1,
        "d1_m": profile.d1_um * 1e-6,
        "H2": profile.H2,
    }
    cases = [
        ("contact", profile.H0, 0.0),
        ("dry_H0_0.10", 0.10, 0.0),
        ("gap_0.05mm", profile.H0, 0.05),
        ("gap_0.10mm", profile.H0, 0.10),
        ("gap_0.20mm", profile.H0, 0.20),
        ("gap_0.50mm", profile.H0, 0.50),
        ("gap_1.00mm", profile.H0, 1.00),
        ("gap_1.50mm", profile.H0, 1.50),
        ("gap_2.00mm", profile.H0, 2.00),
    ]
    reflections = {}
    waveforms = {}
    features = {}
    rows = []
    for name, h0, gap_mm in cases:
        reflection = skin_reflection(
            calibration,
            H0=float(h0),
            air_gap_m=float(gap_mm) * 1e-3,
            **parameters,
        )
        waveform = reflection_to_waveform(calibration, reflection)
        feature = compact_spectral_features(
            calibration, reflection, feature_indices
        )
        reflections[name] = reflection
        waveforms[name] = waveform
        features[name] = feature

    contact_feature = features["contact"]
    contact_waveform = waveforms["contact"]
    for name, h0, gap_mm in cases:
        rows.append(
            {
                "case": name,
                "H0": f"{h0:.6f}",
                "air_gap_mm": f"{gap_mm:.6f}",
                "feature_distance_from_contact": (
                    f"{np.linalg.norm(features[name] - contact_feature):.8f}"
                ),
                "waveform_rmse_from_contact": (
                    f"{np.sqrt(np.mean((waveforms[name] - contact_waveform) ** 2)):.8f}"
                ),
                "waveform_peak_abs": (
                    f"{np.max(np.abs(waveforms[name])):.8f}"
                ),
            }
        )
    write_csv(validation_dir / "physics_sweep.csv", rows)

    figure, axes = plt.subplots(2, 1, figsize=(10, 8))
    for name in (
        "contact",
        "dry_H0_0.10",
        "gap_0.20mm",
        "gap_1.00mm",
        "gap_2.00mm",
    ):
        axes[0].plot(
            calibration.time_ps,
            waveforms[name],
            label=name,
            linewidth=1.0,
        )
    axes[0].set_xlabel("Time (ps)")
    axes[0].set_ylabel("Electric field (a.u.)")
    axes[0].set_title("Simulated raw 1504-sample waveforms")
    axes[0].legend(fontsize=8, ncol=3)
    axes[0].grid(alpha=0.2)

    selected_frequency = calibration.frequency_thz[feature_indices]
    air_spectral_peak = float(
        np.max(
            np.abs(
                calibration.air_reference_reflection
                * calibration.incident_spectrum
            )
        )
    )
    for name in (
        "contact",
        "dry_H0_0.10",
        "gap_0.20mm",
        "gap_1.00mm",
        "gap_2.00mm",
    ):
        reflected_spectrum = (
            reflections[name] * calibration.incident_spectrum
        )
        axes[1].scatter(
            selected_frequency,
            np.abs(reflected_spectrum[feature_indices])
            / max(air_spectral_peak, 1e-12),
            label=name,
            s=12,
            alpha=0.8,
        )
    axes[1].set_xlabel("Frequency (THz)")
    axes[1].set_ylabel("Reflected spectral amplitude / air-reference peak")
    axes[1].set_title(
        "Stable reference-power feature frequencies (low-SNR nulls excluded)"
    )
    axes[1].grid(alpha=0.2)
    figure.tight_layout()
    figure.savefig(
        validation_dir / "physics_waveform_and_spectrum.png", dpi=180
    )
    plt.close(figure)

    frequency = np.linspace(
        config["optics"]["processing_band_thz"][0],
        config["optics"]["processing_band_thz"][1],
        300,
    )
    fwhm = frequency_dependent_spot_fwhm_mm(
        frequency,
        calibration.effective_frequency_thz,
        config["optics"]["spot_fwhm_mm_at_reference"],
        *config["optics"]["processing_band_thz"],
    )
    figure, axis = plt.subplots(figsize=(8, 4.5))
    axis.plot(frequency, fwhm, linewidth=2.0)
    axis.axvline(
        calibration.effective_frequency_thz,
        color="black",
        linestyle="--",
        linewidth=1.0,
        label=(
            f"power-weighted reference "
            f"{calibration.effective_frequency_thz:.3f} THz"
        ),
    )
    axis.axhline(3.0, color="grey", linestyle=":", linewidth=1.0)
    axis.set_xlabel("Frequency (THz)")
    axis.set_ylabel("Gaussian spot FWHM (mm)")
    axis.set_title("Configured frequency-dependent spot size")
    axis.grid(alpha=0.2)
    axis.legend()
    figure.tight_layout()
    figure.savefig(validation_dir / "spot_size_vs_frequency.png", dpi=180)
    plt.close(figure)

    noncontact_distances = [
        float(row["feature_distance_from_contact"]) for row in rows[1:]
    ]
    if not np.all(np.isfinite(noncontact_distances)):
        raise RuntimeError("Non-finite response in physics sweep")
    if max(noncontact_distances) <= 1e-6:
        raise RuntimeError("Air gap does not alter the simulated response")
    return rows


def plot_scenario_examples(
    output_dir, manifest, gap_maps, dry_maps, score_maps, x, y
):
    selected = {}
    for index, record in enumerate(manifest):
        selected.setdefault(record["scenario_class"], index)
    figure, axes = plt.subplots(
        len(selected), 3, figsize=(12, 3.0 * len(selected))
    )
    extent = (x[0], x[-1], y[0], y[-1])
    for row_index, (scenario_class, scenario_index) in enumerate(
        selected.items()
    ):
        panels = (
            (gap_maps[scenario_index], "True air-gap thickness (mm)", "magma"),
            (dry_maps[scenario_index], "Dry-skin mask", "cividis"),
            (score_maps[scenario_index], "3 mm spot ground-truth score", "viridis"),
        )
        for column_index, (values, title, colormap) in enumerate(panels):
            axis = axes[row_index, column_index]
            image = axis.imshow(
                values,
                origin="lower",
                extent=extent,
                aspect="auto",
                cmap=colormap,
                vmin=0.0,
            )
            axis.set_title(f"{scenario_class}: {title}", fontsize=9)
            axis.set_xlabel("x (mm)")
            axis.set_ylabel("y (mm)")
            figure.colorbar(image, ax=axis, fraction=0.046)
    figure.tight_layout()
    figure.savefig(output_dir / "scenario_examples.png", dpi=160)
    plt.close(figure)


def main():
    args = parse_args()
    config = load_config(args.config)
    output_dir = Path(args.output_dir).resolve()
    output_dir.mkdir(parents=True, exist_ok=True)
    rng = np.random.default_rng(int(config["dataset"]["random_seed"]))

    calibration = prepare_calibration(
        config["calibration"]["path"],
        incidence_angle_deg=config["optics"]["incidence_angle_deg"],
        quartz_thickness_m=config["optics"]["quartz_thickness_m"],
        frequency_band_thz=tuple(
            config["optics"]["processing_band_thz"]
        ),
        maximum_air_gap_m=(
            float(config["air_gap"]["library_max_um"]) * 1e-6
        ),
        trace_index_for_noise=config["calibration"][
            "trace_index_for_noise"
        ],
    )
    feature_indices = spectral_feature_indices(
        calibration,
        config["dataset"]["spectral_feature_frequencies"],
        tuple(config["optics"]["processing_band_thz"]),
    )
    profiles = build_skin_profiles(config, rng)
    manifest = build_scenario_manifest(config, profiles, rng)
    x, y = field_axes(config)
    gaps, dry_h0_values, libraries = build_reflection_libraries(
        calibration, profiles, config
    )

    scenario_count = len(manifest)
    grid_shape = (len(y), len(x))
    feature_count = len(feature_indices) * 3
    example_count = int(
        config["dataset"]["waveform_examples_per_scenario"]
    )
    features = np.empty(
        (scenario_count, *grid_shape, feature_count), dtype=np.float32
    )
    gap_maps = np.empty(
        (scenario_count, *grid_shape), dtype=np.float32
    )
    dry_maps = np.empty(
        (scenario_count, *grid_shape), dtype=bool
    )
    score_maps = np.empty(
        (scenario_count, *grid_shape), dtype=np.float32
    )
    point_labels = np.empty(
        (scenario_count, *grid_shape), dtype=bool
    )
    example_points = np.empty(
        (scenario_count, example_count, 2), dtype=np.float32
    )
    example_waveforms = np.empty(
        (
            scenario_count,
            example_count,
            calibration.original_length,
        ),
        dtype=np.float32,
    )
    example_features = np.empty(
        (scenario_count, example_count, feature_count), dtype=np.float32
    )
    example_scores = np.empty(
        (scenario_count, example_count), dtype=np.float32
    )

    profile_lookup = {
        profile.profile_id: profile for profile in profiles
    }
    for scenario_index, record in enumerate(manifest):
        profile = profile_lookup[int(record["profile_id"])]
        fields = build_scenario_fields(
            record, profile, config, x, y
        )
        state_map = state_map_from_fields(fields, gaps)
        selected_reflections = spot_averaged_selected_reflections(
            calibration,
            state_map,
            libraries[profile.profile_id],
            feature_indices,
            config,
        )
        feature_rng = np.random.default_rng(
            int(record["scenario_seed"]) + 3571
        )
        selected_reflections = add_calibrated_spectral_noise(
            calibration,
            selected_reflections,
            feature_indices,
            feature_rng,
            noise_scale=float(
                config["dataset"].get("spectral_noise_scale", 1.0)
            ),
        )
        scenario_features = compact_features_from_selected(
            calibration, selected_reflections, feature_indices
        )
        score, labels = ground_truth_spot_score(
            fields, calibration, config
        )
        scenario_rng = np.random.default_rng(
            int(record["scenario_seed"]) + 7919
        )
        points, waveforms, waveform_features = (
            generate_waveform_examples(
                calibration,
                state_map,
                libraries[profile.profile_id],
                x,
                y,
                config,
                scenario_rng,
            )
        )
        x_indices = np.clip(
            np.rint(points[:, 0] / (x[1] - x[0])).astype(int),
            0,
            len(x) - 1,
        )
        y_indices = np.clip(
            np.rint(points[:, 1] / (y[1] - y[0])).astype(int),
            0,
            len(y) - 1,
        )

        features[scenario_index] = scenario_features
        gap_maps[scenario_index] = fields["gap_mm"]
        dry_maps[scenario_index] = fields["dry_mask"]
        score_maps[scenario_index] = score
        point_labels[scenario_index] = labels
        example_points[scenario_index] = points
        example_waveforms[scenario_index] = waveforms
        example_features[scenario_index] = waveform_features
        example_scores[scenario_index] = score[y_indices, x_indices]
        record.update(
            {
                "maximum_gap_mm": float(fields["maximum_gap_mm"]),
                "gap_area_fraction": float(
                    np.mean(fields["gap_mm"] > 0.0)
                ),
                "dry_area_fraction": float(
                    np.mean(fields["dry_mask"])
                ),
                "dry_H0": float(fields["dry_h0"]),
                "point_positive_fraction": float(np.mean(labels)),
            }
        )
        print(
            f"[{scenario_index + 1:02d}/{scenario_count}] "
            f"{record['scenario_id']} {record['scenario_class']} "
            f"{record['split']}"
        )

    physics_rows = physics_validation(
        output_dir,
        calibration,
        profiles[0],
        feature_indices,
        config,
    )
    plot_scenario_examples(
        output_dir, manifest, gap_maps, dry_maps, score_maps, x, y
    )

    dataset_path = output_dir / "synthetic_thz_fields.npz"
    np.savez_compressed(
        dataset_path,
        x_mm=x.astype(np.float32),
        y_mm=y.astype(np.float32),
        spectral_frequency_thz=calibration.frequency_thz[
            feature_indices
        ].astype(np.float32),
        feature_indices=feature_indices,
        features=features,
        gap_thickness_mm=gap_maps,
        dry_mask=dry_maps,
        ground_truth_gap_score=score_maps,
        point_gap_label=point_labels,
        scenario_id=np.asarray(
            [row["scenario_id"] for row in manifest]
        ),
        scenario_class=np.asarray(
            [row["scenario_class"] for row in manifest]
        ),
        scenario_positive=np.asarray(
            [row["scenario_positive"] for row in manifest], dtype=bool
        ),
        split=np.asarray([row["split"] for row in manifest]),
        profile_id=np.asarray(
            [row["profile_id"] for row in manifest], dtype=np.int16
        ),
        waveform_example_points_mm=example_points,
        waveform_examples=example_waveforms,
        waveform_example_features=example_features,
        waveform_example_ground_truth_score=example_scores,
        time_ps=calibration.time_ps.astype(np.float32),
        measured_air_reference=calibration.measured_reference.astype(
            np.float32
        ),
        calibration_path=calibration.path,
        calibration_effective_frequency_thz=(
            calibration.effective_frequency_thz
        ),
        calibration_noise_std=calibration.noise_std,
        config_json=json.dumps(config),
        profiles_json=json.dumps(profiles_as_json(profiles)),
        scenario_manifest_json=json.dumps(manifest),
    )
    np.savez_compressed(
        output_dir / "reflection_library.npz",
        gap_levels_mm=gaps.astype(np.float32),
        dry_H0_values=dry_h0_values.astype(np.float32),
        reflection=libraries,
        frequency_thz=calibration.frequency_thz.astype(np.float32),
        profile_json=json.dumps(profiles_as_json(profiles)),
        calibration_path=calibration.path,
    )
    write_csv(output_dir / "scenario_manifest.csv", manifest)

    spot_fwhm = frequency_dependent_spot_fwhm_mm(
        np.asarray(config["optics"]["processing_band_thz"]),
        calibration.effective_frequency_thz,
        config["optics"]["spot_fwhm_mm_at_reference"],
        *config["optics"]["processing_band_thz"],
    )
    metadata = {
        "dataset_path": str(dataset_path),
        "calibration_path": calibration.path,
        "calibration_effective_frequency_thz": (
            calibration.effective_frequency_thz
        ),
        "calibration_noise_std": calibration.noise_std,
        "spot_model": (
            "Gaussian coherent electric-field average; "
            "FWHM(f)=3 mm*f_reference/f"
        ),
        "spot_fwhm_mm_at_band_edges": spot_fwhm.tolist(),
        "field_shape_y_x": list(grid_shape),
        "field_point_count": int(np.prod(grid_shape)),
        "scenario_count": scenario_count,
        "scenario_class_counts": dict(
            Counter(row["scenario_class"] for row in manifest)
        ),
        "split_counts": dict(Counter(row["split"] for row in manifest)),
        "feature_shape": list(features.shape),
        "waveform_example_shape": list(example_waveforms.shape),
        "physics_validation": physics_rows,
        "important_limitations": [
            "The spot-size law is an explicit optical assumption, not a measured beam profile.",
            "Synthetic labels are known by construction and do not replace hospital validation.",
            "Gap thickness is quantized to 25 um in the reflection library.",
            "Dry skin is represented by H0 only; roughness, scar and lesion morphology are not modeled.",
        ],
    }
    with (output_dir / "generation_metadata.json").open("w") as handle:
        json.dump(metadata, handle, indent=2)
    print(f"Saved dataset: {dataset_path}")
    print(f"Saved metadata: {output_dir / 'generation_metadata.json'}")


if __name__ == "__main__":
    main()
