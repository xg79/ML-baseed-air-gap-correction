"""Force-contact extraction and non-zero-mean prefix GP helpers.

This module is intentionally isolated from the deployed air-gap client.  It is
used for retrospective table_scan2 replay before any live integration.
"""

from __future__ import annotations

from dataclasses import asdict, dataclass
from pathlib import Path
from typing import Callable

import numpy as np
from rosbags.highlevel import AnyReader
from scipy.linalg import solve_triangular


MeanFunction = Callable[[np.ndarray], np.ndarray]


@dataclass(frozen=True)
class ForceTrace:
    bag_path: Path
    topic: str
    frame_id: str
    time_s: np.ndarray
    force_xyz: np.ndarray


@dataclass(frozen=True)
class ContactTransient:
    contact_onset_index: int
    contact_onset_time_s: float
    z_overshoot_index: int
    z_overshoot_time_s: float
    baseline_force_xyz: tuple[float, float, float]
    settled_force_xyz: tuple[float, float, float]
    delta_force_sensor_xyz: tuple[float, float, float]
    delta_force_image_xy: tuple[float, float]
    contact_direction_image_xy: tuple[float, float]
    gap_direction_image_xy: tuple[float, float]
    xy_jump_magnitude: float
    xy_baseline_noise_scale: float
    xy_jump_snr: float
    settled_direction_concentration: float
    z_derivative_robust_score: float
    sample_period_s: float
    detection_method: str

    def serializable(self) -> dict:
        return asdict(self)


@dataclass(frozen=True)
class DirectionalFeatureMean:
    """A deterministic feature mean that decreases toward the gap side."""

    global_mean: float
    contact_to_gap_slope: float
    gap_direction_image_xy: tuple[float, float]
    bounds: tuple[float, float, float, float]
    strength: float = 1.0
    profile_power: float = 1.0

    def relative_gap_probability(self, coordinates: np.ndarray) -> np.ndarray:
        return directional_probability(
            coordinates,
            self.gap_direction_image_xy,
            self.bounds,
            self.profile_power,
        )

    def __call__(self, coordinates: np.ndarray) -> np.ndarray:
        relative = self.relative_gap_probability(coordinates)
        return self.global_mean + (
            self.strength
            * self.contact_to_gap_slope
            * (relative - 0.5)
        )

    def serializable(self) -> dict:
        return asdict(self)


@dataclass(frozen=True)
class PrefixGPGeometry:
    projected: np.ndarray
    cumulative_projected_square: np.ndarray
    lower: np.ndarray
    route_point_count: int
    signal_variance: float
    noise_variance: float
    parameters: dict


@dataclass(frozen=True)
class PrefixGPTargets:
    cumulative_projected_targets: np.ndarray
    query_prior_mean: np.ndarray
    target_std: float


@dataclass(frozen=True)
class PrefixPosterior:
    mean: np.ndarray
    latent_std: np.ndarray
    predictive_std: np.ndarray


def read_force_bag(
    bag_path: Path,
    topic: str = "/force_xyz/biased",
) -> ForceTrace:
    """Read one Vector3Stamped topic and remove duplicate record timestamps."""

    bag_path = Path(bag_path).resolve()
    timestamps = []
    vectors = []
    frame_ids = set()
    with AnyReader([bag_path]) as reader:
        connections = [
            connection
            for connection in reader.connections
            if connection.topic == topic
        ]
        if not connections:
            available = sorted({item.topic for item in reader.connections})
            raise ValueError(
                f"{bag_path.name} has no {topic}; available topics: {available}"
            )
        for connection, timestamp, raw in reader.messages(
            connections=connections
        ):
            message = reader.deserialize(raw, connection.msgtype)
            # Vector3Stamped (replay bags, `/force_xyz/biased`) exposes the
            # force directly as `.vector`; WrenchStamped (live-topic bags,
            # e.g. `/cartesian_wrench_tool_biased`) nests it as `.wrench.force`.
            force = message.wrench.force if hasattr(message, "wrench") else message.vector
            timestamps.append(int(timestamp))
            vectors.append([force.x, force.y, force.z])
            frame_ids.add(str(message.header.frame_id))

    timestamp_ns = np.asarray(timestamps, dtype=np.int64)
    forces = np.asarray(vectors, dtype=np.float64)
    keep = np.r_[True, np.diff(timestamp_ns) > 0]
    timestamp_ns = timestamp_ns[keep]
    forces = forces[keep]
    if len(timestamp_ns) < 20:
        raise ValueError(f"{bag_path.name} contains too few force samples")
    time_s = (timestamp_ns - timestamp_ns[0]).astype(np.float64) * 1e-9
    return ForceTrace(
        bag_path=bag_path,
        topic=topic,
        frame_id=";".join(sorted(frame_ids)),
        time_s=time_s,
        force_xyz=forces,
    )


