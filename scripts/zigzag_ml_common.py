"""Shared data preparation for eight-line THz air-gap evaluation."""

import glob
import re
from pathlib import Path

import numpy as np


CLASS_NAMES = np.asarray(
    ["left", "right", "top", "bottom", "good_contact", "global"]
)


def parse_label(label):
    label = str(label).strip().lower()
    match = re.search(r"(\d+)$", label)
    if not match:
        raise ValueError("Label must end in a repetition number: {}".format(label))
    repetition = int(match.group(1))
    class_name = label[: match.start()].strip().replace(" ", "_")
    if class_name not in CLASS_NAMES:
        raise ValueError("Unknown class label: {}".format(class_name))
    return class_name, repetition


def extract_point_feature_maps(waveforms, reference, time_axis, coords):
    """Convert each waveform into compact time/frequency-domain features.

    This preserves the previous project's physical idea: compare the corrected
    second/first THz pulse transfer function with the air reference in the
    0.1-1.0 THz band.
    """
    waveforms = np.asarray(waveforms, dtype=np.float64)
    reference = np.asarray(reference, dtype=np.float64)
    time_axis = np.asarray(time_axis, dtype=np.float64)
    coords = np.asarray(coords, dtype=np.float64)
    if waveforms.ndim != 3:
        raise ValueError("Expected line waveforms with shape lines x points x time")
    if reference.shape != (waveforms.shape[-1],):
        raise ValueError("Reference length does not match waveform length")
    if coords.shape != waveforms.shape[:2] + (2,):
        raise ValueError("Coordinate shape does not match waveform grid")

    half = waveforms.shape[-1] // 2
    sample_1 = waveforms[..., :half]
    sample_2 = waveforms[..., half : 2 * half]
    ref_1 = reference[:half]
    ref_2 = reference[half : 2 * half]
    dt = float(time_axis[1] - time_axis[0])
    frequencies = np.fft.rfftfreq(half, dt)
    band = (frequencies > 0.1) & (frequencies < 1.0)
    if not np.any(band):
        raise ValueError("The time axis does not contain the 0.1-1.0 THz band")

    eps = 1e-8
    sample_ratio = np.fft.rfft(sample_2, axis=-1) / (
        np.fft.rfft(sample_1, axis=-1) + eps
    )
    reference_ratio = np.fft.rfft(ref_2) / (np.fft.rfft(ref_1) + eps)
    impulse = (sample_ratio / (reference_ratio + eps))[..., band]
    amplitude = np.abs(impulse)
    phase = np.angle(impulse)

    peak_index = np.argmax(np.abs(sample_2), axis=-1)
    amp_rmse = np.log(
        np.sqrt(np.mean(np.square(amplitude - 1.0), axis=-1)) + eps
    )
    phase_rmse = np.log(
        np.sqrt(np.mean(np.square(phase), axis=-1)) + eps
    )
    air_flag = ((amp_rmse <= -1.5) | (phase_rmse <= -1.5)).astype(float)

    # Match the previous square-scan project feature definition exactly.
    feature_maps = np.stack(
        [
            coords[..., 0],
            coords[..., 1],
            np.ptp(sample_2, axis=-1),
            np.max(np.abs(sample_2), axis=-1),
            peak_index * dt,
            np.sum(np.square(sample_2), axis=-1),
            amp_rmse,
            phase_rmse,
            air_flag,
        ],
        axis=-1,
    )
    return feature_maps.astype(np.float32)


def build_feature_cache(data_dir, output_path):
    data_dir = Path(data_dir).expanduser().resolve()
    output_path = Path(output_path).expanduser().resolve()
    files = sorted(glob.glob(str(data_dir / "scan_*.npz")))
    if not files:
        raise ValueError("No scan_*.npz files found in {}".format(data_dir))

    maps = []
    labels = []
    repetitions = []
    names = []
    scan_indices = []
    captured_at = []
    raw_samples_per_line = []
    max_raw_spacing = []
    reference_hashes = []

    for file_name in files:
        with np.load(file_name, allow_pickle=False) as data:
            class_name, repetition = parse_label(data["label"].item())
            feature_maps = extract_point_feature_maps(
                data["grid_wfs"],
                data["ref_start"],
                data["time"],
                data["grid_stage_coords"],
            )
            maps.append(feature_maps)
            labels.append(int(np.flatnonzero(CLASS_NAMES == class_name)[0]))
            repetitions.append(repetition)
            names.append(data["label"].item())
            scan_indices.append(int(data["scan_index"]))
            captured_at.append(data["captured_at"].item())
            raw_samples_per_line.append(data["raw_samples_per_line"])
            max_raw_spacing.append(data["line_max_raw_spacing_mm"])
            reference_hashes.append(hash(data["ref_start"].tobytes()))

    maps = np.stack(maps)
    labels = np.asarray(labels, dtype=np.int64)
    repetitions = np.asarray(repetitions, dtype=np.int64)
    if maps.shape[1:3] != (8, 80):
        raise ValueError("Expected 8 x 80 scan maps, found {}".format(maps.shape))

    output_path.parent.mkdir(parents=True, exist_ok=True)
    np.savez_compressed(
        output_path,
        feature_maps=maps,
        labels=labels,
        repetitions=repetitions,
        class_names=CLASS_NAMES,
        sample_names=np.asarray(names),
        source_files=np.asarray(files),
        scan_indices=np.asarray(scan_indices),
        captured_at=np.asarray(captured_at),
        raw_samples_per_line=np.stack(raw_samples_per_line),
        max_raw_spacing_mm=np.stack(max_raw_spacing),
        reference_hashes=np.asarray(reference_hashes),
        point_feature_names=np.asarray(
            [
                "x",
                "y",
                "p2p",
                "peak_amp",
                "peak_delay",
                "energy",
                "amp_rmse",
                "phase_rmse",
                "air_flag",
            ]
        ),
    )
    return output_path


def load_feature_cache(path):
    with np.load(str(path), allow_pickle=False) as data:
        return {key: np.asarray(data[key]) for key in data.files}


def make_classical_vectors(feature_maps, prefix_lines, x_bins=10):
    observed = np.asarray(feature_maps)[:, :prefix_lines]
    samples, lines, points, channels = observed.shape
    if points % x_bins:
        raise ValueError("Number of points must be divisible by x_bins")
    binned = observed.reshape(
        samples, lines, x_bins, points // x_bins, channels
    ).mean(axis=3)
    summary = np.concatenate(
        [
            observed.mean(axis=(1, 2)),
            observed.std(axis=(1, 2)),
            np.quantile(observed, 0.1, axis=(1, 2)),
            np.quantile(observed, 0.9, axis=(1, 2)),
        ],
        axis=1,
    )
    return np.concatenate([binned.reshape(samples, -1), summary], axis=1)


def softmax(logits):
    logits = np.asarray(logits, dtype=np.float64)
    shifted = logits - logits.max(axis=1, keepdims=True)
    values = np.exp(shifted)
    return values / values.sum(axis=1, keepdims=True)
