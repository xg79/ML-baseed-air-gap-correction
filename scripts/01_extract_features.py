# scripts/01_extract_features.py

import os
import glob
import numpy as np


BASE_THRESHOLD = -1.5
LABEL_BY_FOLDER = {
    "good": 0,
    "left": 1,
    "right": 2,
    "top": 3,
    "bottom": 4,
    "global": 5,
}


def dbscan_labels(points, eps, min_samples=2):
    """Small NumPy DBSCAN implementation for the few hundred scan points."""

    points = np.asarray(points, dtype=np.float64)
    n = len(points)
    labels = np.full(n, -1, dtype=np.int64)
    visited = np.zeros(n, dtype=bool)
    distances = np.linalg.norm(points[:, None, :] - points[None, :, :], axis=2)
    neighbors = [np.flatnonzero(distances[i] <= eps) for i in range(n)]
    cluster_id = 0

    for point_idx in range(n):
        if visited[point_idx]:
            continue

        visited[point_idx] = True
        point_neighbors = neighbors[point_idx]
        if len(point_neighbors) < min_samples:
            continue

        labels[point_idx] = cluster_id
        queue = list(point_neighbors)
        queued = set(queue)

        while queue:
            neighbor_idx = queue.pop()
            if not visited[neighbor_idx]:
                visited[neighbor_idx] = True
                neighbor_neighbors = neighbors[neighbor_idx]
                if len(neighbor_neighbors) >= min_samples:
                    for candidate in neighbor_neighbors:
                        candidate = int(candidate)
                        if candidate not in queued:
                            queue.append(candidate)
                            queued.add(candidate)

            if labels[neighbor_idx] == -1:
                labels[neighbor_idx] = cluster_id

        cluster_id += 1

    return labels


def process_waveform(raw_waveform, reference, time_axis, freq_low=0.1, freq_up=1.0):
    """
    This follows the same idea as your current processing code:
    split waveform into two halves, compute frequency-domain correction,
    then extract amplitude/phase-based features.
    """

    raw_waveform = np.asarray(raw_waveform)
    reference = np.asarray(reference)
    time_axis = np.asarray(time_axis)

    n = len(raw_waveform)
    half = n // 2

    sam_1st_td = raw_waveform[:half]
    sam_2nd_td = raw_waveform[half:]
    ref_1st_td = reference[:half]
    ref_2nd_td = reference[half:]

    dt = time_axis[1] - time_axis[0]
    freq = np.fft.rfftfreq(half, dt)

    sam_1st_fd = np.fft.rfft(sam_1st_td, half)
    sam_2nd_fd = np.fft.rfft(sam_2nd_td, half)
    ref_1st_fd = np.fft.rfft(ref_1st_td, half)
    ref_2nd_fd = np.fft.rfft(ref_2nd_td, half)

    eps = 1e-12

    m_corr_sam = sam_2nd_fd / (sam_1st_fd + eps)
    m_corr_ref = ref_2nd_fd / (ref_1st_fd + eps)
    imp_fd = m_corr_sam / (m_corr_ref + eps)

    band_mask = (freq > freq_low) & (freq < freq_up)
    imp_limited = imp_fd[band_mask]

    amp = np.abs(imp_limited)
    phase = np.angle(imp_limited)

    amp_rmse = np.log(np.sqrt(np.mean((amp - 1.0) ** 2)) + eps)
    phase_rmse = np.log(np.sqrt(np.mean((phase - 0.0) ** 2)) + eps)

    # Simple time-domain features from the second pulse
    second = sam_2nd_td
    p2p = np.ptp(second)
    peak_amp = np.max(np.abs(second))
    peak_idx = np.argmax(np.abs(second))
    peak_delay = peak_idx * dt
    energy = np.sum(second ** 2)

    # same rule as your current code
    if amp_rmse > BASE_THRESHOLD and phase_rmse > BASE_THRESHOLD:
        air_flag = 0.0
    else:
        air_flag = 1.0

    return {
        "p2p": p2p,
        "peak_amp": peak_amp,
        "peak_delay": peak_delay,
        "energy": energy,
        "amp_rmse": amp_rmse,
        "phase_rmse": phase_rmse,
        "air_flag": air_flag,
    }


