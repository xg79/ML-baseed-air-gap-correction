#!/usr/bin/env python3
"""Live outer-in THz client with two fixed-scale GPs and a force prior.

The legacy ``/main1`` endpoint and metre-valued ``x``/``y`` response keys are
preserved.  Early-stop logic is monitor-only in this version: the full route is
always completed.
"""

from __future__ import annotations

import argparse
import json
import math
import os
import threading
import time
import traceback
from concurrent.futures import ThreadPoolExecutor
from dataclasses import asdict, dataclass, replace
from datetime import datetime, timezone
from http.server import BaseHTTPRequestHandler, HTTPServer, ThreadingHTTPServer
from pathlib import Path
from typing import Callable, Iterable, Optional, Protocol, Tuple
from urllib.parse import urlparse

import numpy as np
import requests

from amplitude_phase_model import (
    AmplitudePhaseModelConfig,
    AmplitudePhasePrediction,
    ForcePriorManager,
    ForcePriorResult,
    ForcePriorRuntimeConfig,
    OnlineAmplitudePhaseGP,
    PointFeatures,
    compute_point_features,
)


HERE = Path(__file__).resolve().parent
DEFAULT_MODEL_ARTIFACT = HERE / "amplitude_phase_force_prior_v1.json"
ACTION_DIRECTIONS = {"left", "right", "top", "bottom", "global"}


class AirGapClientError(RuntimeError):
    pass


class HardwareSafetyError(AirGapClientError):
    pass


def env_bool(name: str, default: bool = False) -> bool:
    raw = os.getenv(name)
    if raw is None:
        return default
    return raw.strip().lower() in {"1", "true", "yes", "on"}


