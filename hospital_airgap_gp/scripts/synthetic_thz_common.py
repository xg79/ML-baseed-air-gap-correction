#!/usr/bin/env python3
from dataclasses import asdict, dataclass
import json
import math
from pathlib import Path

import numpy as np
import yaml
from scipy.ndimage import gaussian_filter
from scipy.optimize import minimize
from scipy.special import expit

from thz_physics_model import (
    compact_spectral_features,
    frequency_dependent_spot_fwhm_mm,
    reflection_to_waveform,
    skin_reflection,
    spectral_feature_indices,
)


PROJECT_ROOT = Path(__file__).resolve().parents[2]
SCENARIO_CLASSES = (
    "good_contact",
    "dry_only",
    "left_gap",
    "right_gap",
    "top_gap",
    "bottom_gap",
    "center_gap",
    "global_gap",
)
NEGATIVE_CLASSES = {"good_contact", "dry_only"}


@dataclass(frozen=True)
class SkinProfile:
    profile_id: int
    H0: float
    H1: float
    H2: float
    d0_um: float
    d1_um: float
    split: str


@dataclass
class LogisticModel:
    feature_mean: np.ndarray
    feature_scale: np.ndarray
    coefficients: np.ndarray
    intercept: float
    regularization: float

    def decision_function(self, features):
        standardized = (
            np.asarray(features, dtype=np.float64) - self.feature_mean
        ) / self.feature_scale
        return standardized @ self.coefficients + self.intercept

    def predict_proba(self, features):
        return expit(self.decision_function(features))

    def to_json_dict(self):
        return {
            "feature_mean": self.feature_mean.tolist(),
            "feature_scale": self.feature_scale.tolist(),
            "coefficients": self.coefficients.tolist(),
            "intercept": float(self.intercept),
            "regularization": float(self.regularization),
        }


def load_config(path):
    path = Path(path).resolve()
    with path.open() as handle:
        config = yaml.safe_load(handle)
    calibration = Path(config["calibration"]["path"])
    if not calibration.is_absolute():
        calibration = PROJECT_ROOT / calibration
    config["calibration"]["path"] = str(calibration.resolve())
    return config


def field_axes(config):
    field = config["field"]
    spacing = float(field["grid_spacing_mm"])
    x = np.arange(
        0.0, float(field["width_mm"]) + spacing * 0.25, spacing
    )
    y = np.arange(
        0.0, float(field["height_mm"]) + spacing * 0.25, spacing
    )
    return x, y


def _sample_range(rng, values):
    return float(rng.uniform(float(values[0]), float(values[1])))


def build_skin_profiles(config, rng):
    profile_config = config["skin_profiles"]
    count = int(profile_config["count"])
    train_count = max(
        1, int(round(count * float(config["dataset"]["train_fraction"])))
    )
    validation_count = max(
        1,
        int(round(count * float(config["dataset"]["validation_fraction"]))),
    )
    if train_count + validation_count >= count:
        train_count = max(1, count - 2)
        validation_count = 1

    profiles = []
    for profile_id in range(count):
        if profile_id < train_count:
            split = "train"
        elif profile_id < train_count + validation_count:
            split = "validation"
        else:
            split = "test"
        profiles.append(
            SkinProfile(
                profile_id=profile_id,
                H0=_sample_range(rng, profile_config["H0_range"]),
                H1=_sample_range(rng, profile_config["H1_range"]),
                H2=_sample_range(rng, profile_config["H2_range"]),
                d0_um=_sample_range(rng, profile_config["d0_um_range"]),
                d1_um=_sample_range(rng, profile_config["d1_um_range"]),
                split=split,
            )
        )
    return profiles


