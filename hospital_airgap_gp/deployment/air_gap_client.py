"""Online THz air-gap scanner with a guarded rectangular-spiral stage route.

The deployed Gaussian process has no reusable fitted patient weights. Its
Matérn kernel and decision parameters are loaded from a versioned JSON
artifact, and a new posterior is conditioned on each live scan.

This client preserves the legacy ``/main1`` endpoint and returns ``x`` and
``y`` in metres. Hardware movement is disabled unless
``AIRGAP_ENABLE_STAGE=1`` is set before the process starts.
"""

from __future__ import annotations

import argparse
import json
import math
import os
import threading
import time
import traceback
from dataclasses import asdict, dataclass, replace
from datetime import datetime, timezone
from http.server import BaseHTTPRequestHandler, HTTPServer, ThreadingHTTPServer
from pathlib import Path
from typing import Callable, Iterable, Optional, Protocol
from urllib.parse import urlparse

import numpy as np
import requests


PROJECT_ROOT = Path(__file__).resolve().parent
DEFAULT_MODEL_ARTIFACT = (
    PROJECT_ROOT
    / "hospital_airgap_gp"
    / "deployment"
    / "online_severity_gp_v1.json"
)

ACTION_DIRECTIONS = {"left", "right", "top", "bottom", "global"}
GPMeanFunction = Callable[[np.ndarray], np.ndarray]
GPMeanFunctionFactory = Callable[[], Optional[GPMeanFunction]]


class AirGapClientError(RuntimeError):
    """Base exception for an online scan failure."""


class HardwareSafetyError(AirGapClientError):
    """Raised when a requested or reported stage position is unsafe."""


def env_bool(name: str, default: bool = False) -> bool:
    raw = os.getenv(name)
    if raw is None:
        return default
    return raw.strip().lower() in {"1", "true", "yes", "on"}


@dataclass(frozen=True)
class ForceContactEstimate:
    """Relative force change and inferred air-gap direction at contact."""

    contact_index: int
    contact_time_s: float
    baseline_force_xyz: tuple[float, float, float]
    contact_force_xyz: tuple[float, float, float]
    delta_force_xyz: tuple[float, float, float]
    contact_direction_stage_xy: tuple[float, float]
    gap_direction_stage_xy: tuple[float, float]
    xy_jump_magnitude: float
    z_transient_score: float
    detection_method: str

    def serializable(self) -> dict:
        return asdict(self)


def estimate_force_contact(
    time_s: np.ndarray,
    force_xyz: np.ndarray,
    *,
    contact_index: Optional[int] = None,
    search_start_s: Optional[float] = None,
    search_end_s: Optional[float] = None,
    smoothing_window_s: float = 0.02,
    baseline_window_s: float = 0.10,
    response_window_s: float = 0.04,
    sensor_to_stage_xy: Optional[np.ndarray] = None,
    gap_direction_sign: float = -1.0,
    minimum_xy_jump: float = 1e-6,
) -> ForceContactEstimate:
    """Estimate a contact event and map its XY force jump into stage axes.

    Automatic contact timing uses the largest robust Fz derivative in the
    requested search interval. It is intentionally replaceable by an explicit
    ``contact_index`` because the detector must be checked on the real bag.
    """

    timestamps = np.asarray(time_s, dtype=np.float64).reshape(-1)
    forces = np.asarray(force_xyz, dtype=np.float64)
    if forces.ndim != 2 or forces.shape[1] < 3:
        raise ValueError("force_xyz must have shape (samples, 3 or more)")
    forces = forces[:, :3]
    if len(timestamps) != len(forces) or len(timestamps) < 5:
        raise ValueError("time_s and force_xyz must contain at least five samples")
    if not np.all(np.isfinite(timestamps)) or not np.all(np.isfinite(forces)):
        raise ValueError("force time series contains non-finite values")
    if np.any(np.diff(timestamps) <= 0.0):
        raise ValueError("force timestamps must be strictly increasing")
    if min(smoothing_window_s, baseline_window_s, response_window_s) <= 0.0:
        raise ValueError("force-analysis windows must be positive")

    transform = (
        np.eye(2, dtype=np.float64)
        if sensor_to_stage_xy is None
        else np.asarray(sensor_to_stage_xy, dtype=np.float64)
    )
    if transform.shape != (2, 2) or not np.all(np.isfinite(transform)):
        raise ValueError("sensor_to_stage_xy must be a finite 2x2 matrix")
    if abs(float(np.linalg.det(transform))) < 1e-9:
        raise ValueError("sensor_to_stage_xy must be invertible")
    if gap_direction_sign == 0.0 or not np.isfinite(gap_direction_sign):
        raise ValueError("gap_direction_sign must be finite and non-zero")

    detection_method = "provided_contact_index"
    derivative = np.gradient(forces[:, 2], timestamps)
    if contact_index is None:
        sample_period = float(np.median(np.diff(timestamps)))
        smooth_count = max(1, int(round(smoothing_window_s / sample_period)))
        if smooth_count % 2 == 0:
            smooth_count += 1
        smooth_count = min(smooth_count, len(timestamps) - 2)
        if smooth_count % 2 == 0:
            smooth_count -= 1
        kernel = np.ones(smooth_count, dtype=np.float64) / smooth_count
        pad = smooth_count // 2
        smooth_z = np.convolve(
            np.pad(forces[:, 2], pad, mode="edge"), kernel, mode="valid"
        )
        derivative = np.gradient(smooth_z, timestamps)
        search = np.ones(len(timestamps), dtype=bool)
        if search_start_s is not None:
            search &= timestamps >= float(search_start_s)
        if search_end_s is not None:
            search &= timestamps <= float(search_end_s)
        search &= timestamps >= timestamps[0] + baseline_window_s
        search &= timestamps <= timestamps[-1] - response_window_s
        candidates = np.flatnonzero(search)
        if len(candidates) == 0:
            raise ValueError("contact search interval contains no usable samples")
        derivative_center = float(np.median(derivative[candidates]))
        contact_index = int(
            candidates[
                np.argmax(np.abs(derivative[candidates] - derivative_center))
            ]
        )
        detection_method = "largest_robust_fz_derivative"
    else:
        contact_index = int(contact_index)
        if not 0 <= contact_index < len(timestamps):
            raise ValueError("contact_index is outside the force time series")

    contact_time = float(timestamps[contact_index])
    before = (timestamps >= contact_time - baseline_window_s) & (
        timestamps < contact_time
    )
    response = (timestamps >= contact_time) & (
        timestamps <= contact_time + response_window_s
    )
    if np.sum(before) < 2 or np.sum(response) < 1:
        raise ValueError("contact event lacks baseline or response samples")
    baseline = np.median(forces[before], axis=0)
    response_indices = np.flatnonzero(response)
    response_delta_xy = forces[response_indices, :2] - baseline[:2]
    peak_index = int(
        response_indices[np.argmax(np.linalg.norm(response_delta_xy, axis=1))]
    )
    contact_force = forces[peak_index]
    delta_force = contact_force - baseline
    contact_stage_xy = transform @ delta_force[:2]
    xy_jump = float(np.linalg.norm(contact_stage_xy))
    if xy_jump < minimum_xy_jump:
        raise ValueError(
            "contact XY force jump is too small to define a direction"
        )
    contact_direction = contact_stage_xy / xy_jump
    gap_direction = (
        float(np.sign(gap_direction_sign)) * contact_direction
    )

    derivative_center = float(np.median(derivative))
    derivative_mad = float(
        np.median(np.abs(derivative - derivative_center))
    )
    robust_scale = max(1.4826 * derivative_mad, 1e-12)
    z_score = abs(float(derivative[contact_index]) - derivative_center) / robust_scale
    return ForceContactEstimate(
        contact_index=contact_index,
        contact_time_s=contact_time,
        baseline_force_xyz=tuple(float(value) for value in baseline),
        contact_force_xyz=tuple(float(value) for value in contact_force),
        delta_force_xyz=tuple(float(value) for value in delta_force),
        contact_direction_stage_xy=tuple(
            float(value) for value in contact_direction
        ),
        gap_direction_stage_xy=tuple(float(value) for value in gap_direction),
        xy_jump_magnitude=xy_jump,
        z_transient_score=float(z_score),
        detection_method=detection_method,
    )


