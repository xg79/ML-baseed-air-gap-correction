"""Fixed-scale amplitude/phase GPs and live directional force prior.

The module contains no stage movement code.  It can therefore be tested
without ROS or the physical THz system.
"""

from __future__ import annotations

import json
import math
import threading
import time
from collections import deque
from dataclasses import asdict, dataclass
from pathlib import Path
from typing import Callable, Dict, Optional, Tuple

import numpy as np


LIVE_CLIENT_MODEL_API_VERSION = 2
MeanFunction = Callable[[np.ndarray], np.ndarray]
FEATURES = ("amplitude_error_log", "phase_error_log")


class ModelError(RuntimeError):
    pass


@dataclass(frozen=True)
class FeatureKernel:
    name: str
    lengthscale_x: float
    lengthscale_y: float
    signal_std: float
    noise_std: float
    target_mean: float
    target_std: float
    beta: float
    force_directional_slope: float


@dataclass(frozen=True)
class AmplitudePhaseModelConfig:
    artifact_path: Path
    artifact_name: str
    frequency_low_thz: float
    frequency_high_thz: float
    epsilon: float
    amplitude: FeatureKernel
    phase: FeatureKernel
    jitter: float
    max_observations: int
    base_threshold: float
    minimum_gap_area_fraction: float
    minimum_observed_air_points: int
    global_gap_area_fraction: float
    center_tolerance: float
    uncertainty_stop_threshold: float
    stop_minimum_distance_mm: float
    stop_stable_updates: int
    monitor_update_distance_mm: float
    route_pitch_mm: float
    spot_size_mm: float
    prior_strength: float
    prior_profile_power: float

    @classmethod
    def load(cls, path: Path) -> "AmplitudePhaseModelConfig":
        path = Path(path).expanduser().resolve()
        with path.open() as stream:
            artifact = json.load(stream)
        if artifact.get("artifact_type") != "online_amplitude_phase_gp":
            raise ValueError("Unsupported amplitude/phase model artifact: %s" % path)
        feature = artifact["feature"]
        gp = artifact["gp"]
        uncertainty = artifact["uncertainty"]
        force = artifact["force_prior"]
        decision = artifact["decision"]
        route = artifact["route"]

        def kernel(name: str, beta_key: str) -> FeatureKernel:
            values = gp[name]
            return FeatureKernel(
                name=name,
                lengthscale_x=float(values["lengthscale_x_normalized"]),
                lengthscale_y=float(values["lengthscale_y_normalized"]),
                signal_std=float(values["signal_std_normalized"]),
                noise_std=float(values["noise_std_normalized"]),
                target_mean=float(values["target_mean"]),
                target_std=float(values["target_std"]),
                beta=float(uncertainty[beta_key]),
                force_directional_slope=float(
                    force["feature_directional_slopes"][name]
                ),
            )

        model = cls(
            artifact_path=path,
            artifact_name=str(artifact["artifact_name"]),
            frequency_low_thz=float(feature["frequency_low_thz"]),
            frequency_high_thz=float(feature["frequency_high_thz"]),
            epsilon=float(feature["epsilon"]),
            amplitude=kernel("amplitude_error_log", "beta_amplitude"),
            phase=kernel("phase_error_log", "beta_phase"),
            jitter=float(gp["jitter"]),
            max_observations=int(gp["max_observations"]),
            base_threshold=float(decision["base_threshold"]),
            minimum_gap_area_fraction=float(
                decision["minimum_gap_area_fraction"]
            ),
            minimum_observed_air_points=int(
                decision.get("minimum_observed_air_points", 1)
            ),
            global_gap_area_fraction=float(decision["global_gap_area_fraction"]),
            center_tolerance=float(decision["center_tolerance_normalized"]),
            uncertainty_stop_threshold=float(
                decision.get(
                    "candidate_covered_uncertain_fraction_threshold",
                    decision.get(
                        "candidate_uncertain_grid_fraction_threshold"
                    ),
                )
            ),
            stop_minimum_distance_mm=float(
                decision["candidate_stop_minimum_distance_mm"]
            ),
            stop_stable_updates=int(decision["candidate_stop_stable_updates"]),
            monitor_update_distance_mm=float(route["monitor_update_distance_mm"]),
            route_pitch_mm=float(route["pitch_mm"]),
            spot_size_mm=float(route["spot_size_mm"]),
            prior_strength=float(force["prior_strength"]),
            prior_profile_power=float(force["profile_power"]),
        )
        model.validate()
        return model

    def validate(self) -> None:
        if not 0.0 < self.frequency_low_thz < self.frequency_high_thz:
            raise ValueError("Invalid THz frequency band")
        if self.epsilon <= 0.0 or self.jitter <= 0.0:
            raise ValueError("epsilon and jitter must be positive")
        if self.max_observations < 2:
            raise ValueError("max_observations must be at least two")
        for kernel in (self.amplitude, self.phase):
            values = (
                kernel.lengthscale_x,
                kernel.lengthscale_y,
                kernel.signal_std,
                kernel.noise_std,
                kernel.target_std,
                kernel.beta,
            )
            if min(values) <= 0.0 or not np.all(np.isfinite(values)):
                raise ValueError("Invalid kernel parameters for %s" % kernel.name)
        if not 0.0 <= self.uncertainty_stop_threshold <= 1.0:
            raise ValueError("Invalid uncertainty stop threshold")
        if self.minimum_observed_air_points < 1:
            raise ValueError("minimum_observed_air_points must be positive")
        if self.monitor_update_distance_mm <= 0.0 or self.route_pitch_mm <= 0.0:
            raise ValueError("Route distances must be positive")

    def serializable(self) -> dict:
        values = asdict(self)
        values["artifact_path"] = str(self.artifact_path)
        return values


@dataclass(frozen=True)
class PointFeatures:
    amplitude_error_log: float
    phase_error_log: float


