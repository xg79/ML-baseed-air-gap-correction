#!/usr/bin/env python3
"""Extract simple per-waveform features from a raw THz scan."""

import argparse
import json
from datetime import datetime
from pathlib import Path

import numpy as np


FEATURE_NAMES = np.asarray(
    [
        "peak_to_peak",
        "max_absolute",
        "signal_energy",
        "main_peak_index",
        "dominant_fft_amplitude",
    ]
)


def orient_waveforms(waveforms, num_coords):
    """Return waveforms in N x T form using the coordinate count."""
    waveforms = np.asarray(waveforms)
    if waveforms.ndim != 2:
        raise ValueError(
            "wfs must be a 2-D array, but its shape is {}".format(waveforms.shape)
        )

    if waveforms.shape[0] == num_coords:
        return waveforms, "N_x_T"
    if waveforms.shape[1] == num_coords:
        return waveforms.T, "T_x_N"
    raise ValueError(
        "Cannot match wfs shape {} to {} coordinates".format(
            waveforms.shape, num_coords
        )
    )


def extract_features(waveforms):
    """Calculate one row of readable signal features per waveform."""
    waveforms = np.asarray(waveforms, dtype=float)
    if waveforms.ndim != 2 or waveforms.shape[1] == 0:
        raise ValueError("waveforms must have shape N x T with T greater than zero")
    if not np.all(np.isfinite(waveforms)):
        raise ValueError("waveforms contain NaN or infinite values")

    peak_to_peak = np.ptp(waveforms, axis=1)
    max_absolute = np.max(np.abs(waveforms), axis=1)
    signal_energy = np.sum(np.square(waveforms), axis=1)
    main_peak_index = np.argmax(np.abs(waveforms), axis=1).astype(float)

    # Remove the mean so the DC component does not dominate this feature.
    centered = waveforms - np.mean(waveforms, axis=1, keepdims=True)
    spectrum = np.abs(np.fft.rfft(centered, axis=1))
    if spectrum.shape[1] > 1:
        dominant_fft_amplitude = np.max(spectrum[:, 1:], axis=1) / waveforms.shape[1]
    else:
        dominant_fft_amplitude = np.zeros(waveforms.shape[0], dtype=float)

    return np.column_stack(
        (
            peak_to_peak,
            max_absolute,
            signal_energy,
            main_peak_index,
            dominant_fft_amplitude,
        )
    )


def find_airgap_labels(raw_data, num_samples):
    """Preserve an existing label array without inventing new labels."""
    for key in ("airgap_labels", "labels", "confidence_array"):
        if key not in raw_data.files:
            continue
        labels = np.asarray(raw_data[key]).reshape(-1)
        if labels.size == num_samples:
            return labels, key
    return None, None


def process_scan(input_path, output_path):
    input_path = Path(input_path).expanduser().resolve()
    output_path = Path(output_path).expanduser().resolve()
    if input_path == output_path:
        raise ValueError("Output must differ from input; raw scans are never overwritten")

    with np.load(str(input_path), allow_pickle=False) as raw:
        missing = [key for key in ("coords", "wfs") if key not in raw.files]
        if missing:
            raise ValueError("Input is missing required arrays: {}".format(missing))

        coords = np.asarray(raw["coords"], dtype=float)
        if coords.ndim != 2 or coords.shape[1] != 2:
            raise ValueError("coords must have shape N x 2")

        original_wfs_shape = tuple(raw["wfs"].shape)
        waveforms, orientation = orient_waveforms(raw["wfs"], coords.shape[0])
        features = extract_features(waveforms)
        labels, label_source = find_airgap_labels(raw, coords.shape[0])
        has_reference = "ref_start" in raw.files

    metadata = {
        "source_file": str(input_path),
        "created_at": datetime.now().astimezone().isoformat(),
        "num_samples": int(coords.shape[0]),
        "waveform_length": int(waveforms.shape[1]),
        "original_wfs_shape": list(original_wfs_shape),
        "detected_wfs_orientation": orientation,
        "reference_available": has_reference,
        "label_source": label_source,
        "signal_energy_definition": "sum(waveform ** 2)",
        "dominant_fft_amplitude_definition": (
            "maximum non-DC magnitude of mean-centred rFFT divided by waveform length"
        ),
    }

    output_path.parent.mkdir(parents=True, exist_ok=True)
    arrays = {
        "coords": coords,
        "features": features,
        "feature_names": FEATURE_NAMES,
        "metadata": np.asarray(json.dumps(metadata, sort_keys=True)),
    }
    if labels is not None:
        arrays["airgap_labels"] = labels
    np.savez(str(output_path), **arrays)
    return metadata


def _build_parser():
    parser = argparse.ArgumentParser(
        description="Extract simple features from a raw THz .npz scan."
    )
    parser.add_argument("--input", required=True, type=Path)
    parser.add_argument("--output", required=True, type=Path)
    return parser


def main(argv=None):
    args = _build_parser().parse_args(argv)
    try:
        metadata = process_scan(args.input, args.output)
    except (OSError, ValueError, KeyError) as exc:
        print("Feature extraction failed: {}".format(exc))
        return 1

    print(
        "Saved {} samples and {} features to {}".format(
            metadata["num_samples"], len(FEATURE_NAMES), args.output
        )
    )
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