@dataclass(frozen=True)
class DirectionalForcePrior:
    """Monotonic 0..1 force possibility field and its severity mapping."""

    gap_direction_stage_xy: tuple[float, float]
    bounds: tuple[float, float, float, float]
    profile_power: float = 1.0
    severity_baseline: float = 0.0
    severity_scale: float = 0.0

    def __post_init__(self) -> None:
        direction = np.asarray(self.gap_direction_stage_xy, dtype=np.float64)
        if direction.shape != (2,) or not np.all(np.isfinite(direction)):
            raise ValueError("gap direction must contain two finite values")
        if float(np.linalg.norm(direction)) < 1e-9:
            raise ValueError("gap direction cannot be zero")
        xmin, xmax, ymin, ymax = self.bounds
        if not xmin < xmax or not ymin < ymax:
            raise ValueError("force-prior bounds are invalid")
        if self.profile_power <= 0.0:
            raise ValueError("force-prior profile power must be positive")
        if not np.all(
            np.isfinite([self.severity_baseline, self.severity_scale])
        ):
            raise ValueError("force-prior severity mapping must be finite")
        if self.severity_scale < 0.0:
            raise ValueError("force-prior severity scale cannot be negative")

    @classmethod
    def from_contact_estimate(
        cls,
        estimate: ForceContactEstimate,
        bounds: tuple[float, float, float, float],
        *,
        profile_power: float = 1.0,
        severity_baseline: float = 0.0,
        severity_scale: float = 0.0,
    ) -> "DirectionalForcePrior":
        return cls(
            gap_direction_stage_xy=estimate.gap_direction_stage_xy,
            bounds=bounds,
            profile_power=profile_power,
            severity_baseline=severity_baseline,
            severity_scale=severity_scale,
        )

    def relative_probability(self, coordinates: np.ndarray) -> np.ndarray:
        points = np.asarray(coordinates, dtype=np.float64)
        if points.ndim != 2 or points.shape[1] != 2:
            raise ValueError("force-prior coordinates must have shape (N, 2)")
        if not np.all(np.isfinite(points)):
            raise ValueError("force-prior coordinates contain non-finite values")
        direction = np.asarray(
            self.gap_direction_stage_xy, dtype=np.float64
        )
        direction /= np.linalg.norm(direction)
        xmin, xmax, ymin, ymax = self.bounds
        corners = np.asarray(
            [[xmin, ymin], [xmin, ymax], [xmax, ymin], [xmax, ymax]],
            dtype=np.float64,
        )
        corner_projection = corners @ direction
        minimum = float(np.min(corner_projection))
        span = float(np.max(corner_projection) - minimum)
        normalized = np.clip((points @ direction - minimum) / span, 0.0, 1.0)
        return normalized**self.profile_power

    def severity_mean(self, coordinates: np.ndarray) -> np.ndarray:
        relative = self.relative_probability(coordinates)
        return self.severity_baseline + self.severity_scale * relative

    def serializable(self) -> dict:
        return asdict(self)


@dataclass(frozen=True)
class ModelConfig:
    artifact_path: Path
    artifact_name: str
    frequency_low_thz: float
    frequency_high_thz: float
    epsilon: float
    lengthscale_x: float
    lengthscale_y: float
    signal_std: float
    noise_std: float
    jitter: float
    max_observations: int
    severity_threshold: float
    gap_probability_cutoff: float
    minimum_gap_area_fraction: float
    global_gap_area_fraction: float
    center_tolerance: float
    stop_peak_probability: float
    stop_minimum_distance_mm: float
    stop_stable_checkpoints: int
    checkpoint_distance_mm: float
    reference_zigzag_passes: int
    spot_size_mm: float

    @classmethod
    def load(cls, path: Path) -> "ModelConfig":
        path = Path(path).expanduser().resolve()
        with path.open() as stream:
            artifact = json.load(stream)
        if artifact.get("artifact_type") != "online_gp_configuration":
            raise ValueError(f"Unsupported model artifact: {path}")
        feature = artifact["feature"]
        gp = artifact["gp"]
        decision = artifact["decision"]
        route = artifact["route"]
        return cls(
            artifact_path=path,
            artifact_name=str(artifact["artifact_name"]),
            frequency_low_thz=float(feature["frequency_low_thz"]),
            frequency_high_thz=float(feature["frequency_high_thz"]),
            epsilon=float(feature["epsilon"]),
            lengthscale_x=float(gp["lengthscale_x_normalized"]),
            lengthscale_y=float(gp["lengthscale_y_normalized"]),
            signal_std=float(gp["signal_std_normalized"]),
            noise_std=float(gp["noise_std_normalized"]),
            jitter=float(gp["jitter"]),
            max_observations=int(gp["max_observations"]),
            severity_threshold=float(decision["severity_threshold"]),
            gap_probability_cutoff=float(
                decision["gap_probability_cutoff"]
            ),
            minimum_gap_area_fraction=float(
                decision["minimum_gap_area_fraction"]
            ),
            global_gap_area_fraction=float(
                decision["global_gap_area_fraction"]
            ),
            center_tolerance=float(
                decision["center_tolerance_normalized"]
            ),
            stop_peak_probability=float(
                decision["minimum_peak_gap_probability_for_stop"]
            ),
            stop_minimum_distance_mm=float(
                decision["minimum_distance_mm_for_stop"]
            ),
            stop_stable_checkpoints=int(
                decision["stable_checkpoints_for_stop"]
            ),
            checkpoint_distance_mm=float(
                route["checkpoint_distance_mm"]
            ),
            reference_zigzag_passes=int(
                route["reference_full_coverage_zigzag_passes"]
            ),
            spot_size_mm=float(route["spot_size_mm"]),
        )

    def serializable(self) -> dict:
        values = asdict(self)
        values["artifact_path"] = str(self.artifact_path)
        return values


@dataclass(frozen=True)
class ClientConfig:
    server_url: str
    thz_ip: str
    thz_port: int
    output_dir: Path
    hardware_enabled: bool
    early_stop_enabled: bool
    return_home: bool
    scan_x_min_mm: float
    scan_x_max_mm: float
    scan_y_min_mm: float
    scan_y_max_mm: float
    soft_limit_min_mm: float
    soft_limit_max_mm: float
    spiral_pitch_mm: float
    query_grid_spacing_mm: float
    minimum_sample_spacing_mm: float
    position_tolerance_mm: float
    segment_timeout_s: float
    request_timeout_s: float
    sample_poll_interval_s: float
    control_token: str
    listen_host: str
    listen_port: int
    plot_enabled: bool = True
    live_plot_enabled: bool = True
    plot_update_interval_s: float = 0.15
    output_coordinate_transform: str = "legacy_x_neg_y"
    initialization_settle_s: float = 2.0
    allow_ready_init_fallback: bool = True
    route_sample_tolerance_mm: float = 0.75
    max_consecutive_route_rejections: int = 20

    @classmethod
    def from_env(cls, model: ModelConfig) -> "ClientConfig":
        x_min = float(os.getenv("AIRGAP_SCAN_X_MIN_MM", "-11"))
        x_max = float(os.getenv("AIRGAP_SCAN_X_MAX_MM", "11"))
        y_min = float(os.getenv("AIRGAP_SCAN_Y_MIN_MM", "-11"))
        y_max = float(os.getenv("AIRGAP_SCAN_Y_MAX_MM", "11"))
        config = cls(
            server_url=os.getenv(
                "AIRGAP_STAGE_SERVER_URL", "http://192.170.10.10:5000"
            ).rstrip("/"),
            thz_ip=os.getenv("AIRGAP_THZ_IP", "127.0.0.1"),
            thz_port=int(os.getenv("AIRGAP_THZ_PORT", "8001")),
            output_dir=Path(
                os.getenv(
                    "AIRGAP_OUTPUT_DIR",
                    str(PROJECT_ROOT / "airgap_runs"),
                )
            ).expanduser(),
            hardware_enabled=env_bool("AIRGAP_ENABLE_STAGE", False),
            early_stop_enabled=env_bool(
                "AIRGAP_ENABLE_EARLY_STOP", False
            ),
            return_home=env_bool("AIRGAP_RETURN_HOME", True),
            scan_x_min_mm=x_min,
            scan_x_max_mm=x_max,
            scan_y_min_mm=y_min,
            scan_y_max_mm=y_max,
            soft_limit_min_mm=float(
                os.getenv("AIRGAP_STAGE_SOFT_MIN_MM", "-12.5")
            ),
            soft_limit_max_mm=float(
                os.getenv("AIRGAP_STAGE_SOFT_MAX_MM", "12.5")
            ),
            spiral_pitch_mm=float(
                os.getenv("AIRGAP_SPIRAL_PITCH_MM", "4.0")
            ),
            query_grid_spacing_mm=float(
                os.getenv("AIRGAP_QUERY_GRID_SPACING_MM", "0.5")
            ),
            minimum_sample_spacing_mm=float(
                os.getenv("AIRGAP_MIN_SAMPLE_SPACING_MM", "0.25")
            ),
            position_tolerance_mm=float(
                os.getenv("AIRGAP_POSITION_TOLERANCE_MM", "0.05")
            ),
            segment_timeout_s=float(
                os.getenv("AIRGAP_SEGMENT_TIMEOUT_S", "30")
            ),
            request_timeout_s=float(
                os.getenv("AIRGAP_REQUEST_TIMEOUT_S", "5")
            ),
            sample_poll_interval_s=float(
                os.getenv("AIRGAP_SAMPLE_POLL_INTERVAL_S", "0.01")
            ),
            control_token=os.getenv("AIRGAP_CONTROL_TOKEN", ""),
            listen_host=os.getenv("AIRGAP_LISTEN_HOST", "0.0.0.0"),
            listen_port=int(os.getenv("AIRGAP_LISTEN_PORT", "5000")),
            plot_enabled=env_bool("AIRGAP_ENABLE_PLOTTING", True),
            live_plot_enabled=env_bool("AIRGAP_ENABLE_LIVE_PLOT", True),
            plot_update_interval_s=float(
                os.getenv("AIRGAP_PLOT_UPDATE_INTERVAL_S", "0.15")
            ),
            output_coordinate_transform=os.getenv(
                "AIRGAP_OUTPUT_COORDINATE_TRANSFORM", "legacy_x_neg_y"
            ).strip(),
            initialization_settle_s=float(
                os.getenv("AIRGAP_INITIALIZATION_SETTLE_S", "2")
            ),
            allow_ready_init_fallback=env_bool(
                "AIRGAP_ALLOW_READY_INIT_FALLBACK", True
            ),
            route_sample_tolerance_mm=float(
                os.getenv("AIRGAP_ROUTE_SAMPLE_TOLERANCE_MM", "0.75")
            ),
            max_consecutive_route_rejections=int(
                os.getenv("AIRGAP_MAX_CONSECUTIVE_ROUTE_REJECTIONS", "20")
            ),
        )
        config.validate()
        return config

    @property
    def bounds(self) -> tuple[float, float, float, float]:
        return (
            self.scan_x_min_mm,
            self.scan_x_max_mm,
            self.scan_y_min_mm,
            self.scan_y_max_mm,
        )

    def validate(self) -> None:
        if not self.scan_x_min_mm < self.scan_x_max_mm:
            raise ValueError("Invalid x scan bounds")
        if not self.scan_y_min_mm < self.scan_y_max_mm:
            raise ValueError("Invalid y scan bounds")
        if not self.soft_limit_min_mm < self.soft_limit_max_mm:
            raise ValueError("Invalid stage soft limits")
        for value in self.bounds:
            if not self.soft_limit_min_mm <= value <= self.soft_limit_max_mm:
                raise HardwareSafetyError(
                    f"Scan bound {value} mm exceeds stage soft limits"
                )
        if self.spiral_pitch_mm <= 0:
            raise ValueError("Spiral pitch must be positive")
        if self.query_grid_spacing_mm <= 0:
            raise ValueError("Query-grid spacing must be positive")
        if self.minimum_sample_spacing_mm <= 0:
            raise ValueError("Sample spacing must be positive")
        if self.position_tolerance_mm <= 0:
            raise ValueError("Position tolerance must be positive")
        if self.segment_timeout_s <= 0 or self.request_timeout_s <= 0:
            raise ValueError("Timeouts must be positive")
        if self.plot_update_interval_s < 0:
            raise ValueError("Plot-update interval cannot be negative")
        if self.initialization_settle_s < 0:
            raise ValueError("Initialization settle time cannot be negative")
        if self.route_sample_tolerance_mm <= 0:
            raise ValueError("Route sample tolerance must be positive")
        if self.max_consecutive_route_rejections <= 0:
            raise ValueError(
                "Maximum consecutive route rejections must be positive"
            )
        if self.output_coordinate_transform not in {
            "legacy_x_neg_y",
            "identity",
        }:
            raise ValueError(
                "AIRGAP_OUTPUT_COORDINATE_TRANSFORM must be "
                "legacy_x_neg_y or identity"
            )

    def stage_to_output(self, point: np.ndarray) -> np.ndarray:
        point = np.asarray(point, dtype=np.float64).reshape(2)
        if self.output_coordinate_transform == "legacy_x_neg_y":
            return np.asarray([point[0], -point[1]], dtype=np.float64)
        return point.copy()

    def serializable(self) -> dict:
        values = asdict(self)
        values["output_dir"] = str(self.output_dir)
        values["control_token"] = "configured" if self.control_token else ""
        return values