def compute_point_features(
    waveform: np.ndarray,
    reference: np.ndarray,
    time_axis: np.ndarray,
    model: AmplitudePhaseModelConfig,
) -> PointFeatures:
    """Use the exact feature equations used to tune the two GP kernels."""

    waveform = np.asarray(waveform, dtype=np.float64).reshape(-1)
    reference = np.asarray(reference, dtype=np.float64).reshape(-1)
    time_axis = np.asarray(time_axis, dtype=np.float64).reshape(-1)
    if len(waveform) != len(reference) or len(waveform) != len(time_axis):
        raise ModelError("Waveform, reference, and time-axis lengths do not match")
    half = len(waveform) // 2
    if half < 2:
        raise ModelError("THz waveform is too short")
    waveform = waveform[: 2 * half]
    reference = reference[: 2 * half]
    time_axis = time_axis[: 2 * half]
    dt = float(time_axis[1] - time_axis[0])
    if not np.isfinite(dt) or dt <= 0.0:
        raise ModelError("Invalid THz time axis")
    frequency = np.fft.rfftfreq(half, dt)
    band = (frequency > model.frequency_low_thz) & (
        frequency < model.frequency_high_thz
    )
    if not np.any(band):
        raise ModelError("THz frequency band contains no samples")
    eps = model.epsilon
    with np.errstate(divide="ignore", invalid="ignore", over="ignore"):
        sample_ratio = np.fft.rfft(waveform[half:], n=half) / (
            np.fft.rfft(waveform[:half], n=half) + eps
        )
        reference_ratio = np.fft.rfft(reference[half:], n=half) / (
            np.fft.rfft(reference[:half], n=half) + eps
        )
        response = (sample_ratio / (reference_ratio + eps))[band]
        amplitude_error = float(
            np.log(np.sqrt(np.mean((np.abs(response) - 1.0) ** 2)) + eps)
        )
        phase_error = float(
            np.log(np.sqrt(np.mean(np.angle(response) ** 2)) + eps)
        )
    if not np.all(np.isfinite([amplitude_error, phase_error])):
        raise ModelError("Non-finite THz amplitude/phase feature")
    return PointFeatures(amplitude_error, phase_error)


@dataclass(frozen=True)
class ContactTransient:
    contact_onset_time_s: float
    contact_threshold_crossing_time_s: float
    contact_confirmed_time_s: float
    z_overshoot_time_s: float
    baseline_force_xyz: Tuple[float, float, float]
    settled_force_xyz: Tuple[float, float, float]
    delta_force_sensor_xyz: Tuple[float, float, float]
    delta_force_thz_xy: Tuple[float, float]
    contact_direction_thz_xy: Tuple[float, float]
    gap_direction_thz_xy: Tuple[float, float]
    xy_jump_magnitude: float
    xy_baseline_noise_scale: float
    xy_jump_snr: float
    direction_concentration: float
    z_derivative_robust_score: float
    contact_age_s: float

    def serializable(self) -> dict:
        return asdict(self)

    # Compatibility aliases for older diagnostic consumers. These vectors have
    # always been used in the GP coordinate frame, which is now named explicitly.
    @property
    def delta_force_stage_xy(self) -> Tuple[float, float]:
        return self.delta_force_thz_xy

    @property
    def contact_direction_stage_xy(self) -> Tuple[float, float]:
        return self.contact_direction_thz_xy

    @property
    def gap_direction_stage_xy(self) -> Tuple[float, float]:
        return self.gap_direction_thz_xy


def _moving_average(values: np.ndarray, sample_count: int) -> np.ndarray:
    count = max(1, int(sample_count))
    if count % 2 == 0:
        count += 1
    count = min(count, len(values) - (1 if len(values) % 2 == 0 else 0))
    if count <= 1:
        return np.asarray(values, dtype=np.float64).copy()
    pad = count // 2
    kernel = np.ones(count, dtype=np.float64) / count
    return np.convolve(
        np.pad(values, pad, mode="edge"), kernel, mode="valid"
    )


def _first_sustained_index(
    timestamps: np.ndarray,
    active: np.ndarray,
    duration_s: float,
) -> Optional[Tuple[int, int]]:
    index = 0
    while index < len(active):
        if not active[index]:
            index += 1
            continue
        end = index
        while end + 1 < len(active) and active[end + 1]:
            end += 1
        if timestamps[end] - timestamps[index] >= duration_s:
            confirmed = int(
                np.searchsorted(timestamps, timestamps[index] + duration_s)
            )
            return index, min(confirmed, end)
        index = end + 1
    return None