def build_scenario_manifest(config, profiles, rng):
    count = int(config["dataset"]["scenario_count"])
    class_count = len(SCENARIO_CLASSES)
    if count < class_count * 3:
        raise ValueError("scenario_count must allow every class in every split")

    profile_ids = {
        split: [p.profile_id for p in profiles if p.split == split]
        for split in ("train", "validation", "test")
    }
    fractions = config["dataset"]
    per_class = count // class_count
    remainder = count % class_count
    records = []
    scenario_index = 0
    for class_index, scenario_class in enumerate(SCENARIO_CLASSES):
        class_size = per_class + int(class_index < remainder)
        train_size = max(
            1, int(round(class_size * float(fractions["train_fraction"])))
        )
        validation_size = max(
            1,
            int(round(class_size * float(fractions["validation_fraction"]))),
        )
        if train_size + validation_size >= class_size:
            train_size = max(1, class_size - 2)
            validation_size = 1
        split_order = (
            ["train"] * train_size
            + ["validation"] * validation_size
            + ["test"] * (class_size - train_size - validation_size)
        )
        for class_ordinal, split in enumerate(split_order):
            candidate_profiles = profile_ids[split]
            profile_id = candidate_profiles[
                class_ordinal % len(candidate_profiles)
            ]
            records.append(
                {
                    "scenario_id": f"S{scenario_index:03d}",
                    "scenario_class": scenario_class,
                    "scenario_positive": int(
                        scenario_class not in NEGATIVE_CLASSES
                    ),
                    "split": split,
                    "profile_id": profile_id,
                    "scenario_seed": int(rng.integers(0, 2**31 - 1)),
                }
            )
            scenario_index += 1
    records.sort(key=lambda item: item["scenario_id"])
    return records


def _ellipse_field(xx, yy, center, radii):
    normalized = (
        ((xx - center[0]) / radii[0]) ** 2
        + ((yy - center[1]) / radii[1]) ** 2
    )
    return np.where(
        normalized <= 1.0,
        np.sqrt(np.clip(1.0 - normalized, 0.0, 1.0)),
        0.0,
    )


def _dry_patch(xx, yy, rng):
    width = float(np.max(xx) - np.min(xx))
    height = float(np.max(yy) - np.min(yy))
    center = (
        float(rng.uniform(0.2 * width, 0.8 * width)),
        float(rng.uniform(0.2 * height, 0.8 * height)),
    )
    radii = (
        float(rng.uniform(1.5, 4.0)),
        float(rng.uniform(1.5, 4.0)),
    )
    shape = _ellipse_field(xx, yy, center, radii)
    return shape > 0.18