@dataclass(frozen=True)
class PointFeatures:
    amplitude_error_log: float
    phase_error_log: float
    severity: float


@dataclass(frozen=True)
class RouteEvent:
    point: np.ndarray
    distance_mm: float
    is_checkpoint: bool
    is_final: bool


@dataclass
class Prediction:
    query_coords: np.ndarray
    mean: np.ndarray
    std: np.ndarray
    probability: np.ndarray
    prior_mean: np.ndarray
    prior_kind: str
    centroid: Optional[np.ndarray]
    peak: np.ndarray
    direction: str
    gap_area_fraction: float
    maximum_gap_probability: float
    observation_count: int

    def summary(self, distance_mm: float) -> dict:
        return {
            "distance_mm": float(distance_mm),
            "direction": self.direction,
            "centroid_x_mm": None
            if self.centroid is None
            else float(self.centroid[0]),
            "centroid_y_mm": None
            if self.centroid is None
            else float(self.centroid[1]),
            "peak_x_mm": float(self.peak[0]),
            "peak_y_mm": float(self.peak[1]),
            "gap_area_fraction": float(self.gap_area_fraction),
            "maximum_gap_probability": float(
                self.maximum_gap_probability
            ),
            "observation_count": int(self.observation_count),
            "gp_prior_kind": self.prior_kind,
            "prior_mean_min": float(np.min(self.prior_mean)),
            "prior_mean_max": float(np.max(self.prior_mean)),
        }


@dataclass
class ScanResult:
    prediction: Prediction
    data_file: Path
    plot_file: Optional[Path]
    distance_mm: float
    full_route_distance_mm: float
    early_stopped: bool
    returned_home: bool
    rejected_coordinate_count: int
    checkpoint_predictions: list[dict]
    model: ModelConfig
    config: ClientConfig

    def response_payload(self) -> dict:
        stage_centroid = self.prediction.centroid
        detected = (
            stage_centroid is not None
            and self.prediction.direction != "good_contact"
        )
        output_centroid = (
            None
            if stage_centroid is None
            else self.config.stage_to_output(stage_centroid)
        )
        x_mm = None if output_centroid is None else float(output_centroid[0])
        y_mm = None if output_centroid is None else float(output_centroid[1])
        return {
            # Legacy integration keys. Values remain in metres.
            "x": None if x_mm is None else x_mm / 1000.0,
            "y": None if y_mm is None else y_mm / 1000.0,
            "x_mm": x_mm,
            "y_mm": y_mm,
            "stage_x_mm": None
            if stage_centroid is None
            else float(stage_centroid[0]),
            "stage_y_mm": None
            if stage_centroid is None
            else float(stage_centroid[1]),
            "output_coordinate_transform": (
                self.config.output_coordinate_transform
            ),
            "air_gap_detected": bool(detected),
            "actionable_direction": bool(
                self.prediction.direction in ACTION_DIRECTIONS
            ),
            "direction": self.prediction.direction,
            "gap_area_fraction": float(
                self.prediction.gap_area_fraction
            ),
            "maximum_gap_probability": float(
                self.prediction.maximum_gap_probability
            ),
            "gp_prior_kind": self.prediction.prior_kind,
            "scanned_distance_mm": float(self.distance_mm),
            "full_route_distance_mm": float(
                self.full_route_distance_mm
            ),
            "early_stopped": bool(self.early_stopped),
            "returned_home": bool(self.returned_home),
            "rejected_coordinate_count": int(
                self.rejected_coordinate_count
            ),
            "data_file": str(self.data_file),
            "plot_file": None
            if self.plot_file is None
            else str(self.plot_file),
            "model": self.model.artifact_name,
            "deployment_status": (
                "research_only_not_validated_for_autonomous_robot_control"
            ),
        }


class StageTHzHardware(Protocol):
    def initialize(self) -> None:
        ...

    def get_pulse(self) -> np.ndarray:
        ...

    def get_time_axis(self) -> np.ndarray:
        ...

    def get_position(self) -> np.ndarray:
        ...

    def move_to(self, target: np.ndarray) -> None:
        ...

    def stream_move(
        self, target: np.ndarray
    ) -> Iterable[tuple[np.ndarray, np.ndarray]]:
        ...


def compute_point_features(
    waveform: np.ndarray,
    reference: np.ndarray,
    time_axis: np.ndarray,
    model: ModelConfig,
) -> PointFeatures:
    """Match the feature calculation used by the hospital GP experiment."""
    waveform = np.asarray(waveform, dtype=np.float64).reshape(-1)
    reference = np.asarray(reference, dtype=np.float64).reshape(-1)
    time_axis = np.asarray(time_axis, dtype=np.float64).reshape(-1)
    if len(waveform) != len(reference) or len(waveform) != len(time_axis):
        raise AirGapClientError(
            "Waveform, reference, and time-axis lengths do not match"
        )
    half = len(waveform) // 2
    if half < 2:
        raise AirGapClientError("THz waveform is too short")
    waveform = waveform[: 2 * half]
    reference = reference[: 2 * half]
    time_axis = time_axis[: 2 * half]
    dt = float(time_axis[1] - time_axis[0])
    if not np.isfinite(dt) or dt <= 0:
        raise AirGapClientError("Invalid THz time axis")

    frequency = np.fft.rfftfreq(half, dt)
    band = (frequency > model.frequency_low_thz) & (
        frequency < model.frequency_high_thz
    )
    if not np.any(band):
        raise AirGapClientError("THz frequency band contains no samples")

    sample_first = np.fft.rfft(waveform[:half], n=half)
    sample_second = np.fft.rfft(waveform[half:], n=half)
    ref_first = np.fft.rfft(reference[:half], n=half)
    ref_second = np.fft.rfft(reference[half:], n=half)
    eps = model.epsilon
    with np.errstate(divide="ignore", invalid="ignore", over="ignore"):
        sample_ratio = sample_second / (sample_first + eps)
        reference_ratio = ref_second / (ref_first + eps)
        impedance = sample_ratio / (reference_ratio + eps)
        limited = impedance[band]
        amplitude = np.abs(limited)
        phase = np.angle(limited)
        amplitude_error = float(
            np.log(np.sqrt(np.mean((amplitude - 1.0) ** 2)) + eps)
        )
        phase_error = float(
            np.log(np.sqrt(np.mean(phase**2)) + eps)
        )
    severity = max(-amplitude_error, -phase_error)
    if not np.all(np.isfinite([amplitude_error, phase_error, severity])):
        raise AirGapClientError("Non-finite THz point feature")
    return PointFeatures(amplitude_error, phase_error, severity)


