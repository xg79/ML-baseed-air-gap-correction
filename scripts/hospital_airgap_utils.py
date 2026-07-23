import csv
import os
import re
from pathlib import Path

import numpy as np


BASE_THRESHOLD = -2.0
CLASS_NAMES = [
    "good_contact",
    "left_gap",
    "right_gap",
    "top_gap",
    "bottom_gap",
    "global_gap",
    "uncertain",
    "not_labelable",
]


def safe_scan_id(path, root):
    rel = Path(path).resolve().relative_to(Path(root).resolve())
    stem = rel.with_suffix("").as_posix()
    return re.sub(r"[^A-Za-z0-9_.-]+", "__", stem)


def parse_scan_metadata(path, root):
    path = Path(path)
    rel = path.resolve().relative_to(Path(root).resolve())
    parts = rel.parts
    patient_id = next((part for part in parts if re.fullmatch(r"T\d+", part)), "")
    date_folder = parts[0] if len(parts) > 1 else ""
    lower_name = path.stem.lower()

    if "calibration" in lower_name:
        region_type = "calibration"
    elif "control" in lower_name:
        region_type = "control"
    elif "excised" in lower_name:
        region_type = "excised_ROI"
    elif "roi" in lower_name:
        region_type = "ROI"
    elif "test" in lower_name:
        region_type = "test"
    else:
        region_type = "unknown"

    return {
        "scan_id": safe_scan_id(path, root),
        "date_folder": date_folder,
        "patient_id": patient_id,
        "region_type": region_type,
        "raw_file_path": str(path.resolve()),
        "relative_path": rel.as_posix(),
    }


def is_raw_scan_npz(path, root):
    rel = Path(path).resolve().relative_to(Path(root).resolve())
    parts = rel.parts
    if any(part in {"analysis", "scripts", "__pycache__", "_airgap_review"} for part in parts):
        return False
    if len(parts) >= 2 and parts[:2] == ("data", "hospital_processed"):
        return False
    return True


def discover_npz_files(root):
    root = Path(root).resolve()
    return sorted(path for path in root.rglob("*.npz") if is_raw_scan_npz(path, root))


def load_scan_arrays(path):
    data = np.load(path, allow_pickle=True)
    time = np.asarray(data["time"]) if "time" in data.files else None
    coords = np.asarray(data["coords"]) if "coords" in data.files else None
    ref = None
    if "ref_start" in data.files:
        ref = np.asarray(data["ref_start"])
    elif "ref" in data.files:
        ref = np.asarray(data["ref"])

    wfs = np.asarray(data["wfs"]) if "wfs" in data.files else None
    if wfs is not None and ref is not None:
        ref_len = len(ref)
        if wfs.ndim == 1 and wfs.size % ref_len == 0:
            wfs = wfs.reshape(-1, ref_len)
        elif wfs.ndim == 2:
            if wfs.shape[1] == ref_len:
                pass
            elif wfs.shape[0] == ref_len:
                wfs = wfs.T

    return {
        "time": time,
        "coords": coords,
        "wfs": wfs,
        "ref": ref,
        "keys": list(data.files),
    }


def labelability_reason(arrays):
    coords = arrays["coords"]
    wfs = arrays["wfs"]
    ref = arrays["ref"]
    time = arrays["time"]

    if coords is None:
        return "missing_coords"
    if wfs is None:
        return "missing_wfs"
    if ref is None:
        return "missing_reference"
    if time is None:
        return "missing_time"
    if coords.ndim != 2 or coords.shape[1] < 2:
        return f"bad_coords_shape_{coords.shape}"
    if wfs.ndim != 2:
        return f"bad_wfs_shape_{wfs.shape}"
    if len(coords) != len(wfs):
        return f"coords_wfs_length_mismatch_{len(coords)}_{len(wfs)}"
    if len(ref) != wfs.shape[1]:
        return f"reference_wfs_length_mismatch_{len(ref)}_{wfs.shape[1]}"
    if len(time) != wfs.shape[1]:
        return f"time_wfs_length_mismatch_{len(time)}_{wfs.shape[1]}"
    if len(coords) < 20:
        return "too_few_samples"
    return ""