def detect_contact_transient(
    time_s: np.ndarray,
    force_xyz: np.ndarray,
    sensor_to_thz_xy: np.ndarray,
    gap_direction_sign: float = 1.0,
    minimum_contact_time_s: Optional[float] = None,
    contact_force_threshold_n: float = 1.0,
    contact_confirmation_s: float = 0.1,
) -> ContactTransient:
    """Extract first-touch XY direction, then require sustained Fz contact.

    The first small, sustained Fz departure identifies the physical touch used
    for the lateral direction.  A later 1 N-style threshold is only the safety
    gate that confirms stable contact; PID overshoot after that gate must not be
    mistaken for the first touch.
    """

    timestamps = np.asarray(time_s, dtype=np.float64).reshape(-1)
    forces = np.asarray(force_xyz, dtype=np.float64)
    if forces.ndim != 2 or forces.shape[1] < 3 or len(forces) != len(timestamps):
        raise ValueError("force_xyz must have shape (N,3) matching time_s")
    forces = forces[:, :3]
    if len(timestamps) < 50:
        raise ValueError("force buffer contains fewer than 50 samples")
    if not np.all(np.isfinite(timestamps)) or not np.all(np.isfinite(forces)):
        raise ValueError("force buffer contains non-finite values")
    keep = np.r_[True, np.diff(timestamps) > 0.0]
    timestamps = timestamps[keep]
    forces = forces[keep]
    if len(timestamps) < 50:
        raise ValueError("force buffer has too few unique timestamps")
    sample_period = float(np.median(np.diff(timestamps)))
    if sample_period <= 0.0:
        raise ValueError("force timestamps are not increasing")
    if contact_force_threshold_n <= 0.0:
        raise ValueError("contact force threshold must be positive")
    if contact_confirmation_s <= 0.0:
        raise ValueError("contact confirmation duration must be positive")
    smooth_z = _moving_average(
        forces[:, 2], max(1, int(round(0.07 / sample_period)))
    )
    derivative = np.gradient(smooth_z, timestamps)
    reference_time = float(timestamps[0])
    if minimum_contact_time_s is not None:
        minimum_contact_time_s = float(minimum_contact_time_s)
        if not np.isfinite(minimum_contact_time_s):
            raise ValueError("minimum_contact_time_s must be finite")
        reference_time = max(reference_time, minimum_contact_time_s)

    fz_baseline_mask = (timestamps >= reference_time + 0.05) & (
        timestamps <= reference_time + 0.45
    )
    if np.sum(fz_baseline_mask) < 20:
        raise ValueError("force buffer has no post-reference baseline window")
    fz_baseline = np.median(forces[fz_baseline_mask], axis=0)
    z_baseline_noise = float(
        1.4826
        * np.median(
            np.abs(forces[fz_baseline_mask, 2] - fz_baseline[2])
        )
    )
    departure_n = max(0.05, 8.0 * z_baseline_noise)
    departure_active = (
        (timestamps >= reference_time + 0.45)
        & (smooth_z <= fz_baseline[2] - departure_n)
    )
    departure = _first_sustained_index(
        timestamps, departure_active, duration_s=0.05
    )
    if departure is None:
        raise ValueError("no sustained first-touch Fz departure found")
    onset_index, _ = departure
    onset_time = float(timestamps[onset_index])

    threshold_active = (
        (timestamps >= onset_time)
        & (smooth_z <= fz_baseline[2] - contact_force_threshold_n)
    )
    threshold = _first_sustained_index(
        timestamps, threshold_active, duration_s=contact_confirmation_s
    )
    if threshold is None:
        raise ValueError(
            "first touch found but sustained %.3f N contact is not confirmed"
            % contact_force_threshold_n
        )
    threshold_index, confirmed_index = threshold
    threshold_time = float(timestamps[threshold_index])
    confirmed_time = float(timestamps[confirmed_index])

    xy_baseline_mask = (timestamps >= onset_time - 0.25) & (
        timestamps < onset_time - 0.05
    )
    response_mask = (timestamps >= onset_time + 0.02) & (
        timestamps <= onset_time + 0.15
    )
    if np.sum(xy_baseline_mask) < 3 or np.sum(response_mask) < 3:
        raise ValueError("first-touch event lacks an XY response window")
    baseline = np.median(forces[xy_baseline_mask], axis=0)
    response = np.median(forces[response_mask], axis=0)
    delta = response - baseline

    overshoot_window = np.flatnonzero(
        (timestamps >= threshold_time)
        & (timestamps <= min(timestamps[-1], threshold_time + 1.0))
    )
    if len(overshoot_window) == 0:
        raise ValueError("confirmed contact has no Fz response window")
    overshoot_index = int(
        overshoot_window[np.argmin(smooth_z[overshoot_window])]
    )
    overshoot_time = float(timestamps[overshoot_index])
    transform = np.asarray(sensor_to_thz_xy, dtype=np.float64)
    if transform.shape != (2, 2) or abs(float(np.linalg.det(transform))) < 1e-9:
        raise ValueError("sensor_to_thz_xy must be invertible")
    delta_thz = transform @ delta[:2]
    magnitude = float(np.linalg.norm(delta_thz))
    if magnitude < 1e-12:
        raise ValueError("contact XY force change is zero")
    contact_direction = delta_thz / magnitude
    gap_direction = float(np.sign(gap_direction_sign)) * contact_direction

    baseline_xy = forces[xy_baseline_mask, :2]
    center = np.median(baseline_xy, axis=0)
    axis_noise = 1.4826 * np.median(np.abs(baseline_xy - center), axis=0)
    noise = float(np.linalg.norm(transform @ axis_noise))
    snr = magnitude / max(noise, 1e-12)
    response_delta = (
        transform @ (forces[response_mask, :2] - baseline[:2]).T
    ).T
    response_norm = np.linalg.norm(response_delta, axis=1)
    reliable = response_norm > max(noise, 1e-12)
    if np.any(reliable):
        unit = response_delta[reliable] / response_norm[reliable, None]
        concentration = float(np.linalg.norm(np.mean(unit, axis=0)))
    else:
        concentration = 0.0
    derivative_values = derivative[fz_baseline_mask]
    derivative_center = float(np.median(derivative_values))
    derivative_mad = float(
        np.median(np.abs(derivative_values - derivative_center))
    )
    derivative_scale = max(1.4826 * derivative_mad, 1e-12)
    onset_derivative_mask = (timestamps >= onset_time - 0.05) & (
        timestamps <= onset_time + 0.15
    )
    z_score = max(
        0.0,
        (
            derivative_center
            - float(np.min(derivative[onset_derivative_mask]))
        )
        / derivative_scale,
    )
    return ContactTransient(
        contact_onset_time_s=onset_time,
        contact_threshold_crossing_time_s=threshold_time,
        contact_confirmed_time_s=confirmed_time,
        z_overshoot_time_s=overshoot_time,
        baseline_force_xyz=tuple(float(value) for value in baseline),
        settled_force_xyz=tuple(float(value) for value in response),
        delta_force_sensor_xyz=tuple(float(value) for value in delta),
        delta_force_thz_xy=tuple(float(value) for value in delta_thz),
        contact_direction_thz_xy=tuple(
            float(value) for value in contact_direction
        ),
        gap_direction_thz_xy=tuple(float(value) for value in gap_direction),
        xy_jump_magnitude=magnitude,
        xy_baseline_noise_scale=noise,
        xy_jump_snr=snr,
        direction_concentration=concentration,
        z_derivative_robust_score=float(z_score),
        contact_age_s=float(timestamps[-1] - confirmed_time),
    )