@dataclass(frozen=True)
class ClientConfig:
    server_url: str
    thz_ip: str
    thz_port: int
    output_dir: Path
    hardware_enabled: bool
    return_home: bool
    scan_x_min_mm: float
    scan_x_max_mm: float
    scan_y_min_mm: float
    scan_y_max_mm: float
    soft_limit_min_mm: float
    soft_limit_max_mm: float
    spiral_pitch_mm: float
    query_grid_spacing_mm: float
    monitor_update_distance_mm: float
    minimum_sample_spacing_mm: float
    position_tolerance_mm: float
    segment_timeout_s: float
    request_timeout_s: float
    sample_poll_interval_s: float
    route_sample_tolerance_mm: float
    max_consecutive_route_rejections: int
    initialization_settle_s: float
    contact_wait_timeout_s: float
    allow_ready_init_fallback: bool
    control_token: str
    listen_host: str
    listen_port: int
    plot_enabled: bool
    live_plot_enabled: bool
    plot_update_interval_s: float
    output_coordinate_transform: str
    force: ForcePriorRuntimeConfig

    @classmethod
    def from_env(
        cls, model: AmplitudePhaseModelConfig
    ) -> "ClientConfig":
        transform = (
            (
                float(os.getenv("AIRGAP_FORCE_TO_STAGE_XX", "1")),
                float(os.getenv("AIRGAP_FORCE_TO_STAGE_XY", "0")),
            ),
            (
                float(os.getenv("AIRGAP_FORCE_TO_STAGE_YX", "0")),
                float(os.getenv("AIRGAP_FORCE_TO_STAGE_YY", "-1")),
            ),
        )
        config = cls(
            server_url=os.getenv(
                "AIRGAP_STAGE_SERVER_URL", "http://192.170.10.10:5000"
            ).rstrip("/"),
            thz_ip=os.getenv("AIRGAP_THZ_IP", "127.0.0.1"),
            thz_port=int(os.getenv("AIRGAP_THZ_PORT", "8001")),
            output_dir=Path(
                os.getenv(
                    "AIRGAP_OUTPUT_DIR",
                    str(HERE / "airgap_force_prior_runs"),
                )
            ).expanduser(),
            hardware_enabled=env_bool("AIRGAP_ENABLE_STAGE", False),
            return_home=env_bool("AIRGAP_RETURN_HOME", True),
            scan_x_min_mm=float(os.getenv("AIRGAP_SCAN_X_MIN_MM", "-11")),
            scan_x_max_mm=float(os.getenv("AIRGAP_SCAN_X_MAX_MM", "11")),
            scan_y_min_mm=float(os.getenv("AIRGAP_SCAN_Y_MIN_MM", "-11")),
            scan_y_max_mm=float(os.getenv("AIRGAP_SCAN_Y_MAX_MM", "11")),
            soft_limit_min_mm=float(
                os.getenv("AIRGAP_STAGE_SOFT_MIN_MM", "-14.5")
            ),
            soft_limit_max_mm=float(
                os.getenv("AIRGAP_STAGE_SOFT_MAX_MM", "14.5")
            ),
            spiral_pitch_mm=float(
                os.getenv("AIRGAP_SPIRAL_PITCH_MM", str(model.route_pitch_mm))
            ),
            query_grid_spacing_mm=float(
                os.getenv("AIRGAP_QUERY_GRID_SPACING_MM", "0.5")
            ),
            monitor_update_distance_mm=float(
                os.getenv(
                    "AIRGAP_GP_MONITOR_UPDATE_DISTANCE_MM",
                    str(model.monitor_update_distance_mm),
                )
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
            route_sample_tolerance_mm=float(
                os.getenv("AIRGAP_ROUTE_SAMPLE_TOLERANCE_MM", "0.75")
            ),
            max_consecutive_route_rejections=int(
                os.getenv("AIRGAP_MAX_CONSECUTIVE_ROUTE_REJECTIONS", "20")
            ),
            initialization_settle_s=float(
                os.getenv("AIRGAP_INITIALIZATION_SETTLE_S", "2")
            ),
            contact_wait_timeout_s=float(
                os.getenv("AIRGAP_CONTACT_WAIT_TIMEOUT_S", "60")
            ),
            allow_ready_init_fallback=env_bool(
                "AIRGAP_ALLOW_READY_INIT_FALLBACK", True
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
            force=ForcePriorRuntimeConfig(
                enabled=env_bool("AIRGAP_ENABLE_FORCE_PRIOR", True),
                topic=os.getenv(
                    "AIRGAP_FORCE_TOPIC",
                    "/cartesian_wrench_tool_biased/wrench/force",
                ),
                lookback_s=float(
                    os.getenv("AIRGAP_FORCE_LOOKBACK_S", "8")
                ),
                settle_wait_s=float(
                    os.getenv("AIRGAP_FORCE_SETTLE_WAIT_S", "0.2")
                ),
                maximum_contact_age_s=float(
                    os.getenv("AIRGAP_FORCE_MAX_CONTACT_AGE_S", "5")
                ),
                minimum_xy_snr=float(
                    os.getenv("AIRGAP_FORCE_MIN_XY_SNR", "2.0")
                ),
                minimum_direction_concentration=float(
                    os.getenv("AIRGAP_FORCE_MIN_DIRECTION_CONCENTRATION", "0.9")
                ),
                gap_direction_sign=float(
                    os.getenv("AIRGAP_FORCE_GAP_DIRECTION_SIGN", "-1")
                ),
                sensor_to_stage_xy=transform,
                acquisition_timeout_s=float(
                    os.getenv("AIRGAP_FORCE_ACQUISITION_TIMEOUT_S", "1.5")
                ),
                retry_interval_s=float(
                    os.getenv("AIRGAP_FORCE_RETRY_INTERVAL_S", "0.05")
                ),
                maximum_sample_age_s=float(
                    os.getenv("AIRGAP_FORCE_MAX_SAMPLE_AGE_S", "0.5")
                ),
                minimum_z_derivative_score=float(
                    os.getenv("AIRGAP_FORCE_MIN_Z_DERIVATIVE_SCORE", "6")
                ),
            ),
        )
        config.validate()
        return config

    @property
    def bounds(self) -> Tuple[float, float, float, float]:
        return (
            self.scan_x_min_mm,
            self.scan_x_max_mm,
            self.scan_y_min_mm,
            self.scan_y_max_mm,
        )

    def validate(self) -> None:
        if not self.scan_x_min_mm < self.scan_x_max_mm:
            raise ValueError("Invalid X scan bounds")
        if not self.scan_y_min_mm < self.scan_y_max_mm:
            raise ValueError("Invalid Y scan bounds")
        if not self.soft_limit_min_mm < self.soft_limit_max_mm:
            raise ValueError("Invalid stage soft limits")
        for value in self.bounds:
            if not self.soft_limit_min_mm <= value <= self.soft_limit_max_mm:
                raise HardwareSafetyError(
                    "Scan bound %.3f mm exceeds stage soft limits" % value
                )
        positive = (
            self.spiral_pitch_mm,
            self.query_grid_spacing_mm,
            self.monitor_update_distance_mm,
            self.minimum_sample_spacing_mm,
            self.position_tolerance_mm,
            self.segment_timeout_s,
            self.request_timeout_s,
            self.route_sample_tolerance_mm,
            self.contact_wait_timeout_s,
        )
        if min(positive) <= 0.0:
            raise ValueError("Client distances and timeouts must be positive")
        if self.sample_poll_interval_s < 0.0:
            raise ValueError("Sample poll interval cannot be negative")
        if self.max_consecutive_route_rejections <= 0:
            raise ValueError("Route rejection limit must be positive")
        if self.output_coordinate_transform not in {
            "legacy_x_neg_y",
            "identity",
        }:
            raise ValueError("Invalid output coordinate transform")
        force_transform = np.asarray(
            self.force.sensor_to_stage_xy, dtype=np.float64
        )
        if abs(float(np.linalg.det(force_transform))) < 1e-9:
            raise ValueError("Force-to-stage transform is singular")
        if self.force.minimum_xy_snr < 0.0:
            raise ValueError("Force minimum SNR cannot be negative")
        if not 0.0 <= self.force.minimum_direction_concentration <= 1.0:
            raise ValueError("Force direction concentration must be in [0,1]")
        if self.force.acquisition_timeout_s < 0.0:
            raise ValueError("Force acquisition timeout cannot be negative")
        if self.force.retry_interval_s <= 0.0:
            raise ValueError("Force retry interval must be positive")
        if self.force.maximum_sample_age_s <= 0.0:
            raise ValueError("Maximum force sample age must be positive")
        if self.force.minimum_z_derivative_score < 0.0:
            raise ValueError("Minimum Fz derivative score cannot be negative")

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
    ) -> Iterable[Tuple[np.ndarray, np.ndarray]]:
        ...


class _MoveWorker:
    def __init__(
        self, server_url: str, target: np.ndarray, timeout_s: float
    ):
        self.error = None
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
                "%s/move" % server_url,
                json={"x": float(target[0]), "y": float(target[1])},
                timeout=timeout_s,
            )
            response.raise_for_status()
        except BaseException as exc:
            self.error = exc

    def raise_if_failed(self) -> None:
        if self.error is not None:
            raise AirGapClientError("Stage move request failed: %s" % self.error)