def build_scenario_fields(record, profile, config, x, y):
    rng = np.random.default_rng(int(record["scenario_seed"]))
    xx, yy = np.meshgrid(x, y)
    width = float(x[-1] - x[0])
    height = float(y[-1] - y[0])
    gap_mm = np.zeros_like(xx, dtype=np.float64)
    scenario_class = record["scenario_class"]
    maximum_gap_mm = 0.0

    if scenario_class not in NEGATIVE_CLASSES:
        maximum_gap_mm = float(
            rng.choice(config["air_gap"]["visible_max_mm_choices"])
        )
        edge_width = float(rng.uniform(3.0, 7.0))
        if scenario_class == "left_gap":
            inward = np.clip(1.0 - xx / edge_width, 0.0, 1.0)
            center = float(rng.uniform(0.15 * height, 0.85 * height))
            radius = float(rng.uniform(3.0, 7.5))
            longitudinal = np.sqrt(
                np.clip(1.0 - ((yy - center) / radius) ** 2, 0.0, 1.0)
            )
            shape = inward * longitudinal
        elif scenario_class == "right_gap":
            inward = np.clip(
                1.0 - (width - xx) / edge_width, 0.0, 1.0
            )
            center = float(rng.uniform(0.15 * height, 0.85 * height))
            radius = float(rng.uniform(3.0, 7.5))
            longitudinal = np.sqrt(
                np.clip(1.0 - ((yy - center) / radius) ** 2, 0.0, 1.0)
            )
            shape = inward * longitudinal
        elif scenario_class == "top_gap":
            inward = np.clip(
                1.0 - (height - yy) / edge_width, 0.0, 1.0
            )
            center = float(rng.uniform(0.15 * width, 0.85 * width))
            radius = float(rng.uniform(3.0, 7.5))
            longitudinal = np.sqrt(
                np.clip(1.0 - ((xx - center) / radius) ** 2, 0.0, 1.0)
            )
            shape = inward * longitudinal
        elif scenario_class == "bottom_gap":
            inward = np.clip(1.0 - yy / edge_width, 0.0, 1.0)
            center = float(rng.uniform(0.15 * width, 0.85 * width))
            radius = float(rng.uniform(3.0, 7.5))
            longitudinal = np.sqrt(
                np.clip(1.0 - ((xx - center) / radius) ** 2, 0.0, 1.0)
            )
            shape = inward * longitudinal
        elif scenario_class == "center_gap":
            center = (
                float(rng.uniform(0.35 * width, 0.65 * width)),
                float(rng.uniform(0.35 * height, 0.65 * height)),
            )
            radii = (
                float(rng.uniform(2.5, 5.0)),
                float(rng.uniform(2.5, 5.0)),
            )
            shape = _ellipse_field(xx, yy, center, radii)
        elif scenario_class == "global_gap":
            angle = float(rng.uniform(0.0, 2.0 * np.pi))
            projection = (
                np.cos(angle) * (xx - width / 2.0) / max(width, 1e-9)
                + np.sin(angle)
                * (yy - height / 2.0)
                / max(height, 1e-9)
            )
            projection = (
                projection - np.min(projection)
            ) / max(np.ptp(projection), 1e-9)
            shape = 0.35 + 0.65 * projection
        else:
            raise ValueError(f"Unknown scenario class: {scenario_class}")
        gap_mm = maximum_gap_mm * shape

    dry_h0_values = np.linspace(
        float(config["skin_profiles"]["dry_H0_range"][0]),
        float(config["skin_profiles"]["dry_H0_range"][1]),
        5,
    )
    dry_h0_index = int(rng.integers(0, len(dry_h0_values)))
    dry_h0 = float(dry_h0_values[dry_h0_index])
    dry_mask = np.zeros_like(gap_mm, dtype=bool)
    if scenario_class == "dry_only" or (
        scenario_class not in NEGATIVE_CLASSES and rng.random() < 0.45
    ):
        dry_mask = _dry_patch(xx, yy, rng)
        dry_mask &= gap_mm <= 0.0

    h0_map = np.full_like(gap_mm, profile.H0)
    h0_map[dry_mask] = dry_h0
    return {
        "gap_mm": gap_mm,
        "dry_mask": dry_mask,
        "h0_map": h0_map,
        "dry_h0": dry_h0,
        "dry_h0_index": dry_h0_index,
        "maximum_gap_mm": maximum_gap_mm,
    }


def gap_levels_mm(config):
    gap = config["air_gap"]
    step = float(gap["library_step_um"]) / 1000.0
    return np.arange(
        float(gap["library_min_um"]) / 1000.0,
        float(gap["library_max_um"]) / 1000.0 + step * 0.25,
        step,
    )


def build_reflection_libraries(calibration, profiles, config):
    gaps = gap_levels_mm(config)
    dry_h0_values = np.linspace(
        float(config["skin_profiles"]["dry_H0_range"][0]),
        float(config["skin_profiles"]["dry_H0_range"][1]),
        5,
    )
    libraries = np.empty(
        (
            len(profiles),
            len(gaps) + len(dry_h0_values),
            len(calibration.frequency_thz),
        ),
        dtype=np.complex64,
    )
    for profile in profiles:
        parameters = {
            "d0_m": profile.d0_um * 1e-6,
            "H1": profile.H1,
            "d1_m": profile.d1_um * 1e-6,
            "H2": profile.H2,
        }
        for gap_index, gap_mm in enumerate(gaps):
            libraries[profile.profile_id, gap_index] = skin_reflection(
                calibration,
                H0=profile.H0,
                air_gap_m=float(gap_mm) * 1e-3,
                **parameters,
            )
        for dry_index, dry_h0 in enumerate(dry_h0_values):
            libraries[
                profile.profile_id, len(gaps) + dry_index
            ] = skin_reflection(
                calibration,
                H0=float(dry_h0),
                air_gap_m=0.0,
                **parameters,
            )
    return gaps, dry_h0_values, libraries