def segment_zigzag_lines(coords, min_count=20, min_fraction=0.015):
    coords = np.asarray(coords, dtype=np.float64)
    y = coords[:, 1]
    rounded_y = np.rint(y).astype(int)
    levels, counts = np.unique(rounded_y, return_counts=True)
    threshold = max(min_count, int(len(y) * min_fraction))
    candidate_levels = levels[counts >= threshold]

    if len(candidate_levels) == 0:
        line_id = np.zeros(len(coords), dtype=np.int64)
        starts = np.array([0], dtype=np.int64)
        ends = np.array([len(coords) - 1], dtype=np.int64)
        summary = np.array([[0, float(np.nanmedian(y)), 0, len(coords) - 1, len(coords)]], dtype=np.float64)
        return line_id, starts, ends, summary

    distances = np.abs(y[:, None] - candidate_levels[None, :])
    assigned_levels = candidate_levels[np.argmin(distances, axis=1)]
    first_indices = {
        level: int(np.flatnonzero(assigned_levels == level)[0])
        for level in candidate_levels
    }
    ordered_levels = sorted(candidate_levels, key=lambda level: first_indices[level])
    level_to_line = {level: idx for idx, level in enumerate(ordered_levels)}
    line_id = np.array([level_to_line[level] for level in assigned_levels], dtype=np.int64)

    starts = []
    ends = []
    rows = []
    for idx, level in enumerate(ordered_levels):
        sample_indices = np.flatnonzero(line_id == idx)
        start = int(sample_indices[0])
        end = int(sample_indices[-1])
        starts.append(start)
        ends.append(end)
        rows.append([idx, float(level), start, end, len(sample_indices)])

    return (
        line_id,
        np.asarray(starts, dtype=np.int64),
        np.asarray(ends, dtype=np.int64),
        np.asarray(rows, dtype=np.float64),
    )


def compute_waveform_features(wfs, ref, time, freq_low=0.1, freq_up=1.0):
    wfs = np.asarray(wfs, dtype=np.float64)
    ref = np.asarray(ref, dtype=np.float64)
    time = np.asarray(time, dtype=np.float64)
    n_samples, waveform_len = wfs.shape
    half = waveform_len // 2
    eps = 1e-12

    sam_1st = wfs[:, :half]
    sam_2nd = wfs[:, half : half * 2]
    ref_1st = ref[:half]
    ref_2nd = ref[half : half * 2]

    dt = time[1] - time[0]
    freq = np.fft.rfftfreq(half, dt)
    band_mask = (freq > freq_low) & (freq < freq_up)

    sam_1st_fd = np.fft.rfft(sam_1st, n=half, axis=1)
    sam_2nd_fd = np.fft.rfft(sam_2nd, n=half, axis=1)
    ref_1st_fd = np.fft.rfft(ref_1st, n=half)
    ref_2nd_fd = np.fft.rfft(ref_2nd, n=half)

    m_corr_sam = sam_2nd_fd / (sam_1st_fd + eps)
    m_corr_ref = ref_2nd_fd / (ref_1st_fd + eps)
    imp_fd = m_corr_sam / (m_corr_ref + eps)
    imp_limited = imp_fd[:, band_mask]

    amp = np.abs(imp_limited)
    phase = np.angle(imp_limited)
    amp_rmse = np.log(np.sqrt(np.mean((amp - 1.0) ** 2, axis=1)) + eps)
    phase_rmse = np.log(np.sqrt(np.mean(phase**2, axis=1)) + eps)

    air_flags = ~((amp_rmse > BASE_THRESHOLD) & (phase_rmse > BASE_THRESHOLD))
    air_score = np.maximum(BASE_THRESHOLD - amp_rmse, BASE_THRESHOLD - phase_rmse)

    second = sam_2nd
    p2p = np.ptp(second, axis=1)
    peak_amp = np.max(np.abs(second), axis=1)
    peak_idx = np.argmax(np.abs(second), axis=1)
    peak_delay = peak_idx * dt
    energy = np.sum(second**2, axis=1)

    features = np.column_stack(
        [
            p2p,
            peak_amp,
            peak_idx,
            peak_delay,
            energy,
            amp_rmse,
            phase_rmse,
            air_flags.astype(np.float32),
            air_score,
        ]
    ).astype(np.float32)
    feature_names = np.asarray(
        [
            "p2p",
            "peak_amp",
            "peak_idx",
            "peak_delay",
            "energy",
            "amp_rmse",
            "phase_rmse",
            "air_flag",
            "air_score",
        ]
    )

    return {
        "features": features,
        "feature_names": feature_names,
        "amp_rmse": amp_rmse.astype(np.float32),
        "phase_rmse": phase_rmse.astype(np.float32),
        "air_flags": air_flags.astype(bool),
        "air_score": air_score.astype(np.float32),
    }


def dbscan_labels(points, eps, min_samples=2):
    points = np.asarray(points, dtype=np.float64)
    n = len(points)
    labels = np.full(n, -1, dtype=np.int64)
    visited = np.zeros(n, dtype=bool)
    if n == 0:
        return labels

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
        queued = set(int(i) for i in queue)
        while queue:
            neighbor_idx = int(queue.pop())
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