def moving_average(values: np.ndarray, sample_count: int) -> np.ndarray:
    values = np.asarray(values, dtype=np.float64)
    count = max(1, int(sample_count))
    if count % 2 == 0:
        count += 1
    count = min(count, len(values) - (1 if len(values) % 2 == 0 else 0))
    if count <= 1:
        return values.copy()
    pad = count // 2
    kernel = np.ones(count, dtype=np.float64) / count
    return np.convolve(np.pad(values, pad, mode="edge"), kernel, mode="valid")


def robust_z_score(values: np.ndarray, index: int) -> float:
    values = np.asarray(values, dtype=np.float64)
    center = float(np.median(values))
    mad = float(np.median(np.abs(values - center)))
    scale = max(1.4826 * mad, 1e-12)
    return abs(float(values[index]) - center) / scale


def detect_contact_transient(
    trace: ForceTrace,
    *,
    smoothing_window_s: float = 0.07,
    search_start_guard_s: float = 0.30,
    search_end_guard_s: float = 0.70,
    baseline_start_before_onset_s: float = 0.25,
    baseline_end_before_onset_s: float = 0.05,
    overshoot_search_s: float = 0.60,
    settled_start_after_overshoot_s: float = 0.15,
    settled_end_after_overshoot_s: float = 0.35,
    z_contact_polarity: int = -1,
    sensor_to_image_xy: np.ndarray | None = None,
) -> ContactTransient:
    """Extract the contact transient and infer the opposite-side gap vector.

    The current bags use negative Fz for contact.  The onset is the strongest
    smoothed negative Fz derivative, and the overshoot is the following Fz
    minimum.  The persistent XY change is measured after the PID overshoot has
    begun to recover, avoiding the approach acceleration impulse.
    """

    time_s = np.asarray(trace.time_s, dtype=np.float64)
    forces = np.asarray(trace.force_xyz, dtype=np.float64)
    sample_period = float(np.median(np.diff(time_s)))
    smooth_count = max(1, int(round(smoothing_window_s / sample_period)))
    smooth_z = moving_average(forces[:, 2], smooth_count)
    derivative = np.gradient(smooth_z, time_s)

    search = (time_s >= time_s[0] + search_start_guard_s) & (
        time_s <= time_s[-1] - search_end_guard_s
    )
    search &= time_s >= time_s[0] + baseline_start_before_onset_s
    candidates = np.flatnonzero(search)
    if len(candidates) == 0:
        raise ValueError("force trace has no usable contact-search interval")
    if z_contact_polarity < 0:
        onset_index = int(candidates[np.argmin(derivative[candidates])])
    elif z_contact_polarity > 0:
        onset_index = int(candidates[np.argmax(derivative[candidates])])
    else:
        center = float(np.median(derivative[candidates]))
        onset_index = int(
            candidates[np.argmax(np.abs(derivative[candidates] - center))]
        )

    onset_time = float(time_s[onset_index])
    overshoot_window = np.flatnonzero(
        (time_s >= onset_time)
        & (time_s <= onset_time + overshoot_search_s)
    )
    if len(overshoot_window) < 2:
        raise ValueError("contact onset has no following Fz overshoot window")
    if z_contact_polarity < 0:
        overshoot_index = int(
            overshoot_window[np.argmin(smooth_z[overshoot_window])]
        )
    else:
        overshoot_index = int(
            overshoot_window[np.argmax(smooth_z[overshoot_window])]
        )
    overshoot_time = float(time_s[overshoot_index])

    baseline_mask = (
        time_s >= onset_time - baseline_start_before_onset_s
    ) & (time_s < onset_time - baseline_end_before_onset_s)
    settled_mask = (
        time_s >= overshoot_time + settled_start_after_overshoot_s
    ) & (time_s <= overshoot_time + settled_end_after_overshoot_s)
    if np.sum(baseline_mask) < 3 or np.sum(settled_mask) < 3:
        raise ValueError("contact event lacks baseline or settled samples")
    baseline = np.median(forces[baseline_mask], axis=0)
    settled = np.median(forces[settled_mask], axis=0)
    delta = settled - baseline

    transform = (
        np.asarray([[1.0, 0.0], [0.0, -1.0]], dtype=np.float64)
        if sensor_to_image_xy is None
        else np.asarray(sensor_to_image_xy, dtype=np.float64)
    )
    if transform.shape != (2, 2) or abs(float(np.linalg.det(transform))) < 1e-9:
        raise ValueError("sensor_to_image_xy must be an invertible 2x2 matrix")
    delta_image_xy = transform @ delta[:2]
    magnitude = float(np.linalg.norm(delta_image_xy))
    if magnitude < 1e-9:
        raise ValueError("contact XY change is too small to define a direction")
    contact_direction = delta_image_xy / magnitude
    gap_direction = -contact_direction

    baseline_xy = forces[baseline_mask, :2]
    baseline_center = np.median(baseline_xy, axis=0)
    baseline_axis_scale = 1.4826 * np.median(
        np.abs(baseline_xy - baseline_center), axis=0
    )
    baseline_noise = float(np.linalg.norm(transform @ baseline_axis_scale))
    xy_jump_snr = magnitude / max(baseline_noise, 1e-12)
    settled_delta_image = (
        transform @ (forces[settled_mask, :2] - baseline[:2]).T
    ).T
    settled_magnitude = np.linalg.norm(settled_delta_image, axis=1)
    reliable = settled_magnitude > max(baseline_noise, 1e-12)
    if np.any(reliable):
        settled_unit = (
            settled_delta_image[reliable]
            / settled_magnitude[reliable, None]
        )
        direction_concentration = float(np.linalg.norm(np.mean(settled_unit, axis=0)))
    else:
        direction_concentration = 0.0

    return ContactTransient(
        contact_onset_index=onset_index,
        contact_onset_time_s=onset_time,
        z_overshoot_index=overshoot_index,
        z_overshoot_time_s=overshoot_time,
        baseline_force_xyz=tuple(float(value) for value in baseline),
        settled_force_xyz=tuple(float(value) for value in settled),
        delta_force_sensor_xyz=tuple(float(value) for value in delta),
        delta_force_image_xy=tuple(float(value) for value in delta_image_xy),
        contact_direction_image_xy=tuple(
            float(value) for value in contact_direction
        ),
        gap_direction_image_xy=tuple(float(value) for value in gap_direction),
        xy_jump_magnitude=magnitude,
        xy_baseline_noise_scale=baseline_noise,
        xy_jump_snr=xy_jump_snr,
        settled_direction_concentration=direction_concentration,
        z_derivative_robust_score=robust_z_score(
            derivative[candidates],
            int(np.where(candidates == onset_index)[0][0]),
        ),
        sample_period_s=sample_period,
        detection_method=(
            "strongest_smoothed_fz_slope_then_settled_xy_after_overshoot"
        ),
    )