def state_map_from_fields(fields, gaps):
    step = float(gaps[1] - gaps[0])
    gap_index = np.rint(fields["gap_mm"] / step).astype(np.int64)
    gap_index = np.clip(gap_index, 0, len(gaps) - 1)
    state = gap_index
    dry_state = len(gaps) + int(fields["dry_h0_index"])
    state = np.where(
        fields["dry_mask"] & (gap_index == 0), dry_state, state
    )
    return state.astype(np.int16)


def frequency_spot_sigmas_pixels(
    calibration, frequency_thz, config
):
    optics = config["optics"]
    fwhm = frequency_dependent_spot_fwhm_mm(
        frequency_thz,
        calibration.effective_frequency_thz,
        fwhm_at_reference_mm=float(
            optics["spot_fwhm_mm_at_reference"]
        ),
        frequency_floor_thz=float(
            optics["processing_band_thz"][0]
        ),
        frequency_ceiling_thz=float(
            optics["processing_band_thz"][1]
        ),
    )
    sigma_mm = fwhm / (2.0 * math.sqrt(2.0 * math.log(2.0)))
    return sigma_mm / float(config["field"]["grid_spacing_mm"])


def spot_averaged_selected_reflections(
    calibration,
    state_map,
    profile_library,
    feature_indices,
    config,
):
    local = profile_library[state_map][..., feature_indices]
    result = np.empty_like(local, dtype=np.complex64)
    sigmas = frequency_spot_sigmas_pixels(
        calibration,
        calibration.frequency_thz[feature_indices],
        config,
    )
    for feature_index, sigma in enumerate(sigmas):
        result[..., feature_index] = (
            gaussian_filter(
                local[..., feature_index].real,
                sigma=float(sigma),
                mode="nearest",
            )
            + 1j
            * gaussian_filter(
                local[..., feature_index].imag,
                sigma=float(sigma),
                mode="nearest",
            )
        )
    return result


def compact_features_from_selected(
    calibration, selected_reflections, feature_indices
):
    transfer = selected_reflections / (
        calibration.air_reference_reflection[feature_indices] + 1e-12
    )
    return np.concatenate(
        (
            np.log(np.abs(transfer) + 1e-12),
            np.cos(np.angle(transfer)),
            np.sin(np.angle(transfer)),
        ),
        axis=-1,
    ).astype(np.float32)


def add_calibrated_spectral_noise(
    calibration,
    selected_reflections,
    feature_indices,
    rng,
    noise_scale=1.0,
):
    selected_reflections = np.asarray(
        selected_reflections, dtype=np.complex128
    )
    incident = calibration.incident_spectrum[feature_indices]
    reflected_field = selected_reflections * incident
    component_std = (
        float(calibration.noise_std)
        * math.sqrt(calibration.original_length / 2.0)
        * float(noise_scale)
    )
    noise = rng.normal(
        0.0, component_std, reflected_field.shape
    ) + 1j * rng.normal(
        0.0, component_std, reflected_field.shape
    )
    return ((reflected_field + noise) / (incident + 1e-12)).astype(
        np.complex64
    )


def ground_truth_spot_score(fields, calibration, config):
    sigma = float(
        frequency_spot_sigmas_pixels(
            calibration,
            np.asarray([calibration.effective_frequency_thz]),
            config,
        )[0]
    )
    spot_mean_gap_mm = gaussian_filter(
        fields["gap_mm"], sigma=sigma, mode="nearest"
    )
    score = 1.0 - np.exp(-spot_mean_gap_mm / 0.15)
    point_label = score >= 0.25
    return score.astype(np.float32), point_label