def rectangular_spiral_vertices(
    bounds: tuple[float, float, float, float], pitch_mm: float
) -> np.ndarray:
    """Return a continuous outer-to-inner rectangular spiral."""
    left, right, bottom, top = [float(value) for value in bounds]
    if pitch_mm <= 0:
        raise ValueError("pitch_mm must be positive")
    center = np.asarray([(left + right) / 2.0, (bottom + top) / 2.0])
    vertices = [(left, top)]
    tolerance = 1e-9
    while right - left > tolerance and top - bottom > tolerance:
        vertices.append((right, top))
        top -= pitch_mm
        if top < bottom - tolerance:
            break
        vertices.append((right, bottom))
        right -= pitch_mm
        if right < left - tolerance:
            break
        vertices.append((left, bottom))
        bottom += pitch_mm
        if bottom > top + tolerance:
            break
        vertices.append((left, top))
        left += pitch_mm
        if left > right + tolerance:
            break
    last = np.asarray(vertices[-1], dtype=np.float64)
    if (
        abs(last[0] - center[0]) > tolerance
        and abs(last[1] - center[1]) > tolerance
    ):
        vertices.append((float(center[0]), float(last[1])))
    if np.linalg.norm(np.asarray(vertices[-1]) - center) > tolerance:
        vertices.append(tuple(center))
    return np.asarray(vertices, dtype=np.float64)


def point_to_segment_distance(
    point: np.ndarray, start: np.ndarray, end: np.ndarray
) -> float:
    """Return Euclidean distance to a finite commanded route segment."""
    point = np.asarray(point, dtype=np.float64).reshape(2)
    start = np.asarray(start, dtype=np.float64).reshape(2)
    end = np.asarray(end, dtype=np.float64).reshape(2)
    delta = end - start
    squared_length = float(np.dot(delta, delta))
    if squared_length <= 1e-18:
        return float(np.linalg.norm(point - start))
    fraction = float(np.dot(point - start, delta) / squared_length)
    fraction = min(1.0, max(0.0, fraction))
    projection = start + fraction * delta
    return float(np.linalg.norm(point - projection))


def build_route_events(
    vertices: np.ndarray, checkpoint_distance_mm: float
) -> tuple[list[RouteEvent], float]:
    """Split the spiral at turns and exact GP checkpoint distances."""
    vertices = np.asarray(vertices, dtype=np.float64)
    segment_lengths = np.linalg.norm(np.diff(vertices, axis=0), axis=1)
    cumulative = np.concatenate([[0.0], np.cumsum(segment_lengths)])
    total = float(cumulative[-1])
    checkpoint_values = list(
        np.arange(checkpoint_distance_mm, total, checkpoint_distance_mm)
    )
    event_distances = sorted(
        {
            round(float(value), 9)
            for value in [*cumulative[1:], *checkpoint_values, total]
        }
    )
    events = []
    for distance in event_distances:
        segment = int(np.searchsorted(cumulative, distance, side="right") - 1)
        segment = min(segment, len(segment_lengths) - 1)
        length = float(segment_lengths[segment])
        fraction = 1.0 if length <= 1e-12 else (
            distance - cumulative[segment]
        ) / length
        point = vertices[segment] + fraction * (
            vertices[segment + 1] - vertices[segment]
        )
        is_checkpoint = any(
            abs(distance - value) <= 1e-6 for value in checkpoint_values
        )
        is_final = abs(distance - total) <= 1e-6
        events.append(
            RouteEvent(
                point=np.asarray(point, dtype=np.float64),
                distance_mm=float(distance),
                is_checkpoint=bool(is_checkpoint or is_final),
                is_final=bool(is_final),
            )
        )
    return events, total


def _normal_cdf(values: np.ndarray) -> np.ndarray:
    values = np.asarray(values, dtype=np.float64)
    flat = values.reshape(-1)
    result = np.fromiter(
        (0.5 * math.erfc(-float(value) / math.sqrt(2.0)) for value in flat),
        dtype=np.float64,
        count=len(flat),
    )
    return result.reshape(values.shape)