def directional_probability(
    coordinates: np.ndarray,
    direction_xy: Tuple[float, float],
    bounds: Tuple[float, float, float, float],
    profile_power: float,
) -> np.ndarray:
    points = np.asarray(coordinates, dtype=np.float64)
    direction = np.asarray(direction_xy, dtype=np.float64)
    direction /= np.linalg.norm(direction)
    xmin, xmax, ymin, ymax = bounds
    corners = np.asarray(
        [[xmin, ymin], [xmin, ymax], [xmax, ymin], [xmax, ymax]],
        dtype=np.float64,
    )
    projections = corners @ direction
    minimum = float(np.min(projections))
    span = float(np.ptp(projections))
    relative = np.clip((points @ direction - minimum) / span, 0.0, 1.0)
    return relative ** float(profile_power)


@dataclass(frozen=True)
class DirectionalFeatureMean:
    global_mean: float
    directional_slope: float
    gap_direction_thz_xy: Tuple[float, float]
    bounds: Tuple[float, float, float, float]
    strength: float
    profile_power: float

    def __call__(self, coordinates: np.ndarray) -> np.ndarray:
        relative = directional_probability(
            coordinates,
            self.gap_direction_thz_xy,
            self.bounds,
            self.profile_power,
        )
        return self.global_mean + self.strength * self.directional_slope * (
            relative - 0.5
        )


def constant_mean(value: float) -> MeanFunction:
    return lambda coordinates: np.full(
        len(np.asarray(coordinates)), float(value), dtype=np.float64
    )


@dataclass(frozen=True)
class ForcePriorResult:
    active: bool
    status: str
    reason: str
    amplitude_mean: MeanFunction
    phase_mean: MeanFunction
    contact: Optional[ContactTransient]
    sample_count: int
    topic: str
    frame_id: str

    def serializable(self) -> dict:
        return {
            "active": self.active,
            "status": self.status,
            "reason": self.reason,
            "contact": None if self.contact is None else self.contact.serializable(),
            "sample_count": self.sample_count,
            "topic": self.topic,
            "frame_id": self.frame_id,
        }


class ForceSampleBuffer:
    """Thread-safe monotonic-time force ring buffer."""

    def __init__(self, retention_s: float = 12.0):
        self.retention_s = float(retention_s)
        self._samples = deque()
        self._lock = threading.Lock()
        self.frame_id = ""

    def append(
        self,
        x: float,
        y: float,
        z: float,
        timestamp_s: Optional[float] = None,
        frame_id: str = "",
    ) -> None:
        timestamp = time.monotonic() if timestamp_s is None else float(timestamp_s)
        values = (timestamp, float(x), float(y), float(z))
        if not np.all(np.isfinite(values)):
            return
        with self._lock:
            if self._samples and timestamp <= self._samples[-1][0]:
                return
            self._samples.append(values)
            if frame_id:
                self.frame_id = str(frame_id)
            cutoff = timestamp - self.retention_s
            while self._samples and self._samples[0][0] < cutoff:
                self._samples.popleft()

    def snapshot(self, lookback_s: float) -> Tuple[np.ndarray, np.ndarray, str]:
        with self._lock:
            values = list(self._samples)
            frame_id = self.frame_id
        if not values:
            return np.empty(0), np.empty((0, 3)), frame_id
        array = np.asarray(values, dtype=np.float64)
        cutoff = array[-1, 0] - float(lookback_s)
        array = array[array[:, 0] >= cutoff]
        return array[:, 0], array[:, 1:4], frame_id

    def status(self) -> dict:
        with self._lock:
            count = len(self._samples)
            latest = None if not count else self._samples[-1][0]
            frame_id = self.frame_id
        return {
            "sample_count": count,
            "latest_sample_age_s": None
            if latest is None
            else max(0.0, time.monotonic() - latest),
            "frame_id": frame_id,
        }


class ROS1ForceSubscriber:
    """ROS1 subscriber supporting both real topics and rostopic field paths."""

    def __init__(self, buffer: ForceSampleBuffer, topic: str):
        self.buffer = buffer
        self.topic = topic
        self.subscriber = None
        self.error = ""
        self.resolved_topic = ""
        self.message_type = ""
        self.message_evaluator = None
        self._last_start_attempt_s = 0.0

    def start(self) -> bool:
        if self.subscriber is not None:
            return True
        now = time.monotonic()
        if now - self._last_start_attempt_s < 0.25:
            return False
        self._last_start_attempt_s = now
        try:
            import rospy
            import rostopic

            if not rospy.core.is_initialized():
                rospy.init_node(
                    "thz_airgap_force_prior",
                    anonymous=True,
                    disable_signals=True,
                )
            message_class, resolved_topic, evaluator = rostopic.get_topic_class(
                self.topic,
                blocking=False,
            )
            if message_class is None or not resolved_topic:
                raise RuntimeError(
                    "force topic or field path is not currently advertised: %s"
                    % self.topic
                )
            self.resolved_topic = str(resolved_topic)
            self.message_type = str(
                getattr(message_class, "_type", message_class.__name__)
            )
            self.message_evaluator = evaluator
            self.subscriber = rospy.Subscriber(
                self.resolved_topic,
                message_class,
                self._callback,
                queue_size=1000,
            )
            self.error = ""
            return True
        except Exception as exc:
            self.error = "%s: %s" % (type(exc).__name__, exc)
            return False

    @classmethod
    def _extract_vector(cls, value):
        if all(hasattr(value, axis) for axis in ("x", "y", "z")):
            return value
        for attribute in ("vector", "wrench", "force"):
            if hasattr(value, attribute):
                return cls._extract_vector(getattr(value, attribute))
        raise TypeError("force message does not contain x/y/z values")

    def _callback(self, message) -> None:
        try:
            value = (
                self.message_evaluator(message)
                if self.message_evaluator is not None
                else message
            )
            vector = self._extract_vector(value)
            header = getattr(message, "header", None)
            frame_id = "" if header is None else getattr(header, "frame_id", "")
            self.buffer.append(
                vector.x,
                vector.y,
                vector.z,
                timestamp_s=time.monotonic(),
                frame_id=frame_id,
            )
        except Exception as exc:
            self.error = "callback %s: %s" % (type(exc).__name__, exc)