def largest_air_cluster(coords, air_flags):
    coords = np.asarray(coords, dtype=np.float64)
    air_points = coords[np.asarray(air_flags).astype(bool), :2]
    if len(air_points) == 0:
        return None, np.empty((0, 2)), 0

    diffs = np.linalg.norm(np.diff(coords[:, :2], axis=0), axis=1)
    positive_diffs = diffs[diffs > 1e-9]
    spacing = np.median(positive_diffs) if len(positive_diffs) else 0.3
    eps = max(float(spacing) * 3.0, 0.5)
    labels = dbscan_labels(air_points, eps=eps, min_samples=2)
    valid_labels = [label for label in set(labels.tolist()) if label != -1]

    if not valid_labels:
        cluster = air_points
    else:
        clusters = {label: air_points[labels == label] for label in valid_labels}
        cluster = clusters[max(clusters, key=lambda label: len(clusters[label]))]

    centroid = cluster.mean(axis=0) if len(cluster) else None
    return centroid, cluster, len(air_points)


def classify_scan(coords, air_flags, num_lines):
    coords = np.asarray(coords, dtype=np.float64)
    air_flags = np.asarray(air_flags).astype(bool)
    total = len(coords)
    air_ratio = float(np.mean(air_flags)) if total else 0.0
    centroid, cluster, num_air_points = largest_air_cluster(coords, air_flags)
    cluster_size = int(len(cluster))
    cluster_fraction = cluster_size / max(num_air_points, 1)

    reasons = []
    if num_lines < 20:
        reasons.append(f"partial_scan_{num_lines}_lines")

    if centroid is None or air_ratio < 0.02:
        confidence = max(0.0, min(1.0, 1.0 - air_ratio / 0.02))
        return {
            "pseudo_label": "good_contact",
            "air_gap_ratio": air_ratio,
            "centroid_x": "",
            "centroid_y": "",
            "air_gap_cluster_size": cluster_size,
            "num_air_points": int(num_air_points),
            "rule_confidence": confidence,
            "needs_manual_review": bool(num_lines < 20 or air_ratio > 0.01),
            "review_reason": ";".join(reasons) if reasons else "",
        }

    center = np.nanmedian(coords[:, :2], axis=0)
    span = np.nanmax(coords[:, :2], axis=0) - np.nanmin(coords[:, :2], axis=0)
    half_span = np.maximum(span / 2.0, 1e-6)
    normalized = (centroid - center) / half_span
    x_norm, y_norm = float(normalized[0]), float(normalized[1])
    radial = max(abs(x_norm), abs(y_norm))
    axis_gap = abs(abs(x_norm) - abs(y_norm))

    if air_ratio > 0.55 or (air_ratio > 0.20 and radial < 0.30):
        label = "global_gap"
    elif radial < 0.18:
        label = "uncertain"
        reasons.append("centroid_near_center")
    elif axis_gap < 0.08:
        label = "uncertain"
        reasons.append("centroid_near_diagonal")
    elif abs(x_norm) > abs(y_norm):
        label = "left_gap" if x_norm < 0 else "right_gap"
    else:
        label = "bottom_gap" if y_norm < 0 else "top_gap"

    confidence = (
        0.35 * min(1.0, air_ratio / 0.15)
        + 0.35 * min(1.0, radial)
        + 0.30 * min(1.0, cluster_fraction)
    )
    if label == "uncertain":
        confidence = min(confidence, 0.49)
    if confidence < 0.65:
        reasons.append("low_rule_confidence")
    if air_ratio < 0.05:
        reasons.append("borderline_air_ratio")

    return {
        "pseudo_label": label,
        "air_gap_ratio": air_ratio,
        "centroid_x": float(centroid[0]),
        "centroid_y": float(centroid[1]),
        "air_gap_cluster_size": cluster_size,
        "num_air_points": int(num_air_points),
        "rule_confidence": float(max(0.0, min(1.0, confidence))),
        "needs_manual_review": bool(reasons),
        "review_reason": ";".join(dict.fromkeys(reasons)),
    }


def ensure_parent(path):
    Path(path).parent.mkdir(parents=True, exist_ok=True)


def write_csv(path, rows, fieldnames):
    ensure_parent(path)
    with open(path, "w", newline="") as f:
        writer = csv.DictWriter(f, fieldnames=fieldnames)
        writer.writeheader()
        writer.writerows(rows)


def read_csv(path):
    with open(path, newline="") as f:
        return list(csv.DictReader(f))


def truthy(value):
    return str(value).strip().lower() in {"1", "true", "yes", "y"}