def directional_probability(
    coordinates: np.ndarray,
    direction_xy: tuple[float, float] | np.ndarray,
    bounds: tuple[float, float, float, float],
    profile_power: float = 1.0,
) -> np.ndarray:
    points = np.asarray(coordinates, dtype=np.float64)
    direction = np.asarray(direction_xy, dtype=np.float64)
    if points.ndim != 2 or points.shape[1] != 2:
        raise ValueError("coordinates must have shape (N, 2)")
    magnitude = float(np.linalg.norm(direction))
    if magnitude < 1e-9:
        raise ValueError("direction cannot be zero")
    if profile_power <= 0.0:
        raise ValueError("profile_power must be positive")
    direction = direction / magnitude
    xmin, xmax, ymin, ymax = bounds
    corners = np.asarray(
        [[xmin, ymin], [xmin, ymax], [xmax, ymin], [xmax, ymax]],
        dtype=np.float64,
    )
    projections = corners @ direction
    minimum = float(np.min(projections))
    span = float(np.ptp(projections))
    if span < 1e-9:
        raise ValueError("bounds have zero projection span")
    relative = np.clip((points @ direction - minimum) / span, 0.0, 1.0)
    return relative**float(profile_power)


def coordinate_normalization(coordinates: np.ndarray) -> tuple[np.ndarray, np.ndarray]:
    coordinates = np.asarray(coordinates, dtype=np.float64)
    minimum = np.min(coordinates, axis=0)
    span = np.ptp(coordinates, axis=0)
    span[span < 1e-9] = 1.0
    return minimum, span