@dataclass(frozen=True)
class ForcePriorRuntimeConfig:
    enabled: bool
    topic: str
    lookback_s: float
    settle_wait_s: float
    maximum_contact_age_s: float
    minimum_xy_snr: float
    minimum_direction_concentration: float
    gap_direction_sign: float
    sensor_to_thz_xy: Tuple[Tuple[float, float], Tuple[float, float]]
    acquisition_timeout_s: float = 1.5
    retry_interval_s: float = 0.05
    maximum_sample_age_s: float = 0.5
    minimum_z_derivative_score: float = 6.0
    contact_force_threshold_n: float = 1.0
    contact_confirmation_s: float = 0.1

    @property
    def sensor_to_stage_xy(self):
        """Compatibility alias; the target frame is the THz front-view frame."""

        return self.sensor_to_thz_xy


class ForcePriorManager:
    def __init__(
        self,
        model: AmplitudePhaseModelConfig,
        bounds: Tuple[float, float, float, float],
        config: ForcePriorRuntimeConfig,
        sample_buffer: Optional[ForceSampleBuffer] = None,
        start_ros: bool = True,
    ):
        self.model = model
        self.bounds = bounds
        self.config = config
        self.buffer = sample_buffer or ForceSampleBuffer(
            retention_s=max(12.0, config.lookback_s + 2.0)
        )
        self.source = ROS1ForceSubscriber(self.buffer, config.topic)
        self.manage_ros = bool(start_ros)
        self.source_started = False
        if config.enabled and start_ros:
            self.source_started = self.source.start()

    def _fallback(self, reason: str, count: int = 0, frame_id: str = "") -> ForcePriorResult:
        return ForcePriorResult(
            active=False,
            status="THZ-ONLY FALLBACK",
            reason=reason,
            amplitude_mean=constant_mean(self.model.amplitude.target_mean),
            phase_mean=constant_mean(self.model.phase.target_mean),
            contact=None,
            sample_count=count,
            topic=self.config.topic,
            frame_id=frame_id,
        )

    def build(
        self,
        minimum_contact_time_s: Optional[float] = None,
        acquisition_timeout_s: Optional[float] = None,
    ) -> ForcePriorResult:
        if not self.config.enabled:
            return self._fallback("force prior disabled by configuration")
        if self.manage_ros and not self.source_started:
            self.source_started = self.source.start()
        if self.config.settle_wait_s > 0.0:
            time.sleep(self.config.settle_wait_s)
        timeout_s = (
            self.config.acquisition_timeout_s
            if acquisition_timeout_s is None
            else float(acquisition_timeout_s)
        )
        deadline = time.monotonic() + max(0.0, timeout_s)
        while True:
            result = self._build_once(minimum_contact_time_s)
            if (
                result.active
                or result.contact is not None
                or time.monotonic() >= deadline
            ):
                return result
            if self.manage_ros and not self.source_started:
                self.source_started = self.source.start()
            time.sleep(max(0.001, self.config.retry_interval_s))

    def _build_once(
        self, minimum_contact_time_s: Optional[float] = None
    ) -> ForcePriorResult:
        timestamps, forces, frame_id = self.buffer.snapshot(self.config.lookback_s)
        if len(timestamps) < 50:
            source_reason = self.source.error if self.source.error else "no recent force samples"
            return self._fallback(source_reason, len(timestamps), frame_id)
        if self.manage_ros:
            latest_age = max(0.0, time.monotonic() - float(timestamps[-1]))
            if latest_age > self.config.maximum_sample_age_s:
                return self._fallback(
                    "latest force sample age %.3fs exceeds %.3fs"
                    % (latest_age, self.config.maximum_sample_age_s),
                    len(timestamps),
                    frame_id,
                )
        try:
            contact = detect_contact_transient(
                timestamps,
                forces,
                np.asarray(self.config.sensor_to_thz_xy, dtype=np.float64),
                self.config.gap_direction_sign,
                minimum_contact_time_s=minimum_contact_time_s,
                contact_force_threshold_n=(
                    self.config.contact_force_threshold_n
                ),
                contact_confirmation_s=self.config.contact_confirmation_s,
            )
        except Exception as exc:
            return self._fallback(
                "contact extraction failed: %s: %s" % (type(exc).__name__, exc),
                len(timestamps),
                frame_id,
            )
        if (
            contact.z_derivative_robust_score
            < self.config.minimum_z_derivative_score
        ):
            return self._fallback(
                "Fz contact score %.3f below %.3f"
                % (
                    contact.z_derivative_robust_score,
                    self.config.minimum_z_derivative_score,
                ),
                len(timestamps),
                frame_id,
            )
        if contact.contact_age_s > self.config.maximum_contact_age_s:
            return self._fallback(
                "contact age %.3fs exceeds %.3fs"
                % (contact.contact_age_s, self.config.maximum_contact_age_s),
                len(timestamps),
                frame_id,
            )
        reasons = []
        if contact.xy_jump_snr < self.config.minimum_xy_snr:
            reasons.append(
                "XY SNR %.3f below %.3f"
                % (contact.xy_jump_snr, self.config.minimum_xy_snr)
            )
        if (
            contact.direction_concentration
            < self.config.minimum_direction_concentration
        ):
            reasons.append(
                "direction concentration %.3f below %.3f"
                % (
                    contact.direction_concentration,
                    self.config.minimum_direction_concentration,
                )
            )
        if reasons:
            result = self._fallback("; ".join(reasons), len(timestamps), frame_id)
            return ForcePriorResult(
                active=result.active,
                status=result.status,
                reason=result.reason,
                amplitude_mean=result.amplitude_mean,
                phase_mean=result.phase_mean,
                contact=contact,
                sample_count=result.sample_count,
                topic=result.topic,
                frame_id=result.frame_id,
            )
        direction = contact.gap_direction_thz_xy
        amplitude_mean = DirectionalFeatureMean(
            global_mean=self.model.amplitude.target_mean,
            directional_slope=self.model.amplitude.force_directional_slope,
            gap_direction_thz_xy=direction,
            bounds=self.bounds,
            strength=self.model.prior_strength,
            profile_power=self.model.prior_profile_power,
        )
        phase_mean = DirectionalFeatureMean(
            global_mean=self.model.phase.target_mean,
            directional_slope=self.model.phase.force_directional_slope,
            gap_direction_thz_xy=direction,
            bounds=self.bounds,
            strength=self.model.prior_strength,
            profile_power=self.model.prior_profile_power,
        )
        return ForcePriorResult(
            active=True,
            status="FORCE PRIOR ACTIVE",
            reason="",
            amplitude_mean=amplitude_mean,
            phase_mean=phase_mean,
            contact=contact,
            sample_count=len(timestamps),
            topic=self.config.topic,
            frame_id=frame_id,
        )

    def health(self) -> dict:
        status = self.buffer.status()
        status.update(
            {
                "enabled": self.config.enabled,
                "topic": self.config.topic,
                "resolved_topic": self.source.resolved_topic,
                "message_type": self.source.message_type,
                "ros_subscriber_started": self.source_started,
                "ros_error": self.source.error,
                "contact_threshold_n": self.config.contact_force_threshold_n,
                "contact_confirmation_s": self.config.contact_confirmation_s,
                "contact_direction_window_s": [0.02, 0.15],
                "minimum_xy_snr": self.config.minimum_xy_snr,
                "minimum_direction_concentration": (
                    self.config.minimum_direction_concentration
                ),
            }
        )
        return status