class OnlineSeverityGP:
    def __init__(
        self,
        model: ModelConfig,
        bounds: tuple[float, float, float, float],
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
        self.minimum = np.asarray([xmin, ymin], dtype=np.float64)
        self.span = np.asarray([xmax - xmin, ymax - ymin], dtype=np.float64)

    def _normalize(self, coordinates: np.ndarray) -> np.ndarray:
        return (np.asarray(coordinates, dtype=np.float64) - self.minimum) / self.span

    def _kernel(self, first: np.ndarray, second: np.ndarray) -> np.ndarray:
        dx = (
            first[:, None, 0] - second[None, :, 0]
        ) / self.model.lengthscale_x
        dy = (
            first[:, None, 1] - second[None, :, 1]
        ) / self.model.lengthscale_y
        radius = np.sqrt(dx * dx + dy * dy)
        z = math.sqrt(5.0) * radius
        matern = (1.0 + z + z * z / 3.0) * np.exp(-z)
        return self.model.signal_std**2 * matern

    @staticmethod
    def _evaluate_mean_function(
        mean_function: GPMeanFunction,
        coordinates: np.ndarray,
        name: str,
    ) -> np.ndarray:
        values = np.asarray(mean_function(coordinates), dtype=np.float64).reshape(-1)
        if len(values) != len(coordinates):
            raise AirGapClientError(
                f"{name} returned {len(values)} values for "
                f"{len(coordinates)} coordinates"
            )
        if not np.all(np.isfinite(values)):
            raise AirGapClientError(f"{name} returned non-finite values")
        return values

    def predict(
        self,
        measured_coords: np.ndarray,
        measured_severity: np.ndarray,
        mean_function: Optional[GPMeanFunction] = None,
    ) -> Prediction:
        coordinates = np.asarray(measured_coords, dtype=np.float64)
        severity = np.asarray(measured_severity, dtype=np.float64).reshape(-1)
        valid = np.all(np.isfinite(coordinates), axis=1) & np.isfinite(severity)
        coordinates = coordinates[valid]
        severity = severity[valid]
        if len(coordinates) < 2:
            raise AirGapClientError("At least two measured points are required for GP")
        if len(coordinates) > self.model.max_observations:
            positions = np.rint(
                np.linspace(0, len(coordinates) - 1, self.model.max_observations)
            ).astype(np.int64)
            coordinates = coordinates[positions]
            severity = severity[positions]

        train_x = self._normalize(coordinates)
        query_x = self._normalize(self.query_coords)
        if mean_function is None:
            # Preserve the deployed behavior: the zero-mean GP models
            # deviations from the observed prefix's constant empirical mean.
            empirical_mean = float(np.mean(severity))
            train_prior = np.full(len(coordinates), empirical_mean)
            query_prior = np.full(len(self.query_coords), empirical_mean)
            prior_kind = "empirical_constant"
        else:
            prior_kind = getattr(
                mean_function,
                "__qualname__",
                type(mean_function).__name__,
            )
            train_prior = self._evaluate_mean_function(
                mean_function, coordinates, prior_kind
            )
            query_prior = self._evaluate_mean_function(
                mean_function, self.query_coords, prior_kind
            )
        residual = severity - train_prior
        target_std = float(np.std(residual))
        if target_std < 1e-6:
            target_std = float(np.std(severity))
        if target_std < 1e-6:
            target_std = 1.0
        train_y = residual / target_std

        covariance = self._kernel(train_x, train_x)
        covariance.flat[:: len(train_x) + 1] += (
            self.model.noise_std**2 + self.model.jitter
        )
        try:
            lower = np.linalg.cholesky(covariance)
        except np.linalg.LinAlgError as exc:
            raise AirGapClientError("GP covariance is not positive definite") from exc
        alpha = np.linalg.solve(lower.T, np.linalg.solve(lower, train_y))
        query_train = self._kernel(query_x, train_x)
        mean_normalized = query_train @ alpha
        projected = np.linalg.solve(lower, query_train.T)
        latent_variance = np.maximum(
            self.model.signal_std**2
            - np.sum(projected * projected, axis=0),
            0.0,
        )
        predictive_variance = latent_variance + self.model.noise_std**2
        mean = query_prior + target_std * mean_normalized
        std = target_std * np.sqrt(predictive_variance)
        probability = _normal_cdf(
            (mean - self.model.severity_threshold) / np.maximum(std, 1e-9)
        )

        credible = probability >= self.model.gap_probability_cutoff
        weights = np.where(credible, probability, 0.0)
        weight_sum = float(np.sum(weights))
        centroid = None
        if weight_sum > 1e-12:
            centroid = np.sum(
                self.query_coords * weights[:, None], axis=0
            ) / weight_sum
        area = float(np.mean(credible))
        direction = self._direction(centroid, area)
        peak = self.query_coords[int(np.argmax(mean))]
        return Prediction(
            query_coords=self.query_coords.copy(),
            mean=mean,
            std=std,
            probability=probability,
            prior_mean=query_prior,
            prior_kind=prior_kind,
            centroid=None if centroid is None else np.asarray(centroid),
            peak=np.asarray(peak),
            direction=direction,
            gap_area_fraction=area,
            maximum_gap_probability=float(np.max(probability)),
            observation_count=len(coordinates),
        )

    def _direction(
        self, centroid: Optional[np.ndarray], gap_area_fraction: float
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
            return "right" if offset[0] > 0 else "left"
        return "top" if offset[1] > 0 else "bottom"


class ScanPlotter:
    """Live and saved diagnostics that never control the scan state."""

    def __init__(
        self,
        config: ClientConfig,
        model: ModelConfig,
        vertices: np.ndarray,
        query_coords: np.ndarray,
    ):
        self.enabled = bool(config.plot_enabled)
        self.live = bool(config.live_plot_enabled)
        self.update_interval_s = float(config.plot_update_interval_s)
        self.last_draw_time = 0.0
        self.plt = None
        self.figure = None
        if not self.enabled:
            return
        try:
            import matplotlib.pyplot as plt

            self.plt = plt
            if self.live:
                plt.ion()
            self.figure, axes = plt.subplots(
                2, 2, figsize=(12, 10), constrained_layout=True
            )
            self.route_axis = axes[0, 0]
            self.measured_axis = axes[0, 1]
            self.mean_axis = axes[1, 0]
            self.probability_axis = axes[1, 1]

            xmin, xmax, ymin, ymax = config.bounds
            for axis in axes.ravel():
                axis.set_xlim(xmin, xmax)
                axis.set_ylim(ymin, ymax)
                axis.set_aspect("equal", adjustable="box")
                axis.set_xlabel("X (mm)")
                axis.set_ylabel("Y (mm)")

            self.route_axis.plot(
                vertices[:, 0],
                vertices[:, 1],
                color="0.75",
                linewidth=1.0,
                label="planned spiral",
            )
            (self.actual_line,) = self.route_axis.plot(
                [], [], color="tab:blue", linewidth=1.5, label="measured path"
            )
            self.current_point = self.route_axis.scatter(
                [], [], c="red", s=35, zorder=3, label="current position"
            )
            self.route_axis.set_title(
                f"Stage route (pitch={config.spiral_pitch_mm:g} mm)"
            )
            self.route_axis.legend(loc="upper right", fontsize=8)

            self.measured_scatter = self.measured_axis.scatter(
                [], [], c=[], cmap="magma", s=14, vmin=0.0, vmax=4.0
            )
            self.figure.colorbar(
                self.measured_scatter,
                ax=self.measured_axis,
                label="Measured severity",
            )
            self.measured_axis.set_title("Measured severity (0 samples)")

            x_values = np.unique(query_coords[:, 0])
            y_values = np.unique(query_coords[:, 1])
            self.grid_shape = (len(y_values), len(x_values))
            extent = [xmin, xmax, ymin, ymax]
            initial = np.zeros(self.grid_shape, dtype=np.float64)
            self.mean_image = self.mean_axis.imshow(
                initial,
                origin="lower",
                extent=extent,
                cmap="magma",
                vmin=0.0,
                vmax=max(4.0, 2.0 * model.severity_threshold),
                interpolation="nearest",
            )
            self.figure.colorbar(
                self.mean_image,
                ax=self.mean_axis,
                label="Predicted severity mean",
            )
            self.mean_axis.set_title("GP severity mean (waiting for checkpoint)")

            self.probability_image = self.probability_axis.imshow(
                initial,
                origin="lower",
                extent=extent,
                cmap="viridis",
                vmin=0.0,
                vmax=1.0,
                interpolation="nearest",
            )
            self.figure.colorbar(
                self.probability_image,
                ax=self.probability_axis,
                label="P(severity > threshold)",
            )
            self.centroid_point = self.probability_axis.scatter(
                [], [], c="white", marker="x", s=100, linewidths=2.0
            )
            self.probability_axis.set_title(
                "GP gap probability (waiting for checkpoint)"
            )
            self.figure.suptitle("Online THz air-gap scan")
            self._draw(force=True)
        except Exception as exc:
            self._disable(exc)

    def _disable(self, exc: BaseException) -> None:
        print(f"Plotting disabled after error: {type(exc).__name__}: {exc}")
        self.enabled = False

    def _draw(self, force: bool = False) -> None:
        if not self.enabled or self.figure is None:
            return
        now = time.monotonic()
        if not force and (
            not self.live or now - self.last_draw_time < self.update_interval_s
        ):
            return
        self.figure.canvas.draw_idle()
        self.figure.canvas.flush_events()
        if self.live and self.plt is not None:
            self.plt.show(block=False)
            self.plt.pause(0.001)
        self.last_draw_time = now

    def update_measurements(
        self, coordinates: np.ndarray, severity: np.ndarray
    ) -> None:
        if not self.enabled:
            return
        try:
            coordinates = np.asarray(coordinates, dtype=np.float64)
            severity = np.asarray(severity, dtype=np.float64)
            if len(coordinates) == 0:
                return
            self.actual_line.set_data(coordinates[:, 0], coordinates[:, 1])
            self.current_point.set_offsets(coordinates[-1:])
            self.measured_scatter.set_offsets(coordinates)
            self.measured_scatter.set_array(severity)
            low, high = np.quantile(severity, [0.02, 0.98])
            if high - low < 1e-6:
                high = low + 1.0
            self.measured_scatter.set_clim(float(low), float(high))
            self.measured_axis.set_title(
                f"Measured severity ({len(coordinates)} samples)"
            )
            self._draw(force=False)
        except Exception as exc:
            self._disable(exc)

    def update_prediction(
        self, prediction: Prediction, distance_mm: float
    ) -> None:
        if not self.enabled:
            return
        try:
            mean = np.asarray(prediction.mean).reshape(self.grid_shape)
            probability = np.asarray(prediction.probability).reshape(
                self.grid_shape
            )
            self.mean_image.set_data(mean)
            low, high = np.quantile(mean, [0.02, 0.98])
            if high - low < 1e-6:
                high = low + 1.0
            self.mean_image.set_clim(float(low), float(high))
            self.probability_image.set_data(probability)
            if prediction.centroid is None:
                self.centroid_point.set_offsets(np.empty((0, 2)))
            else:
                self.centroid_point.set_offsets(
                    np.asarray(prediction.centroid).reshape(1, 2)
                )
            self.mean_axis.set_title(
                f"GP severity mean at {distance_mm:.1f} mm"
            )
            self.probability_axis.set_title(
                f"Gap probability: {prediction.direction}, "
                f"peak={prediction.maximum_gap_probability:.3f}"
            )
            self._draw(force=True)
        except Exception as exc:
            self._disable(exc)

    def finalize(self, output_path: Path) -> Optional[Path]:
        if not self.enabled or self.figure is None:
            return None
        try:
            output_path = Path(output_path)
            output_path.parent.mkdir(parents=True, exist_ok=True)
            self._draw(force=True)
            self.figure.savefig(output_path, dpi=160, bbox_inches="tight")
            if self.live and self.plt is not None:
                self.plt.show(block=False)
                self.plt.pause(0.001)
            elif self.plt is not None:
                self.plt.close(self.figure)
            return output_path.resolve()
        except Exception as exc:
            self._disable(exc)
            return None


class _MoveWorker:
    def __init__(
        self, server_url: str, target: np.ndarray, timeout_s: float
    ):
        self.error: Optional[BaseException] = None
        self.thread = threading.Thread(
            target=self._run,
            args=(server_url, np.asarray(target, dtype=np.float64), timeout_s),
            daemon=True,
        )
        self.thread.start()

    def _run(
        self, server_url: str, target: np.ndarray, timeout_s: float
    ) -> None:
        try:
            session = requests.Session()
            session.trust_env = False
            response = session.post(
                f"{server_url}/move",
                json={"x": float(target[0]), "y": float(target[1])},
                timeout=timeout_s,
            )
            response.raise_for_status()
        except BaseException as exc:
            self.error = exc

    def raise_if_failed(self) -> None:
        if self.error is not None:
            raise AirGapClientError(f"Stage move request failed: {self.error}")


class HTTPStageTHzClient:
    """Adapter for the existing Windows Flask stage/THz server."""

    def __init__(self, config: ClientConfig):
        self.config = config
        self.session = requests.Session()
        # Private stage-server traffic must not be routed through an HTTP proxy.
        self.session.trust_env = False

    def initialize(self) -> None:
        if self.config.allow_ready_init_fallback:
            try:
                self._verify_devices_ready()
            except Exception:
                pass
            else:
                print(
                    "[INFO] Stage, pulse, and time-axis endpoints are already "
                    "ready; skipping duplicate /init."
                )
                return

        try:
            response = self.session.post(
                f"{self.config.server_url}/init",
                json={
                    "ip": self.config.thz_ip,
                    "port": self.config.thz_port,
                },
                timeout=self.config.request_timeout_s,
            )
        except requests.RequestException as exc:
            raise AirGapClientError(
                f"Stage /init request failed: {exc}"
            ) from exc

        if response.ok:
            self._wait_for_initialization()
            return

        init_error = self._http_error_details("Stage /init", response)
        if not self.config.allow_ready_init_fallback:
            raise AirGapClientError(init_error)

        # The legacy client ignored /init failures. Some deployments return
        # HTTP 500 when the singleton stage/THz objects are already open, so
        # continue only after all read-only device endpoints prove usable.
        self._wait_for_initialization()
        try:
            self._verify_devices_ready()
        except Exception as probe_error:
            raise AirGapClientError(
                f"{init_error}; device readiness check also failed: "
                f"{probe_error}"
            ) from probe_error

        print(
            f"[WARN] {init_error}; /position, /pulse, and /time_axis are "
            "usable, so the devices are being treated as already initialized."
        )

    def _wait_for_initialization(self) -> None:
        if self.config.initialization_settle_s > 0:
            time.sleep(self.config.initialization_settle_s)

    @staticmethod
    def _http_error_details(operation: str, response) -> str:
        body = " ".join(response.text.strip().split())
        if len(body) > 500:
            body = body[:497] + "..."
        suffix = f": {body}" if body else ""
        return f"{operation} returned HTTP {response.status_code}{suffix}"

    def _verify_devices_ready(self) -> None:
        self.get_position()
        pulse = self.get_pulse()
        time_axis = self.get_time_axis()
        if len(pulse) != len(time_axis):
            raise AirGapClientError(
                "Pulse and time-axis lengths do not match during readiness "
                f"check ({len(pulse)} != {len(time_axis)})"
            )

    def get_pulse(self) -> np.ndarray:
        response = self.session.get(
            f"{self.config.server_url}/pulse",
            timeout=self.config.request_timeout_s,
        )
        response.raise_for_status()
        pulse = np.asarray(response.json().get("pulse", []), dtype=np.float64)
        if pulse.ndim != 1 or len(pulse) == 0 or not np.all(np.isfinite(pulse)):
            raise AirGapClientError("Stage server returned an invalid THz pulse")
        return pulse

    def get_time_axis(self) -> np.ndarray:
        response = self.session.get(
            f"{self.config.server_url}/time_axis",
            timeout=self.config.request_timeout_s,
        )
        response.raise_for_status()
        axis = np.asarray(
            response.json().get("time_axis", []), dtype=np.float64
        )
        if axis.ndim != 1 or len(axis) == 0 or not np.all(np.isfinite(axis)):
            raise AirGapClientError("Stage server returned an invalid time axis")
        return axis

    def get_position(self) -> np.ndarray:
        response = self.session.get(
            f"{self.config.server_url}/position",
            timeout=self.config.request_timeout_s,
        )
        response.raise_for_status()
        payload = response.json()
        position = np.asarray(
            [float(payload["x"]), float(payload["y"])], dtype=np.float64
        )
        self._validate_position(position, reported=True)
        return position

    def _validate_position(self, position: np.ndarray, reported: bool) -> None:
        position = np.asarray(position, dtype=np.float64)
        if position.shape != (2,) or not np.all(np.isfinite(position)):
            raise HardwareSafetyError("Invalid stage position")
        tolerance = self.config.position_tolerance_mm if reported else 0.0
        if np.any(position < self.config.soft_limit_min_mm - tolerance) or np.any(
            position > self.config.soft_limit_max_mm + tolerance
        ):
            kind = "Reported" if reported else "Requested"
            raise HardwareSafetyError(
                f"{kind} stage position {position.tolist()} exceeds soft limits"
            )

    def _start_move(self, target: np.ndarray) -> tuple[_MoveWorker, float]:
        target = np.asarray(target, dtype=np.float64)
        self._validate_position(target, reported=False)
        deadline = time.monotonic() + self.config.segment_timeout_s
        worker = _MoveWorker(
            self.config.server_url,
            target,
            self.config.segment_timeout_s + self.config.request_timeout_s,
        )
        return worker, deadline

    def _finish_move(
        self, worker: _MoveWorker, deadline: float, target: np.ndarray
    ) -> None:
        remaining = max(0.0, deadline - time.monotonic())
        worker.thread.join(remaining)
        if worker.thread.is_alive():
            raise AirGapClientError(
                f"Stage move did not finish before timeout at {target.tolist()}"
            )
        worker.raise_if_failed()

    def move_to(self, target: np.ndarray) -> None:
        target = np.asarray(target, dtype=np.float64)
        if np.linalg.norm(self.get_position() - target) <= self.config.position_tolerance_mm:
            return
        worker, deadline = self._start_move(target)
        while True:
            worker.raise_if_failed()
            position = self.get_position()
            if np.linalg.norm(position - target) <= self.config.position_tolerance_mm:
                break
            if time.monotonic() >= deadline:
                raise AirGapClientError(
                    f"Stage did not reach target {target.tolist()}"
                )
            time.sleep(self.config.sample_poll_interval_s)
        self._finish_move(worker, deadline, target)

    def stream_move(
        self, target: np.ndarray
    ) -> Iterable[tuple[np.ndarray, np.ndarray]]:
        target = np.asarray(target, dtype=np.float64)
        if np.linalg.norm(self.get_position() - target) <= self.config.position_tolerance_mm:
            yield self.get_position(), self.get_pulse()
            return
        worker, deadline = self._start_move(target)
        while True:
            worker.raise_if_failed()
            before = self.get_position()
            pulse = self.get_pulse()
            after = self.get_position()
            position = (before + after) / 2.0
            self._validate_position(position, reported=True)
            yield position, pulse
            if np.linalg.norm(after - target) <= self.config.position_tolerance_mm:
                break
            if time.monotonic() >= deadline:
                raise AirGapClientError(
                    f"Stage did not reach target {target.tolist()}"
                )
            time.sleep(self.config.sample_poll_interval_s)
        self._finish_move(worker, deadline, target)


FeatureExtractor = Callable[
    [np.ndarray, np.ndarray, np.ndarray, ModelConfig], PointFeatures
]


class AirGapScanner:
    def __init__(
        self,
        model: ModelConfig,
        config: ClientConfig,
        feature_extractor: FeatureExtractor = compute_point_features,
        gp_mean_function: Optional[GPMeanFunction] = None,
    ):
        self.model = model
        self.config = config
        self.feature_extractor = feature_extractor
        self.gp_mean_function = gp_mean_function

    def run(self, hardware: StageTHzHardware) -> ScanResult:
        vertices = rectangular_spiral_vertices(
            self.config.bounds, self.config.spiral_pitch_mm
        )
        self._validate_route(vertices)
        events, full_distance = build_route_events(
            vertices, self.model.checkpoint_distance_mm
        )
        gp = OnlineSeverityGP(
            self.model,
            self.config.bounds,
            self.config.query_grid_spacing_mm,
        )
        plotter = ScanPlotter(
            self.config,
            self.model,
            vertices,
            gp.query_coords,
        )

        hardware.initialize()
        hardware.move_to(np.asarray([0.0, 0.0]))
        reference = hardware.get_pulse()
        time_axis = hardware.get_time_axis()
        if len(reference) != len(time_axis):
            raise AirGapClientError(
                "Reference waveform and time-axis lengths do not match"
            )
        hardware.move_to(vertices[0])

        coordinates: list[np.ndarray] = []
        waveforms: list[np.ndarray] = []
        amplitude_errors: list[float] = []
        phase_errors: list[float] = []
        severity: list[float] = []
        checkpoint_predictions: list[dict] = []
        previous_direction: Optional[str] = None
        stable_count = 0
        selected_prediction: Optional[Prediction] = None
        selected_distance = 0.0
        early_stopped = False
        rejected_coordinate_count = 0
        consecutive_route_rejections = 0

        while True:
            initial_position = hardware.get_position()
            initial_deviation = float(
                np.linalg.norm(initial_position - vertices[0])
            )
            if initial_deviation <= self.config.route_sample_tolerance_mm:
                break
            rejected_coordinate_count += 1
            consecutive_route_rejections += 1
            print(
                "[WARN] Ignoring initial stage coordinate "
                f"{initial_position.tolist()}: {initial_deviation:.3f} mm "
                f"from route start {vertices[0].tolist()}"
            )
            if (
                consecutive_route_rejections
                >= self.config.max_consecutive_route_rejections
            ):
                raise HardwareSafetyError(
                    "Stage repeatedly failed to report the commanded route "
                    "start"
                )
            time.sleep(self.config.sample_poll_interval_s)
        consecutive_route_rejections = 0

        self._append_sample(
            initial_position,
            hardware.get_pulse(),
            reference,
            time_axis,
            coordinates,
            waveforms,
            amplitude_errors,
            phase_errors,
            severity,
            force=True,
        )
        plotter.update_measurements(
            np.asarray(coordinates), np.asarray(severity)
        )

        segment_start = vertices[0].copy()
        for event in events:
            for position, pulse in hardware.stream_move(event.point):
                route_deviation = point_to_segment_distance(
                    position, segment_start, event.point
                )
                if route_deviation > self.config.route_sample_tolerance_mm:
                    rejected_coordinate_count += 1
                    consecutive_route_rejections += 1
                    if (
                        rejected_coordinate_count <= 5
                        or rejected_coordinate_count % 10 == 0
                    ):
                        print(
                            "[WARN] Ignoring off-route stage coordinate "
                            f"{np.asarray(position).tolist()}: "
                            f"{route_deviation:.3f} mm from commanded segment "
                            f"{segment_start.tolist()} -> {event.point.tolist()}"
                        )
                    if (
                        consecutive_route_rejections
                        >= self.config.max_consecutive_route_rejections
                    ):
                        raise HardwareSafetyError(
                            "Stage repeatedly reported coordinates away from "
                            "the commanded route"
                        )
                    continue
                consecutive_route_rejections = 0
                accepted = self._append_sample(
                    position,
                    pulse,
                    reference,
                    time_axis,
                    coordinates,
                    waveforms,
                    amplitude_errors,
                    phase_errors,
                    severity,
                    force=False,
                )
                if accepted:
                    plotter.update_measurements(
                        np.asarray(coordinates), np.asarray(severity)
                    )
            segment_start = event.point.copy()
            if not event.is_checkpoint:
                continue

            prediction = gp.predict(
                np.asarray(coordinates),
                np.asarray(severity),
                mean_function=self.gp_mean_function,
            )
            summary = prediction.summary(event.distance_mm)
            candidate = (
                event.distance_mm >= self.model.stop_minimum_distance_mm
                and prediction.direction in ACTION_DIRECTIONS
                and max(severity) > self.model.severity_threshold
                and prediction.maximum_gap_probability
                >= self.model.stop_peak_probability
            )
            if candidate and prediction.direction == previous_direction:
                stable_count += 1
            elif candidate:
                stable_count = 1
            else:
                stable_count = 0
            previous_direction = prediction.direction if candidate else None
            summary["early_stop_candidate"] = bool(candidate)
            summary["stable_checkpoint_count"] = int(stable_count)
            checkpoint_predictions.append(summary)
            selected_prediction = prediction
            selected_distance = event.distance_mm
            plotter.update_prediction(prediction, event.distance_mm)

            if (
                self.config.early_stop_enabled
                and not event.is_final
                and stable_count >= self.model.stop_stable_checkpoints
            ):
                early_stopped = True
                break

        if selected_prediction is None:
            raise AirGapClientError("No GP checkpoint prediction was produced")

        data_file = self._save_scan(
            vertices=vertices,
            coordinates=np.asarray(coordinates),
            waveforms=np.asarray(waveforms),
            reference=reference,
            time_axis=time_axis,
            amplitude_errors=np.asarray(amplitude_errors),
            phase_errors=np.asarray(phase_errors),
            severity=np.asarray(severity),
            prediction=selected_prediction,
            checkpoint_predictions=checkpoint_predictions,
            selected_distance=selected_distance,
            full_distance=full_distance,
            early_stopped=early_stopped,
            rejected_coordinate_count=rejected_coordinate_count,
        )
        plot_file = plotter.finalize(
            data_file.with_name(f"{data_file.stem}_diagnostic.png")
        )

        returned_home = False
        if self.config.return_home:
            hardware.move_to(np.asarray([0.0, 0.0]))
            returned_home = True
        return ScanResult(
            prediction=selected_prediction,
            data_file=data_file,
            plot_file=plot_file,
            distance_mm=selected_distance,
            full_route_distance_mm=full_distance,
            early_stopped=early_stopped,
            returned_home=returned_home,
            rejected_coordinate_count=rejected_coordinate_count,
            checkpoint_predictions=checkpoint_predictions,
            model=self.model,
            config=self.config,
        )

    def _validate_route(self, vertices: np.ndarray) -> None:
        if not np.all(np.isfinite(vertices)):
            raise HardwareSafetyError("Route contains non-finite coordinates")
        if np.any(vertices < self.config.soft_limit_min_mm) or np.any(
            vertices > self.config.soft_limit_max_mm
        ):
            raise HardwareSafetyError("Route exceeds configured stage limits")

    def _append_sample(
        self,
        position: np.ndarray,
        pulse: np.ndarray,
        reference: np.ndarray,
        time_axis: np.ndarray,
        coordinates: list[np.ndarray],
        waveforms: list[np.ndarray],
        amplitude_errors: list[float],
        phase_errors: list[float],
        severity: list[float],
        force: bool,
    ) -> bool:
        position = np.asarray(position, dtype=np.float64).reshape(-1)
        if position.shape != (2,) or not np.all(np.isfinite(position)):
            raise HardwareSafetyError("Invalid measured stage coordinate")
        if np.any(position < self.config.soft_limit_min_mm) or np.any(
            position > self.config.soft_limit_max_mm
        ):
            raise HardwareSafetyError("Measured coordinate exceeds stage limits")
        if coordinates and not force:
            if (
                np.linalg.norm(position - coordinates[-1])
                < self.config.minimum_sample_spacing_mm
            ):
                return False
        pulse = np.asarray(pulse, dtype=np.float64).reshape(-1)
        features = self.feature_extractor(
            pulse, reference, time_axis, self.model
        )
        coordinates.append(position.copy())
        waveforms.append(pulse.copy())
        amplitude_errors.append(float(features.amplitude_error_log))
        phase_errors.append(float(features.phase_error_log))
        severity.append(float(features.severity))
        return True

    def _save_scan(
        self,
        *,
        vertices: np.ndarray,
        coordinates: np.ndarray,
        waveforms: np.ndarray,
        reference: np.ndarray,
        time_axis: np.ndarray,
        amplitude_errors: np.ndarray,
        phase_errors: np.ndarray,
        severity: np.ndarray,
        prediction: Prediction,
        checkpoint_predictions: list[dict],
        selected_distance: float,
        full_distance: float,
        early_stopped: bool,
        rejected_coordinate_count: int,
    ) -> Path:
        self.config.output_dir.mkdir(parents=True, exist_ok=True)
        stamp = datetime.now(timezone.utc).strftime("%Y%m%dT%H%M%SZ")
        path = self.config.output_dir / f"airgap_spiral_{stamp}.npz"
        np.savez_compressed(
            path,
            time=np.asarray(time_axis, dtype=np.float64),
            coords=np.asarray(coordinates, dtype=np.float64),
            wfs=np.asarray(waveforms, dtype=np.float64),
            ref_start=np.asarray(reference, dtype=np.float64),
            amp_error_log=np.asarray(amplitude_errors, dtype=np.float64),
            phase_error_log=np.asarray(phase_errors, dtype=np.float64),
            combined_severity=np.asarray(severity, dtype=np.float64),
            route_vertices=np.asarray(vertices, dtype=np.float64),
            query_coords=prediction.query_coords.astype(np.float64),
            predicted_severity_mean=prediction.mean.astype(np.float64),
            predicted_severity_std=prediction.std.astype(np.float64),
            predicted_prior_mean=prediction.prior_mean.astype(np.float64),
            gp_prior_kind=prediction.prior_kind,
            predicted_gap_probability=prediction.probability.astype(
                np.float64
            ),
            selected_distance_mm=float(selected_distance),
            full_route_distance_mm=float(full_distance),
            early_stopped=int(early_stopped),
            rejected_coordinate_count=int(rejected_coordinate_count),
            model_config=json.dumps(self.model.serializable(), sort_keys=True),
            client_config=json.dumps(
                self.config.serializable(), sort_keys=True
            ),
            checkpoint_predictions=json.dumps(
                checkpoint_predictions, sort_keys=True
            ),
        )
        return path.resolve()


def load_configs() -> tuple[ModelConfig, ClientConfig]:
    artifact_path = Path(
        os.getenv("AIRGAP_MODEL_ARTIFACT", str(DEFAULT_MODEL_ARTIFACT))
    )
    model = ModelConfig.load(artifact_path)
    return model, ClientConfig.from_env(model)


class AirGapHTTPService:
    """HTTP-independent service shared by Flask and the built-in server."""

    def __init__(
        self,
        model: ModelConfig,
        config: ClientConfig,
        hardware_factory: Optional[Callable[[], StageTHzHardware]] = None,
        gp_mean_function_factory: Optional[GPMeanFunctionFactory] = None,
    ):
        self.model = model
        self.config = config
        self.hardware_factory = hardware_factory or (
            lambda: HTTPStageTHzClient(config)
        )
        self.gp_mean_function_factory = gp_mean_function_factory
        self.scan_lock = threading.Lock()

    def health(self) -> tuple[dict, int]:
        vertices = rectangular_spiral_vertices(
            self.config.bounds, self.config.spiral_pitch_mm
        )
        route_length = float(
            np.linalg.norm(np.diff(vertices, axis=0), axis=1).sum()
        )
        return (
            {
                "status": (
                    "ready" if self.config.hardware_enabled else "disabled"
                ),
                "hardware_enabled": self.config.hardware_enabled,
                "early_stop_enabled": self.config.early_stop_enabled,
                "plot_enabled": self.config.plot_enabled,
                "live_plot_enabled": self.config.live_plot_enabled,
                "stage_server_url": self.config.server_url,
                "scan_bounds_mm": list(self.config.bounds),
                "spiral_pitch_mm": self.config.spiral_pitch_mm,
                "full_route_distance_mm": route_length,
                "model": self.model.artifact_name,
                "force_prior_provider_configured": (
                    self.gp_mean_function_factory is not None
                ),
            },
            200,
        )

    def stage_connection(self) -> tuple[dict, int]:
        """Check the remote server without initializing or moving the stage."""
        try:
            position = self.hardware_factory().get_position()
            return (
                {
                    "status": "connected",
                    "stage_server_url": self.config.server_url,
                    "position_x_mm": float(position[0]),
                    "position_y_mm": float(position[1]),
                },
                200,
            )
        except Exception as exc:
            return (
                {
                    "status": "connection_failed",
                    "stage_server_url": self.config.server_url,
                    "error": str(exc),
                    "type": type(exc).__name__,
                },
                502,
            )

    def run_scan(self, supplied_token: str = "") -> tuple[dict, int]:
        if self.config.control_token and supplied_token != self.config.control_token:
            return {"error": "unauthorized"}, 401
        if not self.config.hardware_enabled:
            return (
                {
                    "error": "hardware movement is disabled",
                    "required_environment": "AIRGAP_ENABLE_STAGE=1",
                    "alternative_cli": "--enable-stage",
                },
                503,
            )
        if not self.scan_lock.acquire(blocking=False):
            return {"error": "an air-gap scan is already running"}, 409
        try:
            mean_function = (
                None
                if self.gp_mean_function_factory is None
                else self.gp_mean_function_factory()
            )
            scanner = AirGapScanner(
                self.model,
                self.config,
                gp_mean_function=mean_function,
            )
            result = scanner.run(self.hardware_factory())
            return result.response_payload(), 200
        except Exception as exc:
            traceback.print_exc()
            return {"error": str(exc), "type": type(exc).__name__}, 500
        finally:
            self.scan_lock.release()


def create_app(
    model: Optional[ModelConfig] = None,
    config: Optional[ClientConfig] = None,
    hardware_factory: Optional[Callable[[], StageTHzHardware]] = None,
    gp_mean_function_factory: Optional[GPMeanFunctionFactory] = None,
):
    """Create a module-level, legacy-compatible Flask application."""
    try:
        from flask import Flask, jsonify, request
    except ImportError as exc:
        raise RuntimeError("Flask is not installed") from exc

    if model is None or config is None:
        model, config = load_configs()
    service = AirGapHTTPService(
        model,
        config,
        hardware_factory,
        gp_mean_function_factory,
    )
    flask_app = Flask(__name__)

    @flask_app.route("/health", methods=["GET"])
    def health():
        payload, status = service.health()
        return jsonify(payload), status

    @flask_app.route("/stage_connection", methods=["GET"])
    def stage_connection():
        payload, status = service.stage_connection()
        return jsonify(payload), status

    @flask_app.route("/main1", methods=["GET", "POST"])
    def main1():
        payload, status = service.run_scan(
            request.headers.get("X-Airgap-Control-Token", "")
        )
        return jsonify(payload), status

    return flask_app


def _builtin_handler(service: AirGapHTTPService):
    class Handler(BaseHTTPRequestHandler):
        def _write_json(self, payload: dict, status: int) -> None:
            body = json.dumps(payload).encode("utf-8")
            self.send_response(status)
            self.send_header("Content-Type", "application/json; charset=utf-8")
            self.send_header("Content-Length", str(len(body)))
            self.end_headers()
            self.wfile.write(body)

        def _dispatch(self) -> None:
            path = urlparse(self.path).path
            if path == "/health":
                payload, status = service.health()
            elif path == "/stage_connection":
                payload, status = service.stage_connection()
            elif path == "/main1":
                payload, status = service.run_scan(
                    self.headers.get("X-Airgap-Control-Token", "")
                )
            else:
                payload, status = {"error": "not found"}, 404
            self._write_json(payload, status)

        def do_GET(self) -> None:
            self._dispatch()

        def do_POST(self) -> None:
            content_length = int(self.headers.get("Content-Length", "0"))
            if content_length:
                self.rfile.read(content_length)
            self._dispatch()

    return Handler


def run_builtin_server(model: ModelConfig, config: ClientConfig) -> None:
    service = AirGapHTTPService(model, config)
    server_class = HTTPServer if config.live_plot_enabled else ThreadingHTTPServer
    server = server_class(
        (config.listen_host, config.listen_port), _builtin_handler(service)
    )
    print(
        f"Built-in HTTP service listening on "
        f"http://{config.listen_host}:{config.listen_port}"
    )
    try:
        server.serve_forever()
    except KeyboardInterrupt:
        print("Stopping built-in HTTP service.")
    finally:
        server.server_close()


def _module_flask_app():
    try:
        return create_app()
    except RuntimeError as exc:
        if str(exc) == "Flask is not installed":
            return None
        raise


# Preserve ``air_gap_client:app`` for Flask CLI and WSGI launchers.
app = _module_flask_app() if __name__ != "__main__" else None


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument(
        "--enable-stage",
        action="store_true",
        help="Explicitly allow /main1 to send stage movement commands.",
    )
    parser.add_argument(
        "--enable-early-stop",
        action="store_true",
        help="Enable the retrospective GP early-stop policy.",
    )
    parser.add_argument(
        "--no-live-plot",
        action="store_true",
        help="Save the diagnostic PNG without opening a GUI window.",
    )
    parser.add_argument(
        "--builtin-http",
        action="store_true",
        help="Use the Python built-in HTTP server even when Flask is installed.",
    )
    parser.add_argument(
        "--stage-server-url",
        help="Override the Windows hardware server URL for this run.",
    )
    parser.add_argument(
        "--spiral-pitch-mm",
        type=float,
        help="Override AIRGAP_SPIRAL_PITCH_MM for this process.",
    )
    args = parser.parse_args()

    model, config = load_configs()
    if args.enable_stage:
        config = replace(config, hardware_enabled=True)
    if args.enable_early_stop:
        config = replace(config, early_stop_enabled=True)
    if args.no_live_plot:
        config = replace(config, live_plot_enabled=False)
    if args.stage_server_url:
        config = replace(
            config, server_url=args.stage_server_url.rstrip("/")
        )
    if args.spiral_pitch_mm is not None:
        config = replace(config, spiral_pitch_mm=args.spiral_pitch_mm)
    config.validate()

    route_vertices = rectangular_spiral_vertices(
        config.bounds, config.spiral_pitch_mm
    )
    route_length = float(
        np.linalg.norm(np.diff(route_vertices, axis=0), axis=1).sum()
    )

    print(f"Model artifact: {model.artifact_path}")
    print(f"Stage server: {config.server_url}")
    print(f"Hardware movement enabled: {config.hardware_enabled}")
    print(f"Early stopping enabled: {config.early_stop_enabled}")
    print(f"Plotting enabled: {config.plot_enabled}")
    print(f"Live plotting enabled: {config.live_plot_enabled}")
    print(f"Scan bounds (mm): {config.bounds}")
    print(f"Spiral pitch (mm): {config.spiral_pitch_mm}")
    print(f"Full planned route (mm): {route_length:.3f}")
    print(f"Output coordinate transform: {config.output_coordinate_transform}")
    if not config.hardware_enabled:
        print(
            "Stage movement is disabled. Use --enable-stage or set "
            "AIRGAP_ENABLE_STAGE=1 after checking the stage limits."
        )

    if not args.builtin_http:
        try:
            flask_app = create_app(model, config)
        except RuntimeError as exc:
            if str(exc) != "Flask is not installed":
                raise
            print("Flask is not installed; using the built-in HTTP server.")
        else:
            print(
                f"Flask service listening on "
                f"http://{config.listen_host}:{config.listen_port}"
            )
            flask_app.run(
                host=config.listen_host,
                port=config.listen_port,
                # GUI backends require plotting from the main request thread.
                threaded=not config.live_plot_enabled,
            )
            return
    run_builtin_server(model, config)


if __name__ == "__main__":
    main()