def matern52_kernel(
    left: np.ndarray,
    right: np.ndarray,
    lengthscale_x: float,
    lengthscale_y: float,
    signal_variance: float,
) -> np.ndarray:
    dx = (left[:, None, 0] - right[None, :, 0]) / lengthscale_x
    dy = (left[:, None, 1] - right[None, :, 1]) / lengthscale_y
    distance = np.sqrt(dx * dx + dy * dy)
    z = np.sqrt(5.0) * distance
    return signal_variance * (1.0 + z + z * z / 3.0) * np.exp(-z)


def prepare_prefix_geometry(
    route_coordinates: np.ndarray,
    query_coordinates: np.ndarray,
    parameters: dict,
) -> PrefixGPGeometry:
    route_coordinates = np.asarray(route_coordinates, dtype=np.float64)
    query_coordinates = np.asarray(query_coordinates, dtype=np.float64)
    minimum, span = coordinate_normalization(
        np.vstack([route_coordinates, query_coordinates])
    )
    route = (route_coordinates - minimum) / span
    query = (query_coordinates - minimum) / span
    lengthscale_x = float(parameters["lengthscale_x"])
    lengthscale_y = float(parameters["lengthscale_y"])
    signal_std = float(parameters["signal_std"])
    noise_std = float(parameters["noise_std"])
    signal_variance = signal_std**2
    kernel = matern52_kernel(
        route,
        route,
        lengthscale_x,
        lengthscale_y,
        signal_variance,
    )
    kernel.flat[:: len(route) + 1] += noise_std**2 + 1e-6
    lower = np.linalg.cholesky(kernel)
    train_query = matern52_kernel(
        route,
        query,
        lengthscale_x,
        lengthscale_y,
        signal_variance,
    )
    projected = solve_triangular(
        lower, train_query, lower=True, check_finite=False
    )
    return PrefixGPGeometry(
        projected=projected,
        cumulative_projected_square=np.cumsum(
            projected * projected, axis=0
        ),
        lower=lower,
        route_point_count=len(route),
        signal_variance=signal_variance,
        noise_variance=noise_std**2,
        parameters={
            "lengthscale_x": lengthscale_x,
            "lengthscale_y": lengthscale_y,
            "signal_std": signal_std,
            "noise_std": noise_std,
            "coordinate_minimum": minimum.tolist(),
            "coordinate_span": span.tolist(),
        },
    )


def prepare_prefix_targets(
    geometry: PrefixGPGeometry,
    route_coordinates: np.ndarray,
    route_values: np.ndarray,
    query_coordinates: np.ndarray,
    mean_function: MeanFunction,
    target_std: float,
) -> PrefixGPTargets:
    route_values = np.asarray(route_values, dtype=np.float64)
    target_std = float(target_std)
    if target_std <= 0.0:
        raise ValueError("target_std must be positive")
    route_prior = np.asarray(mean_function(route_coordinates), dtype=np.float64)
    query_prior = np.asarray(mean_function(query_coordinates), dtype=np.float64)
    if route_prior.shape != route_values.shape:
        raise ValueError("route mean has the wrong shape")
    normalized_residual = (route_values - route_prior) / target_std
    solved = solve_triangular(
        geometry.lower,
        normalized_residual,
        lower=True,
        check_finite=False,
    )
    return PrefixGPTargets(
        cumulative_projected_targets=np.cumsum(
            geometry.projected * solved[:, None], axis=0
        ),
        query_prior_mean=query_prior,
        target_std=target_std,
    )


def predict_prefix(
    geometry: PrefixGPGeometry,
    targets: PrefixGPTargets,
    prefix_count: int,
) -> PrefixPosterior:
    count = int(prefix_count)
    if not 1 <= count <= geometry.route_point_count:
        raise ValueError("prefix_count lies outside the route")
    index = count - 1
    mean = targets.query_prior_mean + targets.target_std * (
        targets.cumulative_projected_targets[index]
    )
    latent_variance = np.maximum(
        geometry.signal_variance
        - geometry.cumulative_projected_square[index],
        0.0,
    )
    latent_std = targets.target_std * np.sqrt(latent_variance)
    predictive_std = targets.target_std * np.sqrt(
        latent_variance + geometry.noise_variance
    )
    return PrefixPosterior(
        mean=mean,
        latent_std=latent_std,
        predictive_std=predictive_std,
    )