@dataclass(frozen=True)
class FeaturePosterior:
    mean: np.ndarray
    latent_std: np.ndarray
    predictive_std: np.ndarray
    lower: np.ndarray
    upper: np.ndarray
    prior_mean: np.ndarray


@dataclass(frozen=True)
class AmplitudePhasePrediction:
    query_coords: np.ndarray
    amplitude: FeaturePosterior
    phase: FeaturePosterior
    amplitude_air_probability: np.ndarray
    phase_air_probability: np.ndarray
    gap_probability: np.ndarray
    mean_air_mask: np.ndarray
    global_mean_air_mask: np.ndarray
    covered_mask: np.ndarray
    decision_state: np.ndarray
    centroid: Optional[np.ndarray]
    cluster: np.ndarray
    direction: str
    decision_reason: str
    gap_area_fraction: float
    global_gap_area_fraction: float
    uncertainty_fraction: float
    global_uncertainty_fraction: float
    covered_query_fraction: float
    observation_count: int
    observed_air_count: int
    observed_air_fraction: float
    force_prior: ForcePriorResult

    def summary(self, distance_mm: float) -> dict:
        return {
            "distance_mm": float(distance_mm),
            "direction": self.direction,
            "decision_reason": self.decision_reason,
            "centroid_x_mm": None
            if self.centroid is None
            else float(self.centroid[0]),
            "centroid_y_mm": None
            if self.centroid is None
            else float(self.centroid[1]),
            "gap_area_fraction": self.gap_area_fraction,
            "global_gap_area_fraction": self.global_gap_area_fraction,
            "uncertainty_fraction": self.uncertainty_fraction,
            "covered_uncertainty_fraction": self.uncertainty_fraction,
            "global_uncertainty_fraction": self.global_uncertainty_fraction,
            "covered_query_fraction": self.covered_query_fraction,
            "maximum_gap_probability": float(np.max(self.gap_probability)),
            "observation_count": self.observation_count,
            "observed_air_count": self.observed_air_count,
            "observed_air_fraction": self.observed_air_fraction,
            "force_prior_active": self.force_prior.active,
            "force_prior_status": self.force_prior.status,
        }


def _normal_cdf(values: np.ndarray) -> np.ndarray:
    flat = np.asarray(values, dtype=np.float64).reshape(-1)
    output = np.fromiter(
        (0.5 * math.erfc(-float(value) / math.sqrt(2.0)) for value in flat),
        dtype=np.float64,
        count=len(flat),
    )
    return output.reshape(np.asarray(values).shape)


def spot_coverage_mask(
    query_coords: np.ndarray,
    measured_coords: np.ndarray,
    spot_size_mm: float,
) -> np.ndarray:
    """Return query cells physically supported by the acquired THz footprint."""

    query = np.asarray(query_coords, dtype=np.float64)
    measured = np.asarray(measured_coords, dtype=np.float64)
    if query.ndim != 2 or query.shape[1] != 2:
        raise ValueError("query_coords must have shape (n, 2)")
    if measured.ndim != 2 or measured.shape[1] != 2:
        raise ValueError("measured_coords must have shape (n, 2)")
    if not np.isfinite(spot_size_mm) or spot_size_mm <= 0.0:
        raise ValueError("spot_size_mm must be positive")
    if len(measured) == 0:
        return np.zeros(len(query), dtype=bool)

    radius_squared = (0.5 * float(spot_size_mm)) ** 2
    minimum_squared_distance = np.full(len(query), np.inf, dtype=np.float64)
    # Chunking bounds temporary memory when a long hardware scan is replayed.
    for start in range(0, len(measured), 256):
        chunk = measured[start : start + 256]
        differences = query[:, None, :] - chunk[None, :, :]
        squared_distance = np.sum(differences * differences, axis=2)
        minimum_squared_distance = np.minimum(
            minimum_squared_distance,
            np.min(squared_distance, axis=1),
        )
    return minimum_squared_distance <= radius_squared + 1e-12