def _full_spectrum_spot_reflection(
    calibration,
    state_map,
    profile_library,
    x,
    y,
    point_xy,
    config,
):
    xx, yy = np.meshgrid(x, y)
    frequency = calibration.frequency_thz
    low, high = config["optics"]["processing_band_thz"]
    bin_count = int(config["optics"]["spot_frequency_bins"])
    edges = np.linspace(float(low), float(high), bin_count + 1)
    reflection = np.empty_like(frequency, dtype=np.complex128)

    outside = (frequency < float(low)) | (frequency > float(high))
    reference_sigma = float(
        frequency_spot_sigmas_pixels(
            calibration,
            np.asarray([calibration.effective_frequency_thz]),
            config,
        )[0]
        * float(config["field"]["grid_spacing_mm"])
    )

    def weighted_state_histogram(sigma_mm):
        squared_distance = (
            (xx - float(point_xy[0])) ** 2
            + (yy - float(point_xy[1])) ** 2
        )
        weights = np.exp(
            -squared_distance / (2.0 * max(sigma_mm, 1e-6) ** 2)
        )
        weights /= np.sum(weights)
        return np.bincount(
            state_map.ravel(),
            weights=weights.ravel(),
            minlength=profile_library.shape[0],
        )

    outside_histogram = weighted_state_histogram(reference_sigma)
    reflection[outside] = (
        outside_histogram @ profile_library[:, outside]
    )
    for bin_index in range(bin_count):
        if bin_index == bin_count - 1:
            mask = (
                (frequency >= edges[bin_index])
                & (frequency <= edges[bin_index + 1])
            )
        else:
            mask = (
                (frequency >= edges[bin_index])
                & (frequency < edges[bin_index + 1])
            )
        if not np.any(mask):
            continue
        center_frequency = float(
            np.average(
                frequency[mask],
                weights=np.abs(calibration.incident_spectrum[mask]) ** 2
                + 1e-12,
            )
        )
        sigma_mm = float(
            frequency_spot_sigmas_pixels(
                calibration,
                np.asarray([center_frequency]),
                config,
            )[0]
            * float(config["field"]["grid_spacing_mm"])
        )
        histogram = weighted_state_histogram(sigma_mm)
        reflection[mask] = histogram @ profile_library[:, mask]
    return reflection


def waveform_example_points(x, y, rng, count):
    candidates = [
        (x[0], y[0]),
        (x[-1], y[0]),
        (x[-1], y[-1]),
        (x[0], y[-1]),
        ((x[0] + x[-1]) / 2.0, (y[0] + y[-1]) / 2.0),
    ]
    while len(candidates) < count:
        candidates.append(
            (
                float(rng.uniform(x[0], x[-1])),
                float(rng.uniform(y[0], y[-1])),
            )
        )
    return np.asarray(candidates[:count], dtype=np.float64)


def generate_waveform_examples(
    calibration,
    state_map,
    profile_library,
    x,
    y,
    config,
    rng,
):
    count = int(config["dataset"]["waveform_examples_per_scenario"])
    points = waveform_example_points(x, y, rng, count)
    waveforms = []
    features = []
    indices = spectral_feature_indices(
        calibration,
        int(config["dataset"]["spectral_feature_frequencies"]),
        tuple(config["optics"]["processing_band_thz"]),
    )
    for point in points:
        reflection = _full_spectrum_spot_reflection(
            calibration,
            state_map,
            profile_library,
            x,
            y,
            point,
            config,
        )
        waveforms.append(
            reflection_to_waveform(
                calibration, reflection, noise_scale=1.0, rng=rng
            )
        )
        features.append(
            compact_spectral_features(
                calibration, reflection, indices
            )
        )
    return points, np.asarray(waveforms), np.asarray(features)