class HTTPStageTHzClient:
    """Adapter for the existing Windows Flask stage/THz server."""

    def __init__(self, config: ClientConfig):
        self.config = config
        self.session = requests.Session()
        self.session.trust_env = False

    def initialize(self) -> None:
        if self.config.allow_ready_init_fallback:
            try:
                self._verify_devices_ready()
            except Exception:
                pass
            else:
                print("[INFO] Stage and THz endpoints already ready; skipping /init")
                return
        try:
            response = self.session.post(
                "%s/init" % self.config.server_url,
                json={"ip": self.config.thz_ip, "port": self.config.thz_port},
                timeout=self.config.request_timeout_s,
            )
        except requests.RequestException as exc:
            raise AirGapClientError("Stage /init request failed: %s" % exc)
        if response.ok:
            self._wait_for_initialization()
            return
        init_error = self._http_error_details("Stage /init", response)
        if not self.config.allow_ready_init_fallback:
            raise AirGapClientError(init_error)
        self._wait_for_initialization()
        try:
            self._verify_devices_ready()
        except Exception as probe_error:
            raise AirGapClientError(
                "%s; device readiness check also failed: %s"
                % (init_error, probe_error)
            )
        print("[WARN] %s; treating devices as already initialized" % init_error)

    def _wait_for_initialization(self) -> None:
        if self.config.initialization_settle_s > 0.0:
            time.sleep(self.config.initialization_settle_s)

    @staticmethod
    def _http_error_details(operation: str, response) -> str:
        body = " ".join(response.text.strip().split())
        if len(body) > 500:
            body = body[:497] + "..."
        return "%s returned HTTP %d%s" % (
            operation,
            response.status_code,
            ": " + body if body else "",
        )

    def _verify_devices_ready(self) -> None:
        self.get_position()
        pulse = self.get_pulse()
        axis = self.get_time_axis()
        if len(pulse) != len(axis):
            raise AirGapClientError("Pulse and time-axis lengths do not match")

    def get_pulse(self) -> np.ndarray:
        response = self.session.get(
            "%s/pulse" % self.config.server_url,
            timeout=self.config.request_timeout_s,
        )
        response.raise_for_status()
        pulse = np.asarray(response.json().get("pulse", []), dtype=np.float64)
        if pulse.ndim != 1 or len(pulse) == 0 or not np.all(np.isfinite(pulse)):
            raise AirGapClientError("Stage server returned an invalid THz pulse")
        return pulse

    def get_time_axis(self) -> np.ndarray:
        response = self.session.get(
            "%s/time_axis" % self.config.server_url,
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
            "%s/position" % self.config.server_url,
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
        if position.shape != (2,) or not np.all(np.isfinite(position)):
            raise HardwareSafetyError("Invalid stage position")
        tolerance = self.config.position_tolerance_mm if reported else 0.0
        if np.any(position < self.config.soft_limit_min_mm - tolerance) or np.any(
            position > self.config.soft_limit_max_mm + tolerance
        ):
            raise HardwareSafetyError("Stage position exceeds soft limits")

    def _start_move(self, target: np.ndarray) -> Tuple[_MoveWorker, float]:
        target = np.asarray(target, dtype=np.float64)
        self._validate_position(target, reported=False)
        deadline = time.monotonic() + self.config.segment_timeout_s
        return (
            _MoveWorker(
                self.config.server_url,
                target,
                self.config.segment_timeout_s + self.config.request_timeout_s,
            ),
            deadline,
        )

    def _finish_move(
        self, worker: _MoveWorker, deadline: float, target: np.ndarray
    ) -> None:
        worker.thread.join(max(0.0, deadline - time.monotonic()))
        if worker.thread.is_alive():
            raise AirGapClientError(
                "Stage move timed out at %s" % target.tolist()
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
                raise AirGapClientError("Stage did not reach %s" % target.tolist())
            time.sleep(self.config.sample_poll_interval_s)
        self._finish_move(worker, deadline, target)

    def stream_move(
        self, target: np.ndarray
    ) -> Iterable[Tuple[np.ndarray, np.ndarray]]:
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
                raise AirGapClientError("Stage did not reach %s" % target.tolist())
            time.sleep(self.config.sample_poll_interval_s)
        self._finish_move(worker, deadline, target)


def rectangular_spiral_vertices(
    bounds: Tuple[float, float, float, float], pitch_mm: float
) -> np.ndarray:
    left, right, bottom, top = [float(value) for value in bounds]
    if pitch_mm <= 0.0:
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
    if abs(last[0] - center[0]) > tolerance and abs(last[1] - center[1]) > tolerance:
        vertices.append((float(center[0]), float(last[1])))
    if np.linalg.norm(np.asarray(vertices[-1]) - center) > tolerance:
        vertices.append(tuple(center))
    return np.asarray(vertices, dtype=np.float64)


def point_to_segment_distance(
    point: np.ndarray, start: np.ndarray, end: np.ndarray
) -> float:
    point = np.asarray(point, dtype=np.float64).reshape(2)
    start = np.asarray(start, dtype=np.float64).reshape(2)
    end = np.asarray(end, dtype=np.float64).reshape(2)
    delta = end - start
    squared = float(delta @ delta)
    if squared <= 1e-18:
        return float(np.linalg.norm(point - start))
    fraction = min(1.0, max(0.0, float((point - start) @ delta / squared)))
    return float(np.linalg.norm(point - (start + fraction * delta)))


def route_distance_at_point(
    point: np.ndarray,
    segment_start: np.ndarray,
    segment_end: np.ndarray,
    segment_start_distance: float,
) -> float:
    delta = segment_end - segment_start
    length = float(np.linalg.norm(delta))
    if length <= 1e-12:
        return float(segment_start_distance)
    fraction = float((np.asarray(point) - segment_start) @ delta / (length * length))
    return float(segment_start_distance + min(1.0, max(0.0, fraction)) * length)


class LiveUncertaintyPlotter:
    """Four-panel monitor; it never changes movement or stopping."""

    def __init__(
        self,
        config: ClientConfig,
        model: AmplitudePhaseModelConfig,
        vertices: np.ndarray,
        gp: OnlineAmplitudePhaseGP,
        force_prior: ForcePriorResult,
    ):
        self.enabled = bool(config.plot_enabled)
        self.live = bool(config.live_plot_enabled)
        self.update_interval_s = float(config.plot_update_interval_s)
        self.last_draw_time = 0.0
        self.figure = None
        self.plt = None
        self.force_prior = force_prior
        if not self.enabled:
            return
        try:
            import matplotlib.pyplot as plt
            from matplotlib.colors import ListedColormap

            self.plt = plt
            if self.live:
                plt.ion()
            self.figure, axes = plt.subplots(
                2, 2, figsize=(12, 10), constrained_layout=True
            )
            self.route_axis = axes[0, 0]
            self.decision_axis = axes[0, 1]
            self.amplitude_axis = axes[1, 0]
            self.phase_axis = axes[1, 1]
            xmin, xmax, ymin, ymax = config.bounds
            extent = [xmin, xmax, ymin, ymax]
            for axis in axes.ravel():
                axis.set_xlim(xmin, xmax)
                axis.set_ylim(ymin, ymax)
                axis.set_aspect("equal", adjustable="box")
                axis.set_xlabel("Stage X (mm)")
                axis.set_ylabel("Stage Y (mm)")
            self.route_axis.plot(
                vertices[:, 0], vertices[:, 1], color="0.75", linewidth=1.0
            )
            (self.actual_line,) = self.route_axis.plot(
                [], [], color="tab:blue", linewidth=1.5
            )
            self.current_point = self.route_axis.scatter([], [], c="red", s=35)
            if force_prior.active and force_prior.contact is not None:
                direction = np.asarray(
                    force_prior.contact.gap_direction_stage_xy, dtype=np.float64
                )
                self.route_axis.arrow(
                    0.0,
                    0.0,
                    7.0 * direction[0],
                    7.0 * direction[1],
                    color="tab:red",
                    width=0.15,
                    head_width=0.8,
                    length_includes_head=True,
                )
            self.route_axis.set_title(
                "Route | %s" % force_prior.status
            )

            initial = np.ones(gp.grid_shape, dtype=np.float64)
            self.decision_image = self.decision_axis.imshow(
                initial,
                origin="lower",
                extent=extent,
                cmap=ListedColormap(["#2166ac", "#000000", "#fdae61"]),
                vmin=0,
                vmax=2,
                interpolation="nearest",
            )
            colorbar = self.figure.colorbar(
                self.decision_image,
                ax=self.decision_axis,
                ticks=[0, 1, 2],
            )
            colorbar.ax.set_yticklabels(
                ["definite good", "uncertain", "definite air"]
            )
            self.centroid_point = self.decision_axis.scatter(
                [], [], c="white", marker="x", s=100, linewidths=2.0
            )
            self.decision_axis.set_title("Decision map: waiting for GP")

            self.amplitude_image = self.amplitude_axis.imshow(
                np.zeros(gp.grid_shape),
                origin="lower",
                extent=extent,
                cmap="viridis",
                vmin=0.0,
                interpolation="nearest",
            )
            self.figure.colorbar(
                self.amplitude_image,
                ax=self.amplitude_axis,
                label="beta_A * latent std_A",
            )
            self.amplitude_axis.set_title("Amplitude uncertainty half-width")
            self.phase_image = self.phase_axis.imshow(
                np.zeros(gp.grid_shape),
                origin="lower",
                extent=extent,
                cmap="viridis",
                vmin=0.0,
                interpolation="nearest",
            )
            self.figure.colorbar(
                self.phase_image,
                ax=self.phase_axis,
                label="beta_P * latent std_P",
            )
            self.phase_axis.set_title("Phase uncertainty half-width")
            status_detail = force_prior.reason if force_prior.reason else "direction prior applied"
            self.figure.suptitle(
                "%s | %s | EARLY STOP DISABLED"
                % (model.artifact_name, status_detail)
            )
            self._draw(force=True)
        except Exception as exc:
            self._disable(exc)

    def _disable(self, exc: BaseException) -> None:
        print("[WARN] Plotting disabled: %s: %s" % (type(exc).__name__, exc))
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

    def update_path(self, coordinates: np.ndarray) -> None:
        if not self.enabled or len(coordinates) == 0:
            return
        try:
            self.actual_line.set_data(coordinates[:, 0], coordinates[:, 1])
            self.current_point.set_offsets(coordinates[-1:])
            self._draw(force=False)
        except Exception as exc:
            self._disable(exc)

    def update_prediction(
        self,
        prediction: AmplitudePhasePrediction,
        distance_mm: float,
        candidate_stop: bool,
    ) -> None:
        if not self.enabled:
            return
        try:
            shape = self.decision_image.get_array().shape
            self.decision_image.set_data(prediction.decision_state.reshape(shape))
            amplitude_width = (
                prediction.amplitude.upper - prediction.amplitude.mean
            ).reshape(shape)
            phase_width = (
                prediction.phase.upper - prediction.phase.mean
            ).reshape(shape)
            self.amplitude_image.set_data(amplitude_width)
            self.phase_image.set_data(phase_width)
            for image, values in (
                (self.amplitude_image, amplitude_width),
                (self.phase_image, phase_width),
            ):
                high = float(np.quantile(values, 0.98))
                image.set_clim(0.0, max(high, 1e-6))
            if prediction.centroid is None:
                self.centroid_point.set_offsets(np.empty((0, 2)))
            else:
                self.centroid_point.set_offsets(
                    np.asarray(prediction.centroid).reshape(1, 2)
                )
            monitor = "WOULD STOP" if candidate_stop else "continue"
            self.decision_axis.set_title(
                "Decision: %s | uncertain=%.3f | monitor=%s"
                % (
                    prediction.direction,
                    prediction.uncertainty_fraction,
                    monitor,
                )
            )
            self.amplitude_axis.set_title(
                "Amplitude beta*std at %.1f mm" % distance_mm
            )
            self.phase_axis.set_title(
                "Phase beta*std at %.1f mm" % distance_mm
            )
            self._draw(force=True)
        except Exception as exc:
            self._disable(exc)

    def finalize(self, output_path: Path) -> Optional[Path]:
        if not self.enabled or self.figure is None:
            return None
        try:
            output_path.parent.mkdir(parents=True, exist_ok=True)
            self._draw(force=True)
            self.figure.savefig(output_path, dpi=160, bbox_inches="tight")
            if not self.live and self.plt is not None:
                self.plt.close(self.figure)
            return output_path.resolve()
        except Exception as exc:
            self._disable(exc)
            return None


class AsyncPredictionMonitor:
    """Compute GP updates off the stage polling thread."""

    def __init__(
        self,
        gp: OnlineAmplitudePhaseGP,
        force_prior: ForcePriorResult,
    ):
        self.gp = gp
        self.force_prior = force_prior
        self.executor = ThreadPoolExecutor(max_workers=1)
        self.future = None
        self.distance_mm = 0.0

    def submit(
        self,
        coordinates: np.ndarray,
        amplitude: np.ndarray,
        phase: np.ndarray,
        distance_mm: float,
    ) -> bool:
        if self.future is not None and not self.future.done():
            return False
        self.distance_mm = float(distance_mm)
        self.future = self.executor.submit(
            self.gp.predict,
            np.asarray(coordinates).copy(),
            np.asarray(amplitude).copy(),
            np.asarray(phase).copy(),
            self.force_prior,
        )
        return True

    def collect(self, wait: bool = False):
        if self.future is None:
            return None
        if not wait and not self.future.done():
            return None
        result = self.future.result()
        distance = self.distance_mm
        self.future = None
        return result, distance

    def close(self) -> None:
        self.executor.shutdown(wait=True)


FeatureExtractor = Callable[
    [np.ndarray, np.ndarray, np.ndarray, AmplitudePhaseModelConfig],
    PointFeatures,
]


@dataclass
class ScanResult:
    prediction: AmplitudePhasePrediction
    force_prior: ForcePriorResult
    data_file: Path
    plot_file: Optional[Path]
    distance_mm: float
    full_route_distance_mm: float
    contact_wait_s: float
    returned_home: bool
    rejected_coordinate_count: int
    monitor_predictions: list
    model: AmplitudePhaseModelConfig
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
        latest_monitor = self.monitor_predictions[-1]
        return {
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
            "output_coordinate_transform": self.config.output_coordinate_transform,
            "air_gap_detected": bool(detected),
            "actionable_direction": bool(
                self.prediction.direction in ACTION_DIRECTIONS
            ),
            "direction": self.prediction.direction,
            "gap_area_fraction": self.prediction.gap_area_fraction,
            "maximum_gap_probability": float(
                np.max(self.prediction.gap_probability)
            ),
            "uncertainty_fraction": self.prediction.uncertainty_fraction,
            "force_prior_active": self.force_prior.active,
            "force_prior_status": self.force_prior.status,
            "force_prior_reason": self.force_prior.reason,
            "force_gap_direction_stage_xy": None
            if self.force_prior.contact is None
            else list(self.force_prior.contact.gap_direction_stage_xy),
            "force_xy_snr": None
            if self.force_prior.contact is None
            else self.force_prior.contact.xy_jump_snr,
            "stop_candidate_monitor_only": bool(
                latest_monitor["candidate_stop"]
            ),
            "stopping_strategy": "uncertainty_fraction_monitor_only",
            "early_stopped": False,
            "scanned_distance_mm": self.distance_mm,
            "full_route_distance_mm": self.full_route_distance_mm,
            "contact_wait_s": self.contact_wait_s,
            "acquisition_sequence": "air_reference_then_new_contact_then_scan",
            "returned_home": self.returned_home,
            "rejected_coordinate_count": self.rejected_coordinate_count,
            "data_file": str(self.data_file),
            "plot_file": None if self.plot_file is None else str(self.plot_file),
            "model": self.model.artifact_name,
            "deployment_status": "supervised_test_full_route_early_stop_disabled",
        }


class AirGapScanner:
    def __init__(
        self,
        model: AmplitudePhaseModelConfig,
        config: ClientConfig,
        force_manager: ForcePriorManager,
        feature_extractor: FeatureExtractor = compute_point_features,
    ):
        self.model = model
        self.config = config
        self.force_manager = force_manager
        self.force_prior = None
        self.feature_extractor = feature_extractor

    def _candidate_stop(
        self,
        prediction: AmplitudePhasePrediction,
        distance_mm: float,
    ) -> bool:
        return bool(
            distance_mm >= self.model.stop_minimum_distance_mm
            and prediction.uncertainty_fraction
            <= self.model.uncertainty_stop_threshold
        )

    def run(self, hardware: StageTHzHardware) -> ScanResult:
        vertices = rectangular_spiral_vertices(
            self.config.bounds, self.config.spiral_pitch_mm
        )
        self._validate_route(vertices)
        segment_lengths = np.linalg.norm(np.diff(vertices, axis=0), axis=1)
        cumulative_vertices = np.concatenate([[0.0], np.cumsum(segment_lengths)])
        full_distance = float(cumulative_vertices[-1])
        gp = OnlineAmplitudePhaseGP(
            self.model,
            self.config.bounds,
            self.config.query_grid_spacing_mm,
        )
        hardware.initialize()
        hardware.move_to(np.asarray([0.0, 0.0]))
        print("[REFERENCE] Keep the probe in air; capturing THz reference")
        reference = hardware.get_pulse()
        time_axis = hardware.get_time_axis()
        if len(reference) != len(time_axis):
            raise AirGapClientError("Reference waveform and time axis do not match")
        reference_completed_s = time.monotonic()
        print("[REFERENCE] Air reference captured")
        contact_wait_started_s = time.monotonic()
        if self.config.force.enabled:
            print(
                "[CONTACT] Waiting up to %.1f s for a new contact after reference"
                % self.config.contact_wait_timeout_s
            )
        self.force_prior = self.force_manager.build(
            minimum_contact_time_s=reference_completed_s,
            acquisition_timeout_s=self.config.contact_wait_timeout_s,
        )
        contact_wait_s = time.monotonic() - contact_wait_started_s
        if self.config.force.enabled and self.force_prior.contact is None:
            raise AirGapClientError(
                "No force-confirmed contact was detected after the air reference "
                "within %.1f s; stage scanning was not started. Last status: %s"
                % (
                    self.config.contact_wait_timeout_s,
                    self.force_prior.reason or self.force_prior.status,
                )
            )
        print(
            "[FORCE] %s after %.2f s%s"
            % (
                self.force_prior.status,
                contact_wait_s,
                ": " + self.force_prior.reason
                if self.force_prior.reason
                else "",
            )
        )
        plotter = LiveUncertaintyPlotter(
            self.config, self.model, vertices, gp, self.force_prior
        )
        monitor = AsyncPredictionMonitor(gp, self.force_prior)
        hardware.move_to(vertices[0])

        coordinates = []
        waveforms = []
        amplitude_values = []
        phase_values = []
        monitor_predictions = []
        rejected = 0
        consecutive_rejections = 0
        candidate_stable_count = 0
        next_monitor_distance = self.config.monitor_update_distance_mm

        initial_position = hardware.get_position()
        if np.linalg.norm(initial_position - vertices[0]) > self.config.route_sample_tolerance_mm:
            raise HardwareSafetyError("Stage did not report the outer-in route start")
        self._append_sample(
            initial_position,
            hardware.get_pulse(),
            reference,
            time_axis,
            coordinates,
            waveforms,
            amplitude_values,
            phase_values,
            force=True,
        )
        plotter.update_path(np.asarray(coordinates))

        def record_prediction(prediction, distance):
            nonlocal candidate_stable_count
            raw_candidate = self._candidate_stop(prediction, distance)
            candidate_stable_count = (
                candidate_stable_count + 1 if raw_candidate else 0
            )
            candidate = bool(
                raw_candidate
                and candidate_stable_count >= self.model.stop_stable_updates
            )
            summary = prediction.summary(distance)
            summary.update(
                {
                    "candidate_condition_met": raw_candidate,
                    "candidate_stop": candidate,
                    "candidate_stable_update_count": candidate_stable_count,
                    "early_stop_executed": False,
                    "stopping_mode": "monitor_only",
                }
            )
            monitor_predictions.append(summary)
            plotter.update_prediction(prediction, distance, candidate)
            print(
                "[GP] distance=%.1f mm uncertainty=%.3f direction=%s "
                "prior=%s candidate_stop=%s (monitor only)"
                % (
                    distance,
                    prediction.uncertainty_fraction,
                    prediction.direction,
                    self.force_prior.status,
                    candidate,
                )
            )

        try:
            for segment_index, target in enumerate(vertices[1:]):
                segment_start = vertices[segment_index]
                segment_start_distance = float(cumulative_vertices[segment_index])
                for position, pulse in hardware.stream_move(target):
                    collected = monitor.collect(wait=False)
                    if collected is not None:
                        record_prediction(*collected)
                    route_deviation = point_to_segment_distance(
                        position, segment_start, target
                    )
                    if route_deviation > self.config.route_sample_tolerance_mm:
                        rejected += 1
                        consecutive_rejections += 1
                        if rejected <= 5 or rejected % 10 == 0:
                            print(
                                "[WARN] Ignoring off-route coordinate %s: %.3f mm"
                                % (np.asarray(position).tolist(), route_deviation)
                            )
                        if consecutive_rejections >= self.config.max_consecutive_route_rejections:
                            raise HardwareSafetyError(
                                "Stage repeatedly reported off-route coordinates"
                            )
                        continue
                    consecutive_rejections = 0
                    accepted = self._append_sample(
                        position,
                        pulse,
                        reference,
                        time_axis,
                        coordinates,
                        waveforms,
                        amplitude_values,
                        phase_values,
                        force=False,
                    )
                    if not accepted:
                        continue
                    plotter.update_path(np.asarray(coordinates))
                    distance = route_distance_at_point(
                        position,
                        segment_start,
                        target,
                        segment_start_distance,
                    )
                    if distance >= next_monitor_distance and len(coordinates) >= 2:
                        if monitor.submit(
                            np.asarray(coordinates),
                            np.asarray(amplitude_values),
                            np.asarray(phase_values),
                            distance,
                        ):
                            next_monitor_distance = (
                                distance + self.config.monitor_update_distance_mm
                            )
                collected = monitor.collect(wait=False)
                if collected is not None:
                    record_prediction(*collected)

            collected = monitor.collect(wait=True)
            if collected is not None:
                record_prediction(*collected)
            final_prediction = gp.predict(
                np.asarray(coordinates),
                np.asarray(amplitude_values),
                np.asarray(phase_values),
                self.force_prior,
            )
            record_prediction(final_prediction, full_distance)
        finally:
            monitor.close()

        data_file = self._save_scan(
            vertices,
            np.asarray(coordinates),
            np.asarray(waveforms),
            reference,
            time_axis,
            np.asarray(amplitude_values),
            np.asarray(phase_values),
            final_prediction,
            monitor_predictions,
            full_distance,
            contact_wait_s,
            rejected,
        )
        plot_file = plotter.finalize(
            data_file.with_name(data_file.stem + "_uncertainty.png")
        )
        returned_home = False
        if self.config.return_home:
            hardware.move_to(np.asarray([0.0, 0.0]))
            returned_home = True
        return ScanResult(
            prediction=final_prediction,
            force_prior=self.force_prior,
            data_file=data_file,
            plot_file=plot_file,
            distance_mm=full_distance,
            full_route_distance_mm=full_distance,
            contact_wait_s=contact_wait_s,
            returned_home=returned_home,
            rejected_coordinate_count=rejected,
            monitor_predictions=monitor_predictions,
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
        position,
        pulse,
        reference,
        time_axis,
        coordinates,
        waveforms,
        amplitude_values,
        phase_values,
        force,
    ) -> bool:
        position = np.asarray(position, dtype=np.float64).reshape(-1)
        if position.shape != (2,) or not np.all(np.isfinite(position)):
            raise HardwareSafetyError("Invalid measured stage coordinate")
        if np.any(position < self.config.soft_limit_min_mm) or np.any(
            position > self.config.soft_limit_max_mm
        ):
            raise HardwareSafetyError("Measured coordinate exceeds stage limits")
        if coordinates and not force:
            if np.linalg.norm(position - coordinates[-1]) < self.config.minimum_sample_spacing_mm:
                return False
        pulse = np.asarray(pulse, dtype=np.float64).reshape(-1)
        features = self.feature_extractor(pulse, reference, time_axis, self.model)
        coordinates.append(position.copy())
        waveforms.append(pulse.copy())
        amplitude_values.append(float(features.amplitude_error_log))
        phase_values.append(float(features.phase_error_log))
        return True

    def _save_scan(
        self,
        vertices,
        coordinates,
        waveforms,
        reference,
        time_axis,
        amplitude_values,
        phase_values,
        prediction,
        monitor_predictions,
        full_distance,
        contact_wait_s,
        rejected,
    ) -> Path:
        self.config.output_dir.mkdir(parents=True, exist_ok=True)
        stamp = datetime.now(timezone.utc).strftime("%Y%m%dT%H%M%S_%fZ")
        path = self.config.output_dir / ("airgap_force_prior_%s.npz" % stamp)
        np.savez_compressed(
            path,
            time=np.asarray(time_axis, dtype=np.float64),
            coords=np.asarray(coordinates, dtype=np.float64),
            wfs=np.asarray(waveforms, dtype=np.float64),
            ref_start=np.asarray(reference, dtype=np.float64),
            amplitude_error_log=np.asarray(amplitude_values, dtype=np.float64),
            phase_error_log=np.asarray(phase_values, dtype=np.float64),
            route_vertices=np.asarray(vertices, dtype=np.float64),
            query_coords=prediction.query_coords.astype(np.float64),
            predicted_amplitude_mean=prediction.amplitude.mean,
            predicted_amplitude_latent_std=prediction.amplitude.latent_std,
            predicted_amplitude_lower=prediction.amplitude.lower,
            predicted_amplitude_upper=prediction.amplitude.upper,
            predicted_amplitude_prior_mean=prediction.amplitude.prior_mean,
            predicted_phase_mean=prediction.phase.mean,
            predicted_phase_latent_std=prediction.phase.latent_std,
            predicted_phase_lower=prediction.phase.lower,
            predicted_phase_upper=prediction.phase.upper,
            predicted_phase_prior_mean=prediction.phase.prior_mean,
            predicted_gap_probability=prediction.gap_probability,
            predicted_mean_air_mask=prediction.mean_air_mask.astype(np.uint8),
            predicted_decision_state=prediction.decision_state,
            decision_state_meaning=np.asarray(
                ["0=definite_good", "1=uncertain", "2=definite_air"]
            ),
            force_prior=json.dumps(
                self.force_prior.serializable(), sort_keys=True
            ),
            monitor_predictions=json.dumps(monitor_predictions, sort_keys=True),
            full_route_distance_mm=float(full_distance),
            contact_wait_s=float(contact_wait_s),
            acquisition_sequence="air_reference_then_new_contact_then_scan",
            early_stop_executed=0,
            stopping_mode="monitor_only_uncertainty_fraction",
            rejected_coordinate_count=int(rejected),
            model_config=json.dumps(self.model.serializable(), sort_keys=True),
            client_config=json.dumps(self.config.serializable(), sort_keys=True),
        )
        return path.resolve()


class AirGapHTTPService:
    def __init__(
        self,
        model: AmplitudePhaseModelConfig,
        config: ClientConfig,
        hardware_factory: Optional[Callable[[], StageTHzHardware]] = None,
        force_manager: Optional[ForcePriorManager] = None,
    ):
        self.model = model
        self.config = config
        self.hardware_factory = hardware_factory or (
            lambda: HTTPStageTHzClient(config)
        )
        self.force_manager = force_manager or ForcePriorManager(
            model, config.bounds, config.force
        )
        self.scan_lock = threading.Lock()

    def health(self):
        vertices = rectangular_spiral_vertices(
            self.config.bounds, self.config.spiral_pitch_mm
        )
        route_length = float(
            np.sum(np.linalg.norm(np.diff(vertices, axis=0), axis=1))
        )
        return (
            {
                "status": "ready" if self.config.hardware_enabled else "disabled",
                "hardware_enabled": self.config.hardware_enabled,
                "early_stop_enabled": False,
                "stopping_mode": "monitor_only_uncertainty_fraction",
                "plot_enabled": self.config.plot_enabled,
                "live_plot_enabled": self.config.live_plot_enabled,
                "stage_server_url": self.config.server_url,
                "scan_bounds_mm": list(self.config.bounds),
                "spiral_pitch_mm": self.config.spiral_pitch_mm,
                "monitor_update_distance_mm": self.config.monitor_update_distance_mm,
                "contact_wait_timeout_s": self.config.contact_wait_timeout_s,
                "acquisition_sequence": "air_reference_then_new_contact_then_scan",
                "full_route_distance_mm": route_length,
                "model": self.model.artifact_name,
                "force": self.force_manager.health(),
            },
            200,
        )

    def force_status(self):
        return self.force_manager.health(), 200

    def stage_connection(self):
        try:
            position = self.hardware_factory().get_position()
            return {
                "status": "connected",
                "position_x_mm": float(position[0]),
                "position_y_mm": float(position[1]),
            }, 200
        except Exception as exc:
            return {
                "status": "connection_failed",
                "error": str(exc),
                "type": type(exc).__name__,
            }, 502

    def run_scan(self, supplied_token: str = ""):
        if self.config.control_token and supplied_token != self.config.control_token:
            return {"error": "unauthorized"}, 401
        if not self.config.hardware_enabled:
            return {
                "error": "hardware movement is disabled",
                "required_environment": "AIRGAP_ENABLE_STAGE=1",
            }, 503
        if not self.scan_lock.acquire(blocking=False):
            return {"error": "an air-gap scan is already running"}, 409
        try:
            scanner = AirGapScanner(
                self.model, self.config, self.force_manager
            )
            result = scanner.run(self.hardware_factory())
            return result.response_payload(), 200
        except Exception as exc:
            traceback.print_exc()
            return {"error": str(exc), "type": type(exc).__name__}, 500
        finally:
            self.scan_lock.release()


def load_configs():
    artifact = Path(
        os.getenv("AIRGAP_MODEL_ARTIFACT", str(DEFAULT_MODEL_ARTIFACT))
    )
    model = AmplitudePhaseModelConfig.load(artifact)
    return model, ClientConfig.from_env(model)


def create_app(
    model=None,
    config=None,
    hardware_factory=None,
    force_manager=None,
):
    try:
        from flask import Flask, jsonify, request
    except ImportError as exc:
        raise RuntimeError("Flask is not installed") from exc
    if model is None or config is None:
        model, config = load_configs()
    service = AirGapHTTPService(
        model, config, hardware_factory, force_manager
    )
    flask_app = Flask(__name__)

    @flask_app.route("/health", methods=["GET"])
    def health():
        payload, status = service.health()
        return jsonify(payload), status

    @flask_app.route("/force_status", methods=["GET"])
    def force_status():
        payload, status = service.force_status()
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


def _builtin_handler(service):
    class Handler(BaseHTTPRequestHandler):
        def _write_json(self, payload, status):
            body = json.dumps(payload).encode("utf-8")
            self.send_response(status)
            self.send_header("Content-Type", "application/json; charset=utf-8")
            self.send_header("Content-Length", str(len(body)))
            self.end_headers()
            self.wfile.write(body)

        def _dispatch(self):
            path = urlparse(self.path).path
            if path == "/health":
                payload, status = service.health()
            elif path == "/force_status":
                payload, status = service.force_status()
            elif path == "/stage_connection":
                payload, status = service.stage_connection()
            elif path == "/main1":
                payload, status = service.run_scan(
                    self.headers.get("X-Airgap-Control-Token", "")
                )
            else:
                payload, status = {"error": "not found"}, 404
            self._write_json(payload, status)

        def do_GET(self):
            self._dispatch()

        def do_POST(self):
            length = int(self.headers.get("Content-Length", "0"))
            if length:
                self.rfile.read(length)
            self._dispatch()

    return Handler


def run_builtin_server(model, config):
    service = AirGapHTTPService(model, config)
    server_class = HTTPServer if config.live_plot_enabled else ThreadingHTTPServer
    server = server_class(
        (config.listen_host, config.listen_port), _builtin_handler(service)
    )
    print(
        "Built-in HTTP service listening on http://%s:%d"
        % (config.listen_host, config.listen_port)
    )
    try:
        server.serve_forever()
    except KeyboardInterrupt:
        print("Stopping service")
    finally:
        server.server_close()


# Opt-in WSGI module app. Normal robot launch should execute this script.
app = create_app() if env_bool("AIRGAP_CREATE_MODULE_APP", False) else None


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--enable-stage", action="store_true")
    parser.add_argument("--disable-force-prior", action="store_true")
    parser.add_argument("--no-live-plot", action="store_true")
    parser.add_argument("--builtin-http", action="store_true")
    parser.add_argument("--stage-server-url")
    parser.add_argument("--spiral-pitch-mm", type=float)
    parser.add_argument("--monitor-update-distance-mm", type=float)
    args = parser.parse_args()

    model, config = load_configs()
    if args.enable_stage:
        config = replace(config, hardware_enabled=True)
    if args.disable_force_prior:
        config = replace(config, force=replace(config.force, enabled=False))
    if args.no_live_plot:
        config = replace(config, live_plot_enabled=False)
    if args.stage_server_url:
        config = replace(config, server_url=args.stage_server_url.rstrip("/"))
    if args.spiral_pitch_mm is not None:
        config = replace(config, spiral_pitch_mm=args.spiral_pitch_mm)
    if args.monitor_update_distance_mm is not None:
        config = replace(
            config,
            monitor_update_distance_mm=args.monitor_update_distance_mm,
        )
    config.validate()
    vertices = rectangular_spiral_vertices(config.bounds, config.spiral_pitch_mm)
    route_length = float(
        np.sum(np.linalg.norm(np.diff(vertices, axis=0), axis=1))
    )
    print("Model: %s" % model.artifact_path)
    print("Stage server: %s" % config.server_url)
    print("Hardware movement enabled: %s" % config.hardware_enabled)
    print("Force prior requested: %s" % config.force.enabled)
    print("Force topic: %s" % config.force.topic)
    print("Force minimum XY SNR: %.3f" % config.force.minimum_xy_snr)
    print(
        "Force minimum Fz contact score: %.3f"
        % config.force.minimum_z_derivative_score
    )
    print("Contact wait timeout: %.1f s" % config.contact_wait_timeout_s)
    print("Acquisition sequence: air reference -> new contact -> stage scan")
    print("Route pitch: %.3f mm" % config.spiral_pitch_mm)
    print("Full route: %.3f mm" % route_length)
    print(
        "GP monitor update target: %.3f mm" % config.monitor_update_distance_mm
    )
    print("EARLY STOP EXECUTION: DISABLED (monitor only)")
    if not config.hardware_enabled:
        print("Stage movement is disabled; pass --enable-stage after safety checks")

    if not args.builtin_http:
        try:
            flask_app = create_app(model, config)
        except RuntimeError as exc:
            if str(exc) != "Flask is not installed":
                raise
            print("Flask unavailable; using built-in HTTP server")
        else:
            print(
                "Flask service listening on http://%s:%d"
                % (config.listen_host, config.listen_port)
            )
            flask_app.run(
                host=config.listen_host,
                port=config.listen_port,
                threaded=not config.live_plot_enabled,
            )
            return
    run_builtin_server(model, config)


if __name__ == "__main__":
    main()