def _largest_radius_component(points: np.ndarray, radius: float) -> np.ndarray:
    points = np.asarray(points, dtype=np.float64)
    count = len(points)
    if count == 0:
        return np.empty(0, dtype=np.int64)
    parents = np.arange(count, dtype=np.int64)
    ranks = np.zeros(count, dtype=np.int8)
    has_neighbour = np.zeros(count, dtype=bool)
    buckets = {}

    def find(index: int) -> int:
        while parents[index] != index:
            parents[index] = parents[parents[index]]
            index = int(parents[index])
        return index

    def union(left: int, right: int) -> None:
        left_root = find(left)
        right_root = find(right)
        if left_root == right_root:
            return
        if ranks[left_root] < ranks[right_root]:
            left_root, right_root = right_root, left_root
        parents[right_root] = left_root
        if ranks[left_root] == ranks[right_root]:
            ranks[left_root] += 1

    radius_squared = radius * radius
    for index, point in enumerate(points):
        cell_values = np.floor(point / radius).astype(np.int64)
        cell = (int(cell_values[0]), int(cell_values[1]))
        for x_offset in (-1, 0, 1):
            for y_offset in (-1, 0, 1):
                neighbour_cell = (cell[0] + x_offset, cell[1] + y_offset)
                for neighbour in buckets.get(neighbour_cell, ()):
                    delta = point - points[neighbour]
                    if float(delta @ delta) <= radius_squared:
                        union(index, neighbour)
                        has_neighbour[index] = True
                        has_neighbour[neighbour] = True
        buckets.setdefault(cell, []).append(index)
    components = {}
    for index in np.flatnonzero(has_neighbour):
        components.setdefault(find(int(index)), []).append(int(index))
    if not components:
        return np.empty(0, dtype=np.int64)
    ordered = sorted(components.values(), key=lambda indices: indices[0])
    return np.asarray(max(ordered, key=len), dtype=np.int64)


def largest_cluster(
    coordinates: np.ndarray, mask: np.ndarray
) -> Tuple[Optional[np.ndarray], np.ndarray]:
    coordinates = np.asarray(coordinates, dtype=np.float64)
    points = coordinates[np.asarray(mask, dtype=bool)]
    if len(points) == 0:
        return None, np.empty((0, 2), dtype=np.float64)
    differences = np.linalg.norm(np.diff(coordinates, axis=0), axis=1)
    nonzero = differences[differences > 1e-6]
    spacing = float(np.median(nonzero)) if len(nonzero) else 1.0
    indices = _largest_radius_component(points, max(3.0 * spacing, 1e-6))
    cluster = points if len(indices) == 0 else points[indices]
    return np.mean(cluster, axis=0), cluster