def balanced_sample_indices(labels, max_count, rng):
    labels = np.asarray(labels, dtype=bool)
    positive = np.flatnonzero(labels)
    negative = np.flatnonzero(~labels)
    per_class = min(len(positive), len(negative), int(max_count) // 2)
    if per_class == 0:
        raise ValueError("Both positive and negative samples are required")
    selected = np.concatenate(
        (
            rng.choice(positive, per_class, replace=False),
            rng.choice(negative, per_class, replace=False),
        )
    )
    rng.shuffle(selected)
    return selected


def fit_logistic_model(
    features,
    labels,
    regularization=0.05,
    maximum_samples=40000,
    random_seed=0,
):
    features = np.asarray(features, dtype=np.float64)
    labels = np.asarray(labels, dtype=np.float64)
    rng = np.random.default_rng(int(random_seed))
    selected = balanced_sample_indices(
        labels.astype(bool), maximum_samples, rng
    )
    x = features[selected]
    y = labels[selected]
    mean = np.mean(x, axis=0)
    scale = np.std(x, axis=0)
    scale[scale < 1e-6] = 1.0
    x = (x - mean) / scale
    feature_count = x.shape[1]

    def objective(parameters):
        coefficients = parameters[:feature_count]
        intercept = parameters[-1]
        logits = x @ coefficients + intercept
        loss = np.mean(
            np.logaddexp(0.0, logits) - y * logits
        )
        penalty = (
            float(regularization)
            * np.sum(coefficients * coefficients)
            / (2.0 * feature_count)
        )
        probabilities = expit(logits)
        error = (probabilities - y) / len(y)
        gradient = np.concatenate(
            (
                x.T @ error
                + float(regularization)
                * coefficients
                / feature_count,
                [np.sum(error)],
            )
        )
        return float(loss + penalty), gradient

    initial = np.zeros(feature_count + 1, dtype=np.float64)
    result = minimize(
        objective,
        initial,
        method="L-BFGS-B",
        jac=True,
        options={"maxiter": 300, "ftol": 1e-10},
    )
    if not result.success:
        raise RuntimeError(f"Logistic fit failed: {result.message}")
    return LogisticModel(
        feature_mean=mean,
        feature_scale=scale,
        coefficients=result.x[:feature_count],
        intercept=float(result.x[-1]),
        regularization=float(regularization),
    )


def roc_auc(labels, scores):
    labels = np.asarray(labels, dtype=bool)
    scores = np.asarray(scores, dtype=np.float64)
    positive_count = int(np.sum(labels))
    negative_count = int(np.sum(~labels))
    if positive_count == 0 or negative_count == 0:
        return float("nan")
    order = np.argsort(scores, kind="mergesort")
    ranks = np.empty(len(scores), dtype=np.float64)
    sorted_scores = scores[order]
    start = 0
    while start < len(scores):
        end = start + 1
        while (
            end < len(scores)
            and sorted_scores[end] == sorted_scores[start]
        ):
            end += 1
        ranks[order[start:end]] = (start + end - 1) / 2.0 + 1.0
        start = end
    rank_sum = float(np.sum(ranks[labels]))
    return (
        rank_sum
        - positive_count * (positive_count + 1) / 2.0
    ) / (positive_count * negative_count)


def binary_metrics(
    labels, probabilities, threshold, include_auc=True
):
    labels = np.asarray(labels, dtype=bool)
    predictions = np.asarray(probabilities) >= float(threshold)
    tp = int(np.sum(predictions & labels))
    tn = int(np.sum(~predictions & ~labels))
    fp = int(np.sum(predictions & ~labels))
    fn = int(np.sum(~predictions & labels))
    return {
        "threshold": float(threshold),
        "accuracy": float((tp + tn) / max(len(labels), 1)),
        "sensitivity": float(tp / max(tp + fn, 1)),
        "specificity": float(tn / max(tn + fp, 1)),
        "precision": float(tp / max(tp + fp, 1)),
        "roc_auc": (
            float(roc_auc(labels, probabilities))
            if include_auc
            else float("nan")
        ),
        "tp": tp,
        "tn": tn,
        "fp": fp,
        "fn": fn,
    }


def choose_binary_threshold(
    labels, probabilities, minimum_specificity=0.95
):
    probabilities = np.asarray(probabilities, dtype=np.float64)
    candidates = np.unique(
        np.concatenate(
            (
                np.linspace(0.01, 0.99, 197),
                np.quantile(probabilities, np.linspace(0.01, 0.99, 99)),
            )
        )
    )
    rows = [
        binary_metrics(
            labels, probabilities, threshold, include_auc=False
        )
        for threshold in candidates
    ]
    feasible = [
        row
        for row in rows
        if row["specificity"] >= float(minimum_specificity)
    ]
    pool = feasible if feasible else rows
    best = max(
        pool,
        key=lambda row: (
            row["sensitivity"],
            row["specificity"],
            row["precision"],
            -abs(row["threshold"] - 0.5),
        ),
    )
    best["roc_auc"] = float(roc_auc(labels, probabilities))
    return float(best["threshold"]), best


def save_json(path, payload):
    path = Path(path)
    path.parent.mkdir(parents=True, exist_ok=True)
    with path.open("w") as handle:
        json.dump(payload, handle, indent=2)


def profiles_as_json(profiles):
    return [asdict(profile) for profile in profiles]