def compute_airgap_centroid(coords, air_flags):
    """
    Use DBSCAN to find the largest air-gap cluster.
    This mirrors your current air_gap_checker() idea.
    """

    coords = np.asarray(coords)
    air_flags = np.asarray(air_flags)

    air_points = coords[air_flags > 0.5]

    if len(air_points) == 0:
        return None, None

    diffs = np.linalg.norm(np.diff(coords, axis=0), axis=1)
    spacing = np.median(diffs)
    eps = spacing * 3.0

    labels = dbscan_labels(air_points, eps=eps, min_samples=2)

    valid_labels = [lab for lab in set(labels) if lab != -1]

    if not valid_labels:
        centroid = air_points.mean(axis=0)
        return centroid, air_points

    clusters = {lab: air_points[labels == lab] for lab in valid_labels}
    largest_label = max(clusters, key=lambda lab: len(clusters[lab]))
    largest_cluster = clusters[largest_label]

    centroid = largest_cluster.mean(axis=0)
    return centroid, largest_cluster


def centroid_to_class(centroid, air_ratio, dead_zone=1.5):
    """
    Convert air-gap centroid into a class label.

    0 = no air gap
    1 = left
    2 = right
    3 = top
    4 = bottom
    5 = global / corner / unclear
    """

    if centroid is None or air_ratio < 0.02:
        return 0

    x, y = centroid

    # If centroid is near centre but many air points exist,
    # treat it as global/unclear.
    if abs(x) < dead_zone and abs(y) < dead_zone:
        return 5

    if abs(x) > abs(y):
        if x < 0:
            return 1
        else:
            return 2
    else:
        if y > 0:
            return 3
        else:
            return 4


def extract_scan_features(npz_path):
    data = np.load(npz_path, allow_pickle=True)

    coords = data["coords"]          # shape: N x 2
    wfs = data["wfs"]                # shape: N x waveform_length
    ref = data["ref_start"]          # shape: waveform_length
    time_axis = data["time"]         # shape: waveform_length / 2 or waveform_length

    features = []
    air_flags = []

    for i in range(len(wfs)):
        f = process_waveform(wfs[i], ref, time_axis)

        x, y = coords[i]

        row = [
            x,
            y,
            f["p2p"],
            f["peak_amp"],
            f["peak_delay"],
            f["energy"],
            f["amp_rmse"],
            f["phase_rmse"],
            f["air_flag"],
        ]

        features.append(row)
        air_flags.append(f["air_flag"])

    features = np.asarray(features, dtype=np.float32)
    air_flags = np.asarray(air_flags, dtype=np.float32)

    centroid, largest_cluster = compute_airgap_centroid(coords, air_flags)
    air_ratio = float(np.mean(air_flags))

    inferred_label = centroid_to_class(centroid, air_ratio)
    folder_name = os.path.basename(os.path.dirname(npz_path))
    if folder_name not in LABEL_BY_FOLDER:
        raise ValueError(f"Unknown class folder for {npz_path}: {folder_name}")
    label = LABEL_BY_FOLDER[folder_name]

    if centroid is None:
        centroid_array = np.array([0.0, 0.0], dtype=np.float32)
        has_airgap = 0
    else:
        centroid_array = np.asarray(centroid, dtype=np.float32)
        has_airgap = 1

    return {
        "features": features,
        "coords": coords.astype(np.float32),
        "air_flags": air_flags,
        "centroid": centroid_array,
        "has_airgap": has_airgap,
        "label": label,
        "inferred_label": inferred_label,
        "air_ratio": air_ratio,
    }


def main():
    raw_root = "data/raw"
    out_root = "data/processed/features"
    os.makedirs(out_root, exist_ok=True)

    npz_files = glob.glob(os.path.join(raw_root, "**", "*.npz"), recursive=True)

    print(f"Found {len(npz_files)} raw scans.")

    for path in npz_files:
        result = extract_scan_features(path)

        name = os.path.splitext(os.path.basename(path))[0]
        out_path = os.path.join(out_root, name + "_features.npz")

        np.savez(
            out_path,
            features=result["features"],
            coords=result["coords"],
            air_flags=result["air_flags"],
            centroid=result["centroid"],
            has_airgap=result["has_airgap"],
            label=result["label"],
            inferred_label=result["inferred_label"],
            air_ratio=result["air_ratio"],
            source_file=path,
        )

        print(
            f"Saved: {out_path}, label={result['label']}, "
            f"inferred={result['inferred_label']}, centroid={result['centroid']}"
        )


if __name__ == "__main__":
    main()