class OnlineAmplitudePhaseGP:
    def __init__(
        self,
        model: AmplitudePhaseModelConfig,
        bounds: Tuple[float, float, float, float],
        query_spacing_mm: float,
    ):
        self.model = model
        self.bounds = bounds
        xmin, xmax, ymin, ymax = bounds
        x_count = max(2, int(math.ceil((xmax - xmin) / query_spacing_mm)) + 1)
        y_count = max(2, int(math.ceil((ymax - ymin) / query_spacing_mm)) + 1)
        x_axis = np.linspace(xmin, xmax, x_count)
        y_axis = np.linspace(ymin, ymax, y_count)
        xx, yy = np.meshgrid(x_axis, y_axis)
        self.query_coords = np.column_stack([xx.ravel(), yy.ravel()])
        self.grid_shape = xx.shape
        self.minimum = np.asarray([xmin, ymin], dtype=np.float64)
        self.span = np.asarray([xmax - xmin, ymax - ymin], dtype=np.float64)

    def _normalize(self, coordinates: np.ndarray) -> np.ndarray:
        return (np.asarray(coordinates, dtype=np.float64) - self.minimum) / self.span

    @staticmethod
    def _kernel(
        first: np.ndarray,
        second: np.ndarray,
        config: FeatureKernel,
    ) -> np.ndarray:
        dx = (first[:, None, 0] - second[None, :, 0]) / config.lengthscale_x
        dy = (first[:, None, 1] - second[None, :, 1]) / config.lengthscale_y
        z = math.sqrt(5.0) * np.sqrt(dx * dx + dy * dy)
        return config.signal_std ** 2 * (
            1.0 + z + z * z / 3.0
        ) * np.exp(-z)

    def _predict_feature(
        self,
        coordinates: np.ndarray,
        values: np.ndarray,
        config: FeatureKernel,
        mean_function: MeanFunction,
    ) -> FeaturePosterior:
        train_x = self._normalize(coordinates)
        query_x = self._normalize(self.query_coords)
        train_prior = np.asarray(mean_function(coordinates), dtype=np.float64)
        query_prior = np.asarray(
            mean_function(self.query_coords), dtype=np.float64
        )
        residual = (values - train_prior) / config.target_std
        covariance = self._kernel(train_x, train_x, config)
        covariance.flat[:: len(train_x) + 1] += (
            config.noise_std ** 2 + self.model.jitter
        )
        try:
            lower = np.linalg.cholesky(covariance)
        except np.linalg.LinAlgError as exc:
            raise ModelError("GP covariance is not positive definite") from exc
        alpha = np.linalg.solve(lower.T, np.linalg.solve(lower, residual))
        query_train = self._kernel(query_x, train_x, config)
        mean = query_prior + config.target_std * (query_train @ alpha)
        projected = np.linalg.solve(lower, query_train.T)
        latent_variance = np.maximum(
            config.signal_std ** 2 - np.sum(projected * projected, axis=0),
            0.0,
        )
        latent_std = config.target_std * np.sqrt(latent_variance)
        predictive_std = config.target_std * np.sqrt(
            latent_variance + config.noise_std ** 2
        )
        return FeaturePosterior(
            mean=mean,
            latent_std=latent_std,
            predictive_std=predictive_std,
            lower=mean - config.beta * latent_std,
            upper=mean + config.beta * latent_std,
            prior_mean=query_prior,
        )

    def predict(
        self,
        measured_coords: np.ndarray,
        amplitude_values: np.ndarray,
        phase_values: np.ndarray,
        force_prior: ForcePriorResult,
    ) -> AmplitudePhasePrediction:
        coordinates = np.asarray(measured_coords, dtype=np.float64)
        amplitude_values = np.asarray(amplitude_values, dtype=np.float64).reshape(-1)
        phase_values = np.asarray(phase_values, dtype=np.float64).reshape(-1)
        valid = (
            np.all(np.isfinite(coordinates), axis=1)
            & np.isfinite(amplitude_values)
            & np.isfinite(phase_values)
        )
        coordinates = coordinates[valid]
        amplitude_values = amplitude_values[valid]
        phase_values = phase_values[valid]
        if len(coordinates) < 2:
            raise ModelError("At least two measured points are required for GP")
        measured_coordinates = coordinates.copy()
        measured_amplitude_values = amplitude_values.copy()
        measured_phase_values = phase_values.copy()
        if len(coordinates) > self.model.max_observations:
            indices = np.rint(
                np.linspace(0, len(coordinates) - 1, self.model.max_observations)
            ).astype(np.int64)
            coordinates = coordinates[indices]
            amplitude_values = amplitude_values[indices]
            phase_values = phase_values[indices]
        amplitude = self._predict_feature(
            coordinates,
            amplitude_values,
            self.model.amplitude,
            force_prior.amplitude_mean,
        )
        phase = self._predict_feature(
            coordinates,
            phase_values,
            self.model.phase,
            force_prior.phase_mean,
        )
        threshold = self.model.base_threshold
        amplitude_probability = _normal_cdf(
            (threshold - amplitude.mean) / np.maximum(amplitude.predictive_std, 1e-9)
        )
        phase_probability = _normal_cdf(
            (threshold - phase.mean) / np.maximum(phase.predictive_std, 1e-9)
        )
        gap_probability = 1.0 - (
            (1.0 - amplitude_probability) * (1.0 - phase_probability)
        )
        global_mean_air = (amplitude.mean <= threshold) | (
            phase.mean <= threshold
        )
        definite_air = (amplitude.upper <= threshold) | (phase.upper <= threshold)
        definite_good = (amplitude.lower > threshold) & (phase.lower > threshold)
        uncertain = ~(definite_air | definite_good)
        covered = spot_coverage_mask(
            self.query_coords,
            measured_coordinates,
            self.model.spot_size_mm,
        )
        covered_count = int(np.sum(covered))
        if covered_count == 0:
            raise ModelError("No query cells are covered by the measured THz path")

        # Cells outside the acquired spot footprint remain unassessed. They
        # must not create a false air-gap centroid from the GP prior mean.
        decision_state = np.ones(len(global_mean_air), dtype=np.uint8)
        decision_state[covered & definite_good] = 0
        decision_state[covered & definite_air] = 2
        mean_air = covered & global_mean_air
        centroid, cluster = largest_cluster(self.query_coords, mean_air)
        area_fraction = float(np.mean(global_mean_air[covered]))
        global_area_fraction = float(np.mean(global_mean_air))
        covered_uncertainty_fraction = float(np.mean(uncertain[covered]))
        global_uncertainty_fraction = float(np.mean(uncertain))
        observed_air_mask = (
            (measured_amplitude_values <= threshold)
            | (measured_phase_values <= threshold)
        )
        observed_air_count = int(np.sum(observed_air_mask))
        observed_air_fraction = float(np.mean(observed_air_mask))
        if observed_air_count < self.model.minimum_observed_air_points:
            direction = "good_contact"
            decision_reason = "insufficient_observed_air_evidence"
        else:
            direction = self._direction(centroid, area_fraction)
            if direction == "good_contact":
                decision_reason = "covered_air_area_below_minimum"
            elif direction == "global":
                decision_reason = "covered_air_area_above_global_threshold"
            else:
                decision_reason = "actionable_local_air_gap"
        if direction == "good_contact":
            # A sub-threshold diagnostic speck is not an actionable air-gap
            # location.  Do not expose a centroid once the absolute area gate
            # has classified the acquired footprint as good contact.
            centroid = None
            cluster = np.empty((0, 2), dtype=np.float64)
        return AmplitudePhasePrediction(
            query_coords=self.query_coords.copy(),
            amplitude=amplitude,
            phase=phase,
            amplitude_air_probability=amplitude_probability,
            phase_air_probability=phase_probability,
            gap_probability=gap_probability,
            mean_air_mask=mean_air,
            global_mean_air_mask=global_mean_air,
            covered_mask=covered,
            decision_state=decision_state,
            centroid=None if centroid is None else np.asarray(centroid),
            cluster=cluster,
            direction=direction,
            decision_reason=decision_reason,
            gap_area_fraction=area_fraction,
            global_gap_area_fraction=global_area_fraction,
            uncertainty_fraction=covered_uncertainty_fraction,
            global_uncertainty_fraction=global_uncertainty_fraction,
            covered_query_fraction=float(np.mean(covered)),
            observation_count=len(measured_coordinates),
            observed_air_count=observed_air_count,
            observed_air_fraction=observed_air_fraction,
            force_prior=force_prior,
        )

    def _direction(
        self,
        centroid: Optional[np.ndarray],
        gap_area_fraction: float,
    ) -> str:
        if (
            centroid is None
            or gap_area_fraction < self.model.minimum_gap_area_fraction
        ):
            return "good_contact"
        if gap_area_fraction >= self.model.global_gap_area_fraction:
            return "global"
        normalized = (np.asarray(centroid) - self.minimum) / self.span
        offset = normalized - 0.5
        if np.max(np.abs(offset)) < self.model.center_tolerance:
            return "unclear_center"
        if abs(offset[0]) >= abs(offset[1]):
            return "right" if offset[0] > 0.0 else "left"
        return "top" if offset[1] > 0.0 else "bottom"
