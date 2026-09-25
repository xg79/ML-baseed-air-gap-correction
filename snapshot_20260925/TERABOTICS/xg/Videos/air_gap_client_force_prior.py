#!/usr/bin/env python3
"""Live outer-in THz client with two fixed-scale GPs and a force prior.

The legacy ``/main1`` endpoint and metre-valued ``x``/``y`` response keys are
preserved. Early stop is opt-in and executes only after a complete straight
stage segment; stable local-gap decisions additionally require centroid
stability before the remaining route is skipped.
"""

from __future__ import annotations

import argparse
import json
import math
import multiprocessing
import os
import queue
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

import amplitude_phase_model as amplitude_phase_backend
from airgap_shadow_estimator import estimate_airgap_shadow

EXPECTED_MODEL_API_VERSION = 2
if (
    getattr(amplitude_phase_backend, "LIVE_CLIENT_MODEL_API_VERSION", None)
    != EXPECTED_MODEL_API_VERSION
):
    raise RuntimeError(
        "Incompatible amplitude_phase_model.py. Copy the model module paired "
        "with this client (required API version %d)."
        % EXPECTED_MODEL_API_VERSION
    )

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
DEFAULT_MODEL_ARTIFACT = HERE / "amplitude_phase_predictive_loss_v3.json"
ACTION_DIRECTIONS = {"left", "right", "top", "bottom", "global"}


def shadow_correction_estimate(
    prediction: AmplitudePhasePrediction,
    force_prior: ForcePriorResult,
) -> dict:
    """Compute a control-free candidate estimator for offline validation."""

    force_direction = None
    if force_prior.active and force_prior.contact is not None:
        force_direction = force_prior.contact.gap_direction_thz_xy
    return estimate_airgap_shadow(
        prediction.query_coords,
        prediction.gap_probability,
        prediction.covered_mask,
        amplitude_uncertainty=(
            prediction.amplitude.upper - prediction.amplitude.mean
        ),
        phase_uncertainty=(prediction.phase.upper - prediction.phase.mean),
        gap_area_fraction=prediction.gap_area_fraction,
        legacy_centroid=prediction.centroid,
        legacy_direction=prediction.direction,
        force_direction=force_direction,
        global_area_threshold=0.35,
    )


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
    route_inset_mm: float
    query_grid_spacing_mm: float
    monitor_update_distance_mm: float
    minimum_sample_spacing_mm: float
    position_tolerance_mm: float
    segment_timeout_s: float
    request_timeout_s: float
    sample_poll_interval_s: float
    turn_dwell_s: float
    route_sample_tolerance_mm: float
    max_consecutive_route_rejections: int
    initialization_settle_s: float
    contact_wait_timeout_s: float
    post_contact_settle_s: float
    allow_ready_init_fallback: bool
    control_token: str
    listen_host: str
    listen_port: int
    plot_enabled: bool
    live_plot_enabled: bool
    plot_update_interval_s: float
    output_coordinate_transform: str
    stage_to_thz_xy: Tuple[Tuple[float, float], Tuple[float, float]]
    force: ForcePriorRuntimeConfig
    stage_request_retries: int = 5
    stage_retry_delay_s: float = 0.5
    early_stop_enabled: bool = False
    early_stop_stable_updates: int = 3
    early_stop_centroid_tolerance_mm: float = 1.5
    early_stop_allowed_directions: Tuple[str, ...] = (
        "good_contact",
        "global",
        "left",
        "right",
        "top",
        "bottom",
    )

    @classmethod
    def from_env(
        cls, model: AmplitudePhaseModelConfig
    ) -> "ClientConfig":
        force_transform = (
            (
                float(
                    os.getenv(
                        "AIRGAP_FORCE_TO_THZ_XX",
                        os.getenv("AIRGAP_FORCE_TO_STAGE_XX", "1"),
                    )
                ),
                float(
                    os.getenv(
                        "AIRGAP_FORCE_TO_THZ_XY",
                        os.getenv("AIRGAP_FORCE_TO_STAGE_XY", "0"),
                    )
                ),
            ),
            (
                float(
                    os.getenv(
                        "AIRGAP_FORCE_TO_THZ_YX",
                        os.getenv("AIRGAP_FORCE_TO_STAGE_YX", "0"),
                    )
                ),
                float(
                    os.getenv(
                        "AIRGAP_FORCE_TO_THZ_YY",
                        os.getenv("AIRGAP_FORCE_TO_STAGE_YY", "-1"),
                    )
                ),
            ),
        )
        stage_to_thz = (
            (
                float(os.getenv("AIRGAP_STAGE_TO_THZ_XX", "0")),
                float(os.getenv("AIRGAP_STAGE_TO_THZ_XY", "-1")),
            ),
            (
                float(os.getenv("AIRGAP_STAGE_TO_THZ_YX", "-1")),
                float(os.getenv("AIRGAP_STAGE_TO_THZ_YY", "0")),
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
            route_inset_mm=float(
                os.getenv("AIRGAP_ROUTE_INSET_MM", "4")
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
            turn_dwell_s=float(os.getenv("AIRGAP_TURN_DWELL_S", "0.25")),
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
            post_contact_settle_s=float(
                os.getenv("AIRGAP_POST_CONTACT_SETTLE_S", "6")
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
            stage_to_thz_xy=stage_to_thz,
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
                    os.getenv("AIRGAP_FORCE_MIN_XY_SNR", "2.5")
                ),
                minimum_direction_concentration=float(
                    os.getenv("AIRGAP_FORCE_MIN_DIRECTION_CONCENTRATION", "0.92")
                ),
                gap_direction_sign=float(
                    os.getenv("AIRGAP_FORCE_GAP_DIRECTION_SIGN", "1")
                ),
                sensor_to_thz_xy=force_transform,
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
                contact_force_threshold_n=float(
                    os.getenv("AIRGAP_FORCE_CONTACT_THRESHOLD_N", "1")
                ),
                contact_confirmation_s=float(
                    os.getenv("AIRGAP_FORCE_CONTACT_CONFIRMATION_S", "0.1")
                ),
            ),
            stage_request_retries=int(
                os.getenv("AIRGAP_STAGE_REQUEST_RETRIES", "5")
            ),
            stage_retry_delay_s=float(
                os.getenv("AIRGAP_STAGE_RETRY_DELAY_S", "0.5")
            ),
            early_stop_enabled=env_bool(
                "AIRGAP_ENABLE_EARLY_STOP", False
            ),
            early_stop_stable_updates=int(
                os.getenv("AIRGAP_EARLY_STOP_STABLE_UPDATES", "3")
            ),
            early_stop_centroid_tolerance_mm=float(
                os.getenv("AIRGAP_EARLY_STOP_CENTROID_TOLERANCE_MM", "1.5")
            ),
            early_stop_allowed_directions=tuple(
                item.strip()
                for item in os.getenv(
                    "AIRGAP_EARLY_STOP_DIRECTIONS",
                    "good_contact,global,left,right,top,bottom",
                ).split(",")
                if item.strip()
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

    @property
    def route_bounds(self) -> Tuple[float, float, float, float]:
        xmin, xmax, ymin, ymax = self.bounds
        inset = self.route_inset_mm
        return (
            xmin + inset,
            xmax - inset,
            ymin + inset,
            ymax - inset,
        )

    def validate(self) -> None:
        if not self.scan_x_min_mm < self.scan_x_max_mm:
            raise ValueError("Invalid X scan bounds")
        if not self.scan_y_min_mm < self.scan_y_max_mm:
            raise ValueError("Invalid Y scan bounds")
        if not self.soft_limit_min_mm < self.soft_limit_max_mm:
            raise ValueError("Invalid stage soft limits")
        if self.route_inset_mm < 0.0:
            raise ValueError("Route inset cannot be negative")
        route_xmin, route_xmax, route_ymin, route_ymax = self.route_bounds
        if route_xmin >= route_xmax or route_ymin >= route_ymax:
            raise ValueError("Route inset removes the complete scan region")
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
        if self.turn_dwell_s < 0.0:
            raise ValueError("Turn dwell cannot be negative")
        if self.max_consecutive_route_rejections <= 0:
            raise ValueError("Route rejection limit must be positive")
        if self.stage_request_retries < 0:
            raise ValueError("Stage request retries cannot be negative")
        if self.stage_retry_delay_s < 0.0:
            raise ValueError("Stage retry delay cannot be negative")
        if self.early_stop_stable_updates <= 0:
            raise ValueError("Early-stop stable updates must be positive")
        if self.early_stop_centroid_tolerance_mm < 0.0:
            raise ValueError("Early-stop centroid tolerance cannot be negative")
        supported_stop_directions = {
            "good_contact", "global", "left", "right", "top", "bottom"
        }
        if (
            not self.early_stop_allowed_directions
            or not set(self.early_stop_allowed_directions)
            <= supported_stop_directions
        ):
            raise ValueError("Invalid early-stop direction policy")
        if self.output_coordinate_transform not in {
            "legacy_x_neg_y",
            "identity",
        }:
            raise ValueError("Invalid output coordinate transform")
        stage_transform = np.asarray(self.stage_to_thz_xy, dtype=np.float64)
        if stage_transform.shape != (2, 2):
            raise ValueError("Stage-to-THz transform must be 2x2")
        if abs(float(np.linalg.det(stage_transform))) < 1e-9:
            raise ValueError("Stage-to-THz transform is singular")
        if not np.allclose(
            stage_transform.T @ stage_transform, np.eye(2), atol=1e-6
        ):
            raise ValueError("Stage-to-THz transform must preserve millimetres")
        force_transform = np.asarray(
            self.force.sensor_to_thz_xy, dtype=np.float64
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
        if self.force.contact_force_threshold_n <= 0.0:
            raise ValueError("Force contact threshold must be positive")
        if self.force.contact_confirmation_s <= 0.0:
            raise ValueError("Force contact confirmation must be positive")
        if self.post_contact_settle_s < 0.0:
            raise ValueError("Post-contact settle time cannot be negative")

    def stage_to_output(self, point: np.ndarray) -> np.ndarray:
        point = np.asarray(point, dtype=np.float64).reshape(2)
        if self.output_coordinate_transform == "legacy_x_neg_y":
            return np.asarray([point[0], -point[1]], dtype=np.float64)
        return point.copy()

    def stage_to_thz(self, points: np.ndarray) -> np.ndarray:
        values = np.asarray(points, dtype=np.float64)
        if values.shape[-1:] != (2,):
            raise ValueError("Stage coordinates must end with an XY pair")
        transform = np.asarray(self.stage_to_thz_xy, dtype=np.float64)
        return values @ transform.T

    def thz_to_stage(self, points: np.ndarray) -> np.ndarray:
        values = np.asarray(points, dtype=np.float64)
        if values.shape[-1:] != (2,):
            raise ValueError("THz coordinates must end with an XY pair")
        inverse = np.linalg.inv(np.asarray(self.stage_to_thz_xy, dtype=np.float64))
        return values @ inverse.T

    def thz_to_output(self, point: np.ndarray) -> np.ndarray:
        return self.stage_to_output(self.thz_to_stage(point))

    @property
    def thz_bounds(self) -> Tuple[float, float, float, float]:
        xmin, xmax, ymin, ymax = self.bounds
        corners = np.asarray(
            [[xmin, ymin], [xmin, ymax], [xmax, ymin], [xmax, ymax]],
            dtype=np.float64,
        )
        transformed = self.stage_to_thz(corners)
        return (
            float(np.min(transformed[:, 0])),
            float(np.max(transformed[:, 0])),
            float(np.min(transformed[:, 1])),
            float(np.max(transformed[:, 1])),
        )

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
        self,
        server_url: str,
        target: np.ndarray,
        timeout_s: float,
        retries: int,
        retry_delay_s: float,
    ):
        self.error = None
        self.thread = threading.Thread(
            target=self._run,
            args=(
                server_url,
                np.asarray(target, dtype=np.float64),
                timeout_s,
                retries,
                retry_delay_s,
            ),
            daemon=True,
        )
        self.thread.start()

    def _run(
        self,
        server_url: str,
        target: np.ndarray,
        timeout_s: float,
        retries: int,
        retry_delay_s: float,
    ) -> None:
        try:
            session = requests.Session()
            session.trust_env = False
            last_error = None
            for attempt in range(retries + 1):
                try:
                    response = session.post(
                        "%s/move" % server_url,
                        json={"x": float(target[0]), "y": float(target[1])},
                        timeout=timeout_s,
                    )
                except requests.RequestException as exc:
                    last_error = exc
                    retryable = True
                else:
                    if response.ok:
                        return
                    body = " ".join(response.text.strip().lower().split())
                    retryable = (
                        response.status_code
                        in {409, 423, 429, 500, 502, 503, 504}
                        or "busy" in body
                        or "already moving" in body
                    )
                    last_error = requests.HTTPError(
                        "HTTP %d: %s" % (response.status_code, body),
                        response=response,
                    )
                if not retryable or attempt >= retries:
                    raise last_error
                print(
                    "[WARN] Stage move transient failure at %s; retry %d/%d "
                    "after %.2f s: %s"
                    % (
                        target.tolist(),
                        attempt + 1,
                        retries,
                        retry_delay_s,
                        last_error,
                    )
                )
                time.sleep(retry_delay_s)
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

    @staticmethod
    def _retryable_response(response) -> bool:
        body = " ".join(response.text.strip().lower().split())
        return bool(
            response.status_code in {409, 423, 429, 500, 502, 503, 504}
            or "busy" in body
            or "already moving" in body
        )

    def _get_with_retry(self, path: str, operation: str):
        last_error = None
        for attempt in range(self.config.stage_request_retries + 1):
            try:
                response = self.session.get(
                    "%s%s" % (self.config.server_url, path),
                    timeout=self.config.request_timeout_s,
                )
            except requests.RequestException as exc:
                last_error = exc
                retryable = True
            else:
                if response.ok:
                    return response
                last_error = AirGapClientError(
                    self._http_error_details(operation, response)
                )
                retryable = self._retryable_response(response)
            if not retryable or attempt >= self.config.stage_request_retries:
                raise AirGapClientError("%s failed: %s" % (operation, last_error))
            print(
                "[WARN] %s transient failure; retry %d/%d after %.2f s: %s"
                % (
                    operation,
                    attempt + 1,
                    self.config.stage_request_retries,
                    self.config.stage_retry_delay_s,
                    last_error,
                )
            )
            time.sleep(self.config.stage_retry_delay_s)
        raise AirGapClientError("%s failed: %s" % (operation, last_error))

    def get_pulse(self) -> np.ndarray:
        response = self._get_with_retry("/pulse", "Stage /pulse")
        pulse = np.asarray(response.json().get("pulse", []), dtype=np.float64)
        if pulse.ndim != 1 or len(pulse) == 0 or not np.all(np.isfinite(pulse)):
            raise AirGapClientError("Stage server returned an invalid THz pulse")
        return pulse

    def get_time_axis(self) -> np.ndarray:
        response = self._get_with_retry("/time_axis", "Stage /time_axis")
        axis = np.asarray(
            response.json().get("time_axis", []), dtype=np.float64
        )
        if axis.ndim != 1 or len(axis) == 0 or not np.all(np.isfinite(axis)):
            raise AirGapClientError("Stage server returned an invalid time axis")
        return axis

    def get_position(self) -> np.ndarray:
        response = self._get_with_retry("/position", "Stage /position")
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
                self.config.stage_request_retries,
                self.config.stage_retry_delay_s,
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


def _plot_process_main(command_queue, result_queue, setup) -> None:
    """Own the Matplotlib event loop outside the scan/HTTP process."""

    plt = None
    figure = None
    qt_app = None
    qt_core = None
    try:
        if not setup["live"]:
            import matplotlib

            matplotlib.use("Agg")
        import matplotlib.pyplot as plt
        from matplotlib.colors import ListedColormap

        if setup["live"]:
            plt.ion()
        figure, axes = plt.subplots(
            2, 2, figsize=(12, 10), constrained_layout=True
        )
        route_axis = axes[0, 0]
        decision_axis = axes[0, 1]
        amplitude_axis = axes[1, 0]
        phase_axis = axes[1, 1]
        xmin, xmax, ymin, ymax = setup["bounds"]
        extent = [xmin, xmax, ymin, ymax]
        for axis in axes.ravel():
            axis.set_xlim(xmin, xmax)
            axis.set_ylim(ymin, ymax)
            axis.set_aspect("equal", adjustable="box")
            axis.set_xlabel("THz X (mm, +right)")
            axis.set_ylabel("THz Y (mm, +up)")
        vertices = np.asarray(setup["vertices"], dtype=np.float64)
        route_axis.plot(
            vertices[:, 0], vertices[:, 1], color="0.75", linewidth=1.0
        )
        (actual_line,) = route_axis.plot(
            [], [], color="tab:blue", linewidth=1.5
        )
        current_point = route_axis.scatter([], [], c="red", s=35)
        force_direction = setup.get("force_direction")
        if force_direction is not None:
            direction = np.asarray(force_direction, dtype=np.float64)
            route_axis.arrow(
                0.0,
                0.0,
                7.0 * direction[0],
                7.0 * direction[1],
                color="tab:red",
                width=0.15,
                head_width=0.8,
                length_includes_head=True,
            )
        route_axis.set_title("THz-frame route | %s" % setup["prior_status"])

        shape = tuple(setup["grid_shape"])
        decision_image = decision_axis.imshow(
            np.ones(shape, dtype=np.float64),
            origin="lower",
            extent=extent,
            cmap=ListedColormap(["#2166ac", "#000000", "#fdae61"]),
            vmin=0,
            vmax=2,
            interpolation="nearest",
        )
        colorbar = figure.colorbar(
            decision_image, ax=decision_axis, ticks=[0, 1, 2]
        )
        colorbar.ax.set_yticklabels(
            ["definite good", "uncertain / unassessed", "definite air"]
        )
        centroid_point = decision_axis.scatter(
            [], [], c="white", marker="x", s=100, linewidths=2.0,
            label="legacy centroid",
        )
        shadow_centroid_point = decision_axis.scatter(
            [], [], facecolors="none", edgecolors="cyan", marker="o", s=90,
            linewidths=2.0, label="confidence centroid",
        )
        (shadow_direction_line,) = decision_axis.plot(
            [], [], color="cyan", linewidth=2.0, label="shadow direction"
        )
        decision_axis.legend(loc="lower left", fontsize=8)
        decision_axis.set_title(
            "Covered-footprint decision map: waiting for GP"
        )

        amplitude_image = amplitude_axis.imshow(
            np.zeros(shape),
            origin="lower",
            extent=extent,
            cmap="viridis",
            vmin=0.0,
            vmax=setup["amplitude_uncertainty_max"],
            interpolation="nearest",
        )
        figure.colorbar(
            amplitude_image,
            ax=amplitude_axis,
            label="beta_A * latent std_A",
        )
        amplitude_axis.set_title(
            "Amplitude uncertainty beta*std (dark=low, yellow=high)"
        )
        phase_image = phase_axis.imshow(
            np.zeros(shape),
            origin="lower",
            extent=extent,
            cmap="viridis",
            vmin=0.0,
            vmax=setup["phase_uncertainty_max"],
            interpolation="nearest",
        )
        figure.colorbar(
            phase_image,
            ax=phase_axis,
            label="beta_P * latent std_P",
        )
        phase_axis.set_title(
            "Phase uncertainty beta*std (dark=low, yellow=high)"
        )
        figure.suptitle(
            "%s | %s | EARLY STOP %s"
            % (
                setup["artifact_name"],
                setup["status_detail"],
                "ENABLED" if setup["early_stop_enabled"] else "DISABLED",
            )
        )
        figure.canvas.draw()
        if setup["live"]:
            # plt.pause() repeatedly re-activates some Qt windows on Ubuntu.
            # Pump Qt directly so redraws never steal focus from the control GUI.
            try:
                from matplotlib.backends.qt_compat import QtCore, QtWidgets

                qt_core = QtCore
                qt_app = QtWidgets.QApplication.instance()
                manager = getattr(figure.canvas, "manager", None)
                window = getattr(manager, "window", None)
                if window is not None:
                    window.setAttribute(
                        QtCore.Qt.WA_ShowWithoutActivating,
                        True,
                    )
                    window.setWindowFlag(
                        QtCore.Qt.WindowStaysOnTopHint,
                        False,
                    )
            except (ImportError, AttributeError, RuntimeError, TypeError):
                qt_app = None
                qt_core = None
            plt.show(block=False)
            if qt_app is not None:
                qt_app.processEvents(qt_core.QEventLoop.AllEvents, 5)
            else:
                figure.canvas.flush_events()
        result_queue.put({"type": "ready"})

        dirty = False
        force_draw = False
        last_draw_time = time.monotonic()
        running = True
        while running:
            command = None
            try:
                command = command_queue.get(timeout=0.04)
            except queue.Empty:
                pass
            if command is not None:
                command_type = command.get("type")
                if command_type == "path":
                    coordinates = np.asarray(
                        command["coordinates"], dtype=np.float64
                    )
                    if len(coordinates):
                        actual_line.set_data(
                            coordinates[:, 0], coordinates[:, 1]
                        )
                        current_point.set_offsets(coordinates[-1:])
                        dirty = True
                        force_draw = bool(command.get("force_draw", False))
                elif command_type == "prediction":
                    decision_image.set_data(command["decision_state"])
                    amplitude_width = np.asarray(command["amplitude_width"])
                    phase_width = np.asarray(command["phase_width"])
                    amplitude_image.set_data(amplitude_width)
                    phase_image.set_data(phase_width)
                    centroid = command.get("centroid")
                    if centroid is None:
                        centroid_point.set_offsets(np.empty((0, 2)))
                    else:
                        centroid_point.set_offsets(
                            np.asarray(centroid).reshape(1, 2)
                        )
                    shadow = command.get("shadow_correction") or {}
                    shadow_centroid = shadow.get("soft_centroid_thz_mm")
                    if shadow_centroid is None:
                        shadow_centroid_point.set_offsets(np.empty((0, 2)))
                    else:
                        shadow_centroid_point.set_offsets(
                            np.asarray(shadow_centroid).reshape(1, 2)
                        )
                    shadow_direction = shadow.get("direction_thz_xy")
                    if shadow_direction is None:
                        shadow_direction_line.set_data([], [])
                    else:
                        vector = np.asarray(shadow_direction, dtype=np.float64)
                        shadow_direction_line.set_data(
                            [0.0, 6.0 * vector[0]],
                            [0.0, 6.0 * vector[1]],
                        )
                    monitor = (
                        "STOP READY" if setup["early_stop_enabled"]
                        else "WOULD STOP"
                    ) if command["candidate_stop"] else "continue"
                    decision_axis.set_title(
                        "Covered decision T=%.3f: %s | air=%.3f | %s\n"
                        "U_covered=%.3f | U_global=%.3f | shadow=%s"
                        % (
                            setup["base_threshold"],
                            command["direction"],
                            command["gap_area_fraction"],
                            monitor,
                            command["uncertainty_fraction"],
                            command["global_uncertainty_fraction"],
                            shadow.get("strategy", "unavailable"),
                        )
                    )
                    amplitude_axis.set_title(
                        "Amplitude uncertainty beta*std at %.1f mm "
                        "(dark=low)" % command["distance_mm"]
                    )
                    phase_axis.set_title(
                        "Phase uncertainty beta*std at %.1f mm "
                        "(dark=low)" % command["distance_mm"]
                    )
                    dirty = True
                    force_draw = True
                elif command_type == "finalize":
                    output_path = Path(command["output_path"])
                    output_path.parent.mkdir(parents=True, exist_ok=True)
                    figure.suptitle(
                        "%s | %s | FINAL RESULT | EARLY STOP %s"
                        % (
                            setup["artifact_name"],
                            setup["status_detail"],
                            "ENABLED"
                            if setup["early_stop_enabled"]
                            else "DISABLED",
                        )
                    )
                    figure.canvas.draw()
                    figure.savefig(output_path, dpi=160, bbox_inches="tight")
                    result_queue.put(
                        {"type": "saved", "path": str(output_path.resolve())}
                    )
                    if not setup["live"]:
                        running = False
                    continue
                elif command_type == "close":
                    running = False
                    continue

            now = time.monotonic()
            if dirty and (
                force_draw
                or now - last_draw_time >= setup["update_interval_s"]
            ):
                figure.canvas.draw_idle()
                figure.canvas.flush_events()
                dirty = False
                force_draw = False
                last_draw_time = now
            if setup["live"]:
                if qt_app is not None:
                    qt_app.processEvents(qt_core.QEventLoop.AllEvents, 5)
                else:
                    figure.canvas.flush_events()
                if not plt.fignum_exists(figure.number):
                    running = False
    except BaseException as exc:
        try:
            result_queue.put(
                {
                    "type": "error",
                    "error": "%s: %s" % (type(exc).__name__, exc),
                }
            )
        except BaseException:
            pass
    finally:
        if figure is not None and plt is not None:
            try:
                plt.close(figure)
            except BaseException:
                pass


class LiveUncertaintyPlotter:
    """Non-blocking proxy to an isolated Matplotlib process."""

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
        self.model = model
        self.force_prior = force_prior
        self.process = None
        self.command_queue = None
        self.result_queue = None
        if not self.enabled:
            return
        force_direction = None
        if force_prior.active and force_prior.contact is not None:
            force_direction = np.asarray(
                force_prior.contact.gap_direction_thz_xy,
                dtype=np.float64,
            )
        setup = {
            "live": self.live,
            "update_interval_s": float(config.plot_update_interval_s),
            "bounds": tuple(config.thz_bounds),
            "vertices": np.asarray(vertices, dtype=np.float64),
            "grid_shape": tuple(gp.grid_shape),
            "force_direction": force_direction,
            "prior_status": force_prior.status,
            "artifact_name": model.artifact_name,
            "early_stop_enabled": bool(config.early_stop_enabled),
            "status_detail": (
                force_prior.reason
                if force_prior.reason
                else "direction prior applied"
            ),
            "base_threshold": float(model.base_threshold),
            "amplitude_uncertainty_max": float(
                model.amplitude.beta
                * model.amplitude.target_std
                * model.amplitude.signal_std
            ),
            "phase_uncertainty_max": float(
                model.phase.beta
                * model.phase.target_std
                * model.phase.signal_std
            ),
        }
        try:
            context = multiprocessing.get_context("spawn")
            self.command_queue = context.Queue(maxsize=8)
            self.result_queue = context.Queue(maxsize=4)
            self.process = context.Process(
                target=_plot_process_main,
                args=(self.command_queue, self.result_queue, setup),
                daemon=True,
                name="airgap-matplotlib",
            )
            self.process.start()
            status = self.result_queue.get(timeout=8.0)
            if status.get("type") != "ready":
                raise RuntimeError(status.get("error", "plot process failed"))
            print("[PLOT] Isolated Matplotlib process ready")
        except BaseException as exc:
            self._disable(exc)

    def _disable(self, exc: BaseException) -> None:
        print(
            "[WARN] Isolated plotting disabled; scan will continue: %s: %s"
            % (type(exc).__name__, exc)
        )
        self.enabled = False
        self._stop_process()

    def _stop_process(self) -> None:
        process = self.process
        self.process = None
        if process is None:
            return
        try:
            process.join(timeout=0.5)
            if process.is_alive():
                process.terminate()
                process.join(timeout=0.5)
        except BaseException:
            pass

    def _check_process(self) -> bool:
        if not self.enabled or self.process is None:
            return False
        if not self.process.is_alive():
            error = "plot process exited"
            if self.result_queue is not None:
                try:
                    status = self.result_queue.get_nowait()
                except queue.Empty:
                    pass
                else:
                    error = status.get("error", error)
            self._disable(RuntimeError(error))
            return False
        return True

    def _send(self, payload: dict, priority: bool = False) -> bool:
        if not self._check_process() or self.command_queue is None:
            return False
        try:
            if priority:
                while True:
                    try:
                        self.command_queue.get_nowait()
                    except queue.Empty:
                        break
            try:
                self.command_queue.put_nowait(payload)
                return True
            except queue.Full:
                try:
                    self.command_queue.get_nowait()
                except queue.Empty:
                    return False
                try:
                    self.command_queue.put_nowait(payload)
                except queue.Full:
                    return False
                return True
        except BaseException as exc:
            self._disable(exc)
            return False

    def update_path(
        self, coordinates: np.ndarray, force_draw: bool = False
    ) -> None:
        try:
            values = np.asarray(coordinates, dtype=np.float64)
            if len(values) == 0:
                return
            self._send(
                {
                    "type": "path",
                    "coordinates": values.copy(),
                    "force_draw": bool(force_draw),
                }
            )
        except BaseException as exc:
            self._disable(exc)

    def update_prediction(
        self,
        prediction: AmplitudePhasePrediction,
        distance_mm: float,
        candidate_stop: bool,
    ) -> None:
        try:
            shadow = shadow_correction_estimate(
                prediction, self.force_prior
            )
            shape = tuple(
                int(value) for value in self.model_query_shape(prediction)
            )
            self._send(
                {
                    "type": "prediction",
                    "decision_state": prediction.decision_state.reshape(shape),
                    "amplitude_width": (
                        prediction.amplitude.upper - prediction.amplitude.mean
                    ).reshape(shape),
                    "phase_width": (
                        prediction.phase.upper - prediction.phase.mean
                    ).reshape(shape),
                    "centroid": None
                    if prediction.centroid is None
                    else np.asarray(prediction.centroid).copy(),
                    "shadow_correction": shadow,
                    "direction": prediction.direction,
                    "decision_reason": prediction.decision_reason,
                    "gap_area_fraction": float(prediction.gap_area_fraction),
                    "uncertainty_fraction": float(prediction.uncertainty_fraction),
                    "global_uncertainty_fraction": float(
                        prediction.global_uncertainty_fraction
                    ),
                    "covered_query_fraction": float(
                        prediction.covered_query_fraction
                    ),
                    "candidate_stop": bool(candidate_stop),
                    "distance_mm": float(distance_mm),
                }
            )
        except BaseException as exc:
            self._disable(exc)

    @staticmethod
    def model_query_shape(prediction: AmplitudePhasePrediction) -> Tuple[int, int]:
        x_count = len(np.unique(prediction.query_coords[:, 0]))
        y_count = len(np.unique(prediction.query_coords[:, 1]))
        if x_count * y_count != len(prediction.query_coords):
            raise ValueError("Prediction query coordinates are not a regular grid")
        return y_count, x_count

    def finalize(self, output_path: Path) -> Optional[Path]:
        if not self._send(
            {"type": "finalize", "output_path": str(output_path)},
            priority=True,
        ):
            return None
        saved_path = None
        try:
            deadline = time.monotonic() + 5.0
            while time.monotonic() < deadline:
                timeout = max(0.01, deadline - time.monotonic())
                status = self.result_queue.get(timeout=timeout)
                if status.get("type") == "saved":
                    saved_path = Path(status["path"])
                    break
                if status.get("type") == "error":
                    print("[WARN] Plot save failed: %s" % status.get("error"))
                    break
        except queue.Empty:
            print("[WARN] Plot process did not acknowledge final save")
        if saved_path is None:
            self._disable(RuntimeError("final plot was not saved"))
        elif not self.live:
            self.enabled = False
            self._stop_process()
        return saved_path

    def close(self) -> None:
        if self.enabled:
            self._send({"type": "close"}, priority=True)
        self.enabled = False
        self._stop_process()

    def __del__(self):
        try:
            self.close()
        except BaseException:
            pass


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
    early_stopped: bool = False

    def response_payload(self) -> dict:
        thz_centroid = (
            None
            if self.prediction.direction == "good_contact"
            else self.prediction.centroid
        )
        detected = (
            thz_centroid is not None
            and self.prediction.direction != "good_contact"
        )
        stage_centroid = (
            None
            if thz_centroid is None
            else self.config.thz_to_stage(thz_centroid)
        )
        output_centroid = (
            None
            if thz_centroid is None
            else self.config.thz_to_output(thz_centroid)
        )
        force_thz_direction = (
            None
            if self.force_prior.contact is None
            else np.asarray(
                self.force_prior.contact.gap_direction_thz_xy,
                dtype=np.float64,
            )
        )
        force_stage_direction = (
            None
            if force_thz_direction is None
            else self.config.thz_to_stage(force_thz_direction)
        )
        x_mm = None if output_centroid is None else float(output_centroid[0])
        y_mm = None if output_centroid is None else float(output_centroid[1])
        latest_monitor = self.monitor_predictions[-1]
        executed_stop = next(
            (
                item for item in self.monitor_predictions
                if item.get("early_stop_executed")
            ),
            None,
        )
        shadow = shadow_correction_estimate(
            self.prediction, self.force_prior
        )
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
            "thz_x_mm": None
            if thz_centroid is None
            else float(thz_centroid[0]),
            "thz_y_mm": None
            if thz_centroid is None
            else float(thz_centroid[1]),
            "thz_coordinate_frame": "+X right, +Y up when facing the THz plane",
            "stage_to_thz_xy": [
                list(row) for row in self.config.stage_to_thz_xy
            ],
            "force_to_thz_xy": [
                list(row) for row in self.config.force.sensor_to_thz_xy
            ],
            "output_coordinate_transform": self.config.output_coordinate_transform,
            "air_gap_detected": bool(detected),
            "actionable_direction": bool(
                self.prediction.direction in ACTION_DIRECTIONS
            ),
            "direction": self.prediction.direction,
            "decision_reason": self.prediction.decision_reason,
            "direction_frame": "thz_front_view",
            "gap_area_fraction": self.prediction.gap_area_fraction,
            "maximum_gap_probability": float(
                np.max(self.prediction.gap_probability)
            ),
            "uncertainty_fraction": self.prediction.uncertainty_fraction,
            "covered_uncertainty_fraction": (
                self.prediction.uncertainty_fraction
            ),
            "global_uncertainty_fraction": (
                self.prediction.global_uncertainty_fraction
            ),
            "covered_query_fraction": self.prediction.covered_query_fraction,
            "force_prior_active": self.force_prior.active,
            "force_prior_strength": self.model.prior_strength,
            "force_prior_status": self.force_prior.status,
            "force_prior_reason": self.force_prior.reason,
            "force_gap_direction_thz_xy": None
            if force_thz_direction is None
            else force_thz_direction.tolist(),
            "force_gap_direction_stage_xy": None
            if force_stage_direction is None
            else force_stage_direction.tolist(),
            "force_xy_snr": None
            if self.force_prior.contact is None
            else self.force_prior.contact.xy_jump_snr,
            "shadow_correction": shadow,
            "stop_candidate": bool(
                latest_monitor["candidate_stop"]
            ),
            # Backward-compatible field name retained for old analysis code.
            "stop_candidate_monitor_only": bool(
                any(item.get("candidate_stop") for item in self.monitor_predictions)
            ),
            "stopping_strategy": (
                "covered_spot_uncertainty_safe_segment_boundary"
            ),
            "early_stopped": bool(self.early_stopped),
            "early_stop_wall_time": None
            if executed_stop is None
            else float(executed_stop["wall_time"]),
            "early_stop_scan_elapsed_s": None
            if executed_stop is None
            else float(executed_stop["scan_elapsed_s"]),
            "early_stop_segment_boundary_distance_mm": None
            if executed_stop is None
            else float(
                executed_stop.get(
                    "early_stop_segment_boundary_distance_mm",
                    self.distance_mm,
                )
            ),
            "scanned_distance_mm": self.distance_mm,
            "full_route_distance_mm": self.full_route_distance_mm,
            "contact_wait_s": self.contact_wait_s,
            "acquisition_sequence": "air_reference_then_new_contact_then_scan",
            "returned_home": self.returned_home,
            "rejected_coordinate_count": self.rejected_coordinate_count,
            "data_file": str(self.data_file),
            "plot_file": None if self.plot_file is None else str(self.plot_file),
            "model": self.model.artifact_name,
            "deployment_status": (
                "supervised_safe_segment_boundary_early_stop"
                if self.config.early_stop_enabled
                else "supervised_full_route_early_stop_disabled"
            ),
        }


class AirGapScanner:
    def __init__(
        self,
        model: AmplitudePhaseModelConfig,
        config: ClientConfig,
        force_manager: ForcePriorManager,
        feature_extractor: FeatureExtractor = compute_point_features,
        status_callback=None,
    ):
        self.model = model
        self.config = config
        self.force_manager = force_manager
        self.force_prior = None
        self.plotter = None
        self.feature_extractor = feature_extractor
        self.status_callback = status_callback

    def _status(self, state: str, **details) -> None:
        if self.status_callback is not None:
            self.status_callback(state, details)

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
            self.config.route_bounds, self.config.spiral_pitch_mm
        )
        self._validate_route(vertices)
        thz_vertices = self.config.stage_to_thz(vertices)
        segment_lengths = np.linalg.norm(np.diff(vertices, axis=0), axis=1)
        cumulative_vertices = np.concatenate([[0.0], np.cumsum(segment_lengths)])
        full_distance = float(cumulative_vertices[-1])
        gp = OnlineAmplitudePhaseGP(
            self.model,
            self.config.thz_bounds,
            self.config.query_grid_spacing_mm,
        )
        self._status("initializing_hardware")
        hardware.initialize()
        hardware.move_to(np.asarray([0.0, 0.0]))
        if self.config.turn_dwell_s > 0.0:
            print(
                "[STAGE] Reference position reached; waiting %.2f s"
                % self.config.turn_dwell_s
            )
            time.sleep(self.config.turn_dwell_s)
        print("[REFERENCE] Keep the probe in air; capturing THz reference")
        reference_request_start_wall = time.time()
        reference = hardware.get_pulse()
        reference_completed_wall = time.time()
        time_axis = hardware.get_time_axis()
        if len(reference) != len(time_axis):
            raise AirGapClientError("Reference waveform and time axis do not match")
        reference_completed_s = time.monotonic()
        print("[REFERENCE] Air reference captured")
        self._status(
            "waiting_for_contact",
            reference_request_start_wall=reference_request_start_wall,
            reference_completed_wall=reference_completed_wall,
        )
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
        if self.config.post_contact_settle_s > 0.0:
            self._status(
                "contact_settling",
                settle_s=self.config.post_contact_settle_s,
            )
            print(
                "[CONTACT] Settling for %.1f s before stage scanning"
                % self.config.post_contact_settle_s
            )
            time.sleep(self.config.post_contact_settle_s)
        scan_started_wall = time.time()
        self._status(
            "scanning",
            contact_wait_s=contact_wait_s,
            force_prior_status=self.force_prior.status,
        )
        plotter = LiveUncertaintyPlotter(
            self.config, self.model, thz_vertices, gp, self.force_prior
        )
        self.plotter = plotter
        monitor = AsyncPredictionMonitor(gp, self.force_prior)
        plotter.update_path(
            np.asarray(
                [self.config.stage_to_thz(hardware.get_position())]
            ),
            force_draw=True,
        )
        hardware.move_to(vertices[0])
        if self.config.turn_dwell_s > 0.0:
            print(
                "[STAGE] Route start reached; waiting %.2f s before first segment"
                % self.config.turn_dwell_s
            )
            time.sleep(self.config.turn_dwell_s)

        coordinates = []
        stage_coordinates = []
        waveforms = []
        amplitude_values = []
        phase_values = []
        sample_wall_times = []
        monitor_predictions = []
        monitor_decision_states = []
        monitor_gap_probabilities = []
        monitor_amplitude_widths = []
        monitor_phase_widths = []
        monitor_centroids = []
        rejected = 0
        consecutive_rejections = 0
        candidate_stable_count = 0
        previous_candidate_direction = None
        previous_candidate_centroid = None
        next_monitor_distance = self.config.monitor_update_distance_mm
        early_stop_requested = False
        early_stop_trigger_index = None
        scanned_distance = full_distance

        initial_position = hardware.get_position()
        if np.linalg.norm(initial_position - vertices[0]) > self.config.route_sample_tolerance_mm:
            raise HardwareSafetyError("Stage did not report the outer-in route start")
        self._append_sample(
            initial_position,
            hardware.get_pulse(),
            reference,
            time_axis,
            coordinates,
            stage_coordinates,
            waveforms,
            amplitude_values,
            phase_values,
            sample_wall_times,
            force=True,
        )
        plotter.update_path(np.asarray(coordinates), force_draw=True)

        def record_prediction(prediction, distance, allow_early_stop=True):
            nonlocal candidate_stable_count
            nonlocal early_stop_requested, early_stop_trigger_index
            nonlocal previous_candidate_direction, previous_candidate_centroid
            raw_candidate = self._candidate_stop(prediction, distance)
            direction_eligible = bool(
                prediction.direction
                in self.config.early_stop_allowed_directions
            )
            local_direction = prediction.direction in {
                "left", "right", "top", "bottom"
            }
            centroid = (
                None
                if prediction.centroid is None
                else np.asarray(prediction.centroid, dtype=np.float64)
            )
            same_direction = bool(
                prediction.direction == previous_candidate_direction
            )
            centroid_shift = None
            centroid_stable = not local_direction
            if (
                local_direction
                and centroid is not None
                and previous_candidate_centroid is not None
            ):
                centroid_shift = float(np.linalg.norm(
                    centroid - previous_candidate_centroid
                ))
                centroid_stable = bool(
                    centroid_shift
                    <= self.config.early_stop_centroid_tolerance_mm
                )
            consistent = bool(same_direction and centroid_stable)
            if raw_candidate and direction_eligible:
                candidate_stable_count = (
                    candidate_stable_count + 1 if consistent else 1
                )
                previous_candidate_direction = prediction.direction
                previous_candidate_centroid = (
                    None if centroid is None else centroid.copy()
                )
            else:
                candidate_stable_count = 0
                previous_candidate_direction = None
                previous_candidate_centroid = None
            candidate = bool(
                raw_candidate
                and direction_eligible
                and candidate_stable_count >= max(
                    self.model.stop_stable_updates,
                    self.config.early_stop_stable_updates,
                )
            )
            stop_scheduled = bool(
                allow_early_stop
                and self.config.early_stop_enabled
                and candidate
            )
            summary = prediction.summary(distance)
            shadow = shadow_correction_estimate(
                prediction, self.force_prior
            )
            summary.update(
                {
                    "wall_time": time.time(),
                    "scan_elapsed_s": time.time() - scan_started_wall,
                    "candidate_condition_met": raw_candidate,
                    "candidate_direction_eligible": direction_eligible,
                    "candidate_direction_consistent": same_direction,
                    "candidate_centroid_stable": centroid_stable,
                    "candidate_centroid_shift_mm": centroid_shift,
                    "candidate_stop": candidate,
                    "candidate_stable_update_count": candidate_stable_count,
                    "early_stop_executed": False,
                    "stopping_mode": (
                        "covered_spot_uncertainty_safe_segment_boundary"
                    ),
                    "stopping_uncertainty_scope": (
                        "query cells within spot_size_mm/2 of acquired path"
                    ),
                    "shadow_correction": shadow,
                }
            )
            monitor_predictions.append(summary)
            if allow_early_stop:
                # Only the newest completed prediction may authorize the next
                # segment to be skipped. A later contradictory/uncertain map
                # cancels an earlier request before the segment boundary.
                early_stop_requested = stop_scheduled
                early_stop_trigger_index = (
                    len(monitor_predictions) - 1
                    if stop_scheduled
                    else None
                )
            monitor_decision_states.append(
                np.asarray(prediction.decision_state, dtype=np.uint8).copy()
            )
            monitor_gap_probabilities.append(
                np.asarray(prediction.gap_probability, dtype=np.float64).copy()
            )
            monitor_amplitude_widths.append(
                np.asarray(
                    prediction.amplitude.upper - prediction.amplitude.mean,
                    dtype=np.float64,
                ).copy()
            )
            monitor_phase_widths.append(
                np.asarray(
                    prediction.phase.upper - prediction.phase.mean,
                    dtype=np.float64,
                ).copy()
            )
            monitor_centroids.append(
                [float("nan"), float("nan")]
                if prediction.centroid is None
                else np.asarray(prediction.centroid, dtype=np.float64).tolist()
            )
            plotter.update_prediction(prediction, distance, candidate)
            print(
                "[GP] distance=%.1f mm covered_uncertainty=%.3f "
                "global_uncertainty=%.3f covered_query=%.3f "
                "covered_air=%.3f observed_air=%d/%d direction=%s "
                "reason=%s prior=%s candidate_stop=%s early_stop=%s"
                % (
                    distance,
                    prediction.uncertainty_fraction,
                    prediction.global_uncertainty_fraction,
                    prediction.covered_query_fraction,
                    prediction.gap_area_fraction,
                    prediction.observed_air_count,
                    prediction.observation_count,
                    prediction.direction,
                    prediction.decision_reason,
                    self.force_prior.status,
                    candidate,
                    "scheduled at segment boundary"
                    if stop_scheduled
                    else "continue",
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
                        stage_coordinates,
                        waveforms,
                        amplitude_values,
                        phase_values,
                        sample_wall_times,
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
                # A /move request owns the complete straight segment.  Wait for
                # the pending prediction here so an early stop is acted on only
                # after that request has completed; sending home while /move is
                # still active can disconnect the stage server.
                collected = monitor.collect(wait=True)
                if collected is not None:
                    record_prediction(*collected)
                if early_stop_requested:
                    scanned_distance = float(
                        cumulative_vertices[segment_index + 1]
                    )
                    if early_stop_trigger_index is not None:
                        trigger = monitor_predictions[early_stop_trigger_index]
                        trigger["early_stop_executed"] = True
                        trigger["early_stop_segment_boundary_distance_mm"] = (
                            scanned_distance
                        )
                    self._status(
                        "early_stopping",
                        distance_mm=scanned_distance,
                        full_route_distance_mm=full_distance,
                        direction=monitor_predictions[
                            early_stop_trigger_index
                        ].get("direction")
                        if early_stop_trigger_index is not None
                        else None,
                    )
                    print(
                        "[EARLY STOP] Stable decision reached; current straight "
                        "segment is complete at %.1f/%.1f mm. Returning home."
                        % (scanned_distance, full_distance)
                    )
                    break
                if self._is_turn(vertices, segment_index):
                    print(
                        "[STAGE] Corner reached; waiting %.2f s before next segment"
                        % self.config.turn_dwell_s
                    )
                    time.sleep(self.config.turn_dwell_s)

            collected = monitor.collect(wait=True)
            if collected is not None:
                record_prediction(*collected, allow_early_stop=False)
            final_prediction = gp.predict(
                np.asarray(coordinates),
                np.asarray(amplitude_values),
                np.asarray(phase_values),
                self.force_prior,
            )
            record_prediction(
                final_prediction,
                scanned_distance,
                allow_early_stop=False,
            )
        finally:
            monitor.close()

        data_file = self._save_scan(
            vertices,
            thz_vertices,
            np.asarray(coordinates),
            np.asarray(stage_coordinates),
            np.asarray(waveforms),
            reference,
            time_axis,
            np.asarray(amplitude_values),
            np.asarray(phase_values),
            np.asarray(sample_wall_times),
            final_prediction,
            monitor_predictions,
            {
                "decision_state": monitor_decision_states,
                "gap_probability": monitor_gap_probabilities,
                "amplitude_width": monitor_amplitude_widths,
                "phase_width": monitor_phase_widths,
                "centroid": monitor_centroids,
            },
            full_distance,
            scanned_distance,
            early_stop_requested,
            contact_wait_s,
            rejected,
            reference_request_start_wall,
            reference_completed_wall,
            scan_started_wall,
            time.time(),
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
            distance_mm=scanned_distance,
            full_route_distance_mm=full_distance,
            contact_wait_s=contact_wait_s,
            returned_home=returned_home,
            rejected_coordinate_count=rejected,
            monitor_predictions=monitor_predictions,
            model=self.model,
            config=self.config,
            early_stopped=early_stop_requested,
        )

    def _validate_route(self, vertices: np.ndarray) -> None:
        if not np.all(np.isfinite(vertices)):
            raise HardwareSafetyError("Route contains non-finite coordinates")
        if np.any(vertices < self.config.soft_limit_min_mm) or np.any(
            vertices > self.config.soft_limit_max_mm
        ):
            raise HardwareSafetyError("Route exceeds configured stage limits")

    def _is_turn(self, vertices: np.ndarray, segment_index: int) -> bool:
        if self.config.turn_dwell_s <= 0.0 or segment_index + 2 >= len(vertices):
            return False
        current = vertices[segment_index + 1] - vertices[segment_index]
        following = vertices[segment_index + 2] - vertices[segment_index + 1]
        current_norm = float(np.linalg.norm(current))
        following_norm = float(np.linalg.norm(following))
        if current_norm <= 1e-12 or following_norm <= 1e-12:
            return False
        cosine = float(current @ following / (current_norm * following_norm))
        return not math.isclose(cosine, 1.0, abs_tol=1e-9)

    def _append_sample(
        self,
        position,
        pulse,
        reference,
        time_axis,
        coordinates,
        stage_coordinates,
        waveforms,
        amplitude_values,
        phase_values,
        sample_wall_times,
        force,
    ) -> bool:
        position = np.asarray(position, dtype=np.float64).reshape(-1)
        if position.shape != (2,) or not np.all(np.isfinite(position)):
            raise HardwareSafetyError("Invalid measured stage coordinate")
        if np.any(position < self.config.soft_limit_min_mm) or np.any(
            position > self.config.soft_limit_max_mm
        ):
            raise HardwareSafetyError("Measured coordinate exceeds stage limits")
        if stage_coordinates and not force:
            if np.linalg.norm(position - stage_coordinates[-1]) < self.config.minimum_sample_spacing_mm:
                return False
        pulse = np.asarray(pulse, dtype=np.float64).reshape(-1)
        features = self.feature_extractor(pulse, reference, time_axis, self.model)
        stage_coordinates.append(position.copy())
        coordinates.append(self.config.stage_to_thz(position))
        waveforms.append(pulse.copy())
        amplitude_values.append(float(features.amplitude_error_log))
        phase_values.append(float(features.phase_error_log))
        sample_wall_times.append(time.time())
        return True

    def _save_scan(
        self,
        stage_vertices,
        thz_vertices,
        coordinates,
        stage_coordinates,
        waveforms,
        reference,
        time_axis,
        amplitude_values,
        phase_values,
        sample_wall_times,
        prediction,
        monitor_predictions,
        monitor_snapshots,
        full_distance,
        scanned_distance,
        early_stopped,
        contact_wait_s,
        rejected,
        reference_request_start_wall,
        reference_completed_wall,
        scan_started_wall,
        scan_completed_wall,
    ) -> Path:
        self.config.output_dir.mkdir(parents=True, exist_ok=True)
        stamp = datetime.now(timezone.utc).strftime("%Y%m%dT%H%M%S_%fZ")
        path = self.config.output_dir / ("airgap_force_prior_%s.npz" % stamp)
        executed_stop = next(
            (
                item for item in monitor_predictions
                if item.get("early_stop_executed")
            ),
            None,
        )
        np.savez_compressed(
            path,
            time=np.asarray(time_axis, dtype=np.float64),
            coords=np.asarray(coordinates, dtype=np.float64),
            stage_coords=np.asarray(stage_coordinates, dtype=np.float64),
            wfs=np.asarray(waveforms, dtype=np.float64),
            ref_start=np.asarray(reference, dtype=np.float64),
            amplitude_error_log=np.asarray(amplitude_values, dtype=np.float64),
            phase_error_log=np.asarray(phase_values, dtype=np.float64),
            sample_wall_times=np.asarray(sample_wall_times, dtype=np.float64),
            route_vertices=np.asarray(thz_vertices, dtype=np.float64),
            stage_route_vertices=np.asarray(stage_vertices, dtype=np.float64),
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
            predicted_global_mean_air_mask=(
                prediction.global_mean_air_mask.astype(np.uint8)
            ),
            predicted_covered_mask=prediction.covered_mask.astype(np.uint8),
            predicted_decision_state=prediction.decision_state,
            decision_state_meaning=np.asarray(
                ["0=definite_good", "1=uncertain", "2=definite_air"]
            ),
            shadow_correction=json.dumps(
                shadow_correction_estimate(prediction, self.force_prior),
                sort_keys=True,
            ),
            force_prior=json.dumps(
                self.force_prior.serializable(), sort_keys=True
            ),
            monitor_predictions=json.dumps(monitor_predictions, sort_keys=True),
            monitor_decision_state=np.asarray(
                monitor_snapshots["decision_state"], dtype=np.uint8
            ),
            monitor_gap_probability=np.asarray(
                monitor_snapshots["gap_probability"], dtype=np.float64
            ),
            monitor_amplitude_width=np.asarray(
                monitor_snapshots["amplitude_width"], dtype=np.float64
            ),
            monitor_phase_width=np.asarray(
                monitor_snapshots["phase_width"], dtype=np.float64
            ),
            monitor_centroid=np.asarray(
                monitor_snapshots["centroid"], dtype=np.float64
            ),
            reference_request_start_wall=float(reference_request_start_wall),
            reference_completed_wall=float(reference_completed_wall),
            scan_started_wall=float(scan_started_wall),
            scan_completed_wall=float(scan_completed_wall),
            full_route_distance_mm=float(full_distance),
            scanned_distance_mm=float(scanned_distance),
            contact_wait_s=float(contact_wait_s),
            acquisition_sequence="air_reference_then_new_contact_then_scan",
            early_stop_executed=int(bool(early_stopped)),
            early_stop_wall_time=float("nan")
            if executed_stop is None
            else float(executed_stop["wall_time"]),
            early_stop_scan_elapsed_s=float("nan")
            if executed_stop is None
            else float(executed_stop["scan_elapsed_s"]),
            early_stop_segment_boundary_distance_mm=float("nan")
            if executed_stop is None
            else float(
                executed_stop.get(
                    "early_stop_segment_boundary_distance_mm",
                    scanned_distance,
                )
            ),
            stopping_mode="covered_spot_uncertainty_safe_segment_boundary",
            covered_uncertainty_fraction=float(
                prediction.uncertainty_fraction
            ),
            global_uncertainty_fraction=float(
                prediction.global_uncertainty_fraction
            ),
            covered_query_fraction=float(prediction.covered_query_fraction),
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
            model, config.thz_bounds, config.force
        )
        self.scan_lock = threading.Lock()
        self.scan_status_lock = threading.Lock()
        self.scan_sequence = 0
        self.current_scan_status = {
            "state": "idle",
            "scan_id": 0,
            "wall_time": time.time(),
        }
        self.retained_plotter = None

    def _set_scan_status(self, state: str, scan_id: int, **details) -> None:
        payload = {
            "state": str(state),
            "scan_id": int(scan_id),
            "wall_time": time.time(),
        }
        payload.update(details)
        with self.scan_status_lock:
            self.current_scan_status = payload

    def scan_status(self):
        with self.scan_status_lock:
            return dict(self.current_scan_status), 200

    def health(self):
        vertices = rectangular_spiral_vertices(
            self.config.route_bounds, self.config.spiral_pitch_mm
        )
        route_length = float(
            np.sum(np.linalg.norm(np.diff(vertices, axis=0), axis=1))
        )
        route_start_transfer = float(np.linalg.norm(vertices[0]))
        route_return_transfer = (
            float(np.linalg.norm(vertices[-1]))
            if self.config.return_home
            else 0.0
        )
        return (
            {
                "status": "ready" if self.config.hardware_enabled else "disabled",
                "hardware_enabled": self.config.hardware_enabled,
                "early_stop_enabled": self.config.early_stop_enabled,
                "stopping_mode": (
                    "covered_spot_uncertainty_safe_segment_boundary"
                ),
                "early_stop_stable_updates": (
                    self.config.early_stop_stable_updates
                ),
                "early_stop_centroid_tolerance_mm": (
                    self.config.early_stop_centroid_tolerance_mm
                ),
                "early_stop_allowed_directions": list(
                    self.config.early_stop_allowed_directions
                ),
                "stopping_uncertainty_scope": (
                    "query cells within spot_size_mm/2 of acquired path"
                ),
                "stopping_uncertainty_threshold": (
                    self.model.uncertainty_stop_threshold
                ),
                "minimum_observed_air_points": (
                    self.model.minimum_observed_air_points
                ),
                "minimum_gap_area_fraction": (
                    self.model.minimum_gap_area_fraction
                ),
                "plot_enabled": self.config.plot_enabled,
                "live_plot_enabled": self.config.live_plot_enabled,
                "plot_process_mode": "spawn_isolated",
                "final_plot_persistence": "until_next_scan_or_window_close",
                "stage_server_url": self.config.server_url,
                "scan_bounds_mm": list(self.config.bounds),
                "route_bounds_mm": list(self.config.route_bounds),
                "route_inset_mm": self.config.route_inset_mm,
                "spiral_pitch_mm": self.config.spiral_pitch_mm,
                "spot_size_mm": self.model.spot_size_mm,
                "turn_dwell_s": self.config.turn_dwell_s,
                "stage_request_retries": self.config.stage_request_retries,
                "stage_retry_delay_s": self.config.stage_retry_delay_s,
                "monitor_update_distance_mm": self.config.monitor_update_distance_mm,
                "contact_wait_timeout_s": self.config.contact_wait_timeout_s,
                "post_contact_settle_s": self.config.post_contact_settle_s,
                "acquisition_sequence": "air_reference_then_new_contact_then_scan",
                "coordinate_frames": {
                    "stage_to_thz_xy": [
                        list(row) for row in self.config.stage_to_thz_xy
                    ],
                    "force_to_thz_xy": [
                        list(row) for row in self.config.force.sensor_to_thz_xy
                    ],
                    "thz": "+X right, +Y up when facing the THz plane",
                    "output": self.config.output_coordinate_transform,
                },
                "full_route_distance_mm": route_length,
                "route_start_transfer_distance_mm": route_start_transfer,
                "route_return_transfer_distance_mm": route_return_transfer,
                "post_reference_commanded_distance_mm": (
                    route_start_transfer
                    + route_length
                    + route_return_transfer
                ),
                "model": self.model.artifact_name,
                "force_prior_strength": self.model.prior_strength,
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
        self.scan_sequence += 1
        scan_id = self.scan_sequence
        self._set_scan_status("starting", scan_id)
        scanner = None
        try:
            if self.retained_plotter is not None:
                self.retained_plotter.close()
                self.retained_plotter = None
            scanner = AirGapScanner(
                self.model,
                self.config,
                self.force_manager,
                status_callback=lambda state, details: self._set_scan_status(
                    state,
                    scan_id,
                    **details,
                ),
            )
            result = scanner.run(self.hardware_factory())
            self.retained_plotter = scanner.plotter
            payload = result.response_payload()
            self._set_scan_status(
                "completed",
                scan_id,
                data_file=payload.get("data_file"),
                plot_file=payload.get("plot_file"),
            )
            return payload, 200
        except Exception as exc:
            if scanner is not None and scanner.plotter is not None:
                scanner.plotter.close()
            traceback.print_exc()
            self._set_scan_status(
                "failed",
                scan_id,
                error=str(exc),
                error_type=type(exc).__name__,
            )
            return {"error": str(exc), "type": type(exc).__name__}, 500
        finally:
            self.scan_lock.release()


def load_configs():
    artifact = Path(
        os.getenv("AIRGAP_MODEL_ARTIFACT", str(DEFAULT_MODEL_ARTIFACT))
    )
    model = AmplitudePhaseModelConfig.load(artifact)
    strength_value = os.getenv("AIRGAP_FORCE_PRIOR_STRENGTH")
    if strength_value is not None:
        strength = float(strength_value)
        if not 0.0 <= strength <= 1.0:
            raise ValueError(
                "AIRGAP_FORCE_PRIOR_STRENGTH must be between 0 and 1"
            )
        model = replace(model, prior_strength=strength)
    uncertainty_value = os.getenv(
        "AIRGAP_COVERED_UNCERTAINTY_THRESHOLD"
    )
    if uncertainty_value is not None:
        uncertainty_threshold = float(uncertainty_value)
        if not 0.0 <= uncertainty_threshold <= 1.0:
            raise ValueError(
                "AIRGAP_COVERED_UNCERTAINTY_THRESHOLD must be between 0 and 1"
            )
        model = replace(
            model,
            uncertainty_stop_threshold=uncertainty_threshold,
        )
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

    @flask_app.route("/scan_status", methods=["GET"])
    def scan_status():
        payload, status = service.scan_status()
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
            elif path == "/scan_status":
                payload, status = service.scan_status()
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
    # The validation orchestrator polls /scan_status while /main1 is blocked
    # waiting for force contact. Plotting already runs in an isolated process,
    # and scan_lock still prevents concurrent scans, so threaded read-only
    # status requests are safe here.
    server = ThreadingHTTPServer(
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
    parser.add_argument("--force-prior-strength", type=float)
    parser.add_argument("--covered-uncertainty-threshold", type=float)
    parser.add_argument("--no-live-plot", action="store_true")
    parser.add_argument("--builtin-http", action="store_true")
    parser.add_argument("--stage-server-url")
    parser.add_argument("--spiral-pitch-mm", type=float)
    parser.add_argument("--route-inset-mm", type=float)
    parser.add_argument("--monitor-update-distance-mm", type=float)
    args = parser.parse_args()

    model, config = load_configs()
    if args.enable_stage:
        config = replace(config, hardware_enabled=True)
    if args.disable_force_prior:
        config = replace(config, force=replace(config.force, enabled=False))
    if args.force_prior_strength is not None:
        if not 0.0 <= args.force_prior_strength <= 1.0:
            parser.error("--force-prior-strength must be between 0 and 1")
        model = replace(model, prior_strength=args.force_prior_strength)
    if args.covered_uncertainty_threshold is not None:
        if not 0.0 <= args.covered_uncertainty_threshold <= 1.0:
            parser.error(
                "--covered-uncertainty-threshold must be between 0 and 1"
            )
        model = replace(
            model,
            uncertainty_stop_threshold=args.covered_uncertainty_threshold,
        )
    if args.no_live_plot:
        config = replace(config, live_plot_enabled=False)
    if args.stage_server_url:
        config = replace(config, server_url=args.stage_server_url.rstrip("/"))
    if args.spiral_pitch_mm is not None:
        config = replace(config, spiral_pitch_mm=args.spiral_pitch_mm)
    if args.route_inset_mm is not None:
        config = replace(config, route_inset_mm=args.route_inset_mm)
    if args.monitor_update_distance_mm is not None:
        config = replace(
            config,
            monitor_update_distance_mm=args.monitor_update_distance_mm,
        )
    config.validate()
    vertices = rectangular_spiral_vertices(
        config.route_bounds, config.spiral_pitch_mm
    )
    route_length = float(
        np.sum(np.linalg.norm(np.diff(vertices, axis=0), axis=1))
    )
    route_start_transfer = float(np.linalg.norm(vertices[0]))
    route_return_transfer = (
        float(np.linalg.norm(vertices[-1])) if config.return_home else 0.0
    )
    print("Model: %s" % model.artifact_path)
    print("Stage server: %s" % config.server_url)
    print("Hardware movement enabled: %s" % config.hardware_enabled)
    print("Force prior requested: %s" % config.force.enabled)
    print("Force prior strength: %.3f" % model.prior_strength)
    print("Force topic: %s" % config.force.topic)
    print("Force-to-THz XY: %s" % (config.force.sensor_to_thz_xy,))
    print("Force minimum XY SNR: %.3f" % config.force.minimum_xy_snr)
    print(
        "Force minimum Fz contact score: %.3f"
        % config.force.minimum_z_derivative_score
    )
    print(
        "Force contact gate: %.3f N sustained for %.3f s"
        % (
            config.force.contact_force_threshold_n,
            config.force.contact_confirmation_s,
        )
    )
    print("Contact wait timeout: %.1f s" % config.contact_wait_timeout_s)
    print("Acquisition sequence: air reference -> new contact -> stage scan")
    print("Full prediction bounds: %s" % (config.bounds,))
    print("Stage route bounds: %s" % (config.route_bounds,))
    print("Route inset: %.3f mm" % config.route_inset_mm)
    print("Route pitch: %.3f mm" % config.spiral_pitch_mm)
    print("Stage turn dwell: %.3f s" % config.turn_dwell_s)
    print(
        "Stage transient retries: %d with %.3f s delay"
        % (config.stage_request_retries, config.stage_retry_delay_s)
    )
    print("THz frame: x_thz=-y_stage, y_thz=-x_stage")
    print("Full route: %.3f mm" % route_length)
    print("Center-to-route-start transfer: %.3f mm" % route_start_transfer)
    print(
        "Post-reference commanded travel: %.3f mm"
        % (route_start_transfer + route_length + route_return_transfer)
    )
    print(
        "GP monitor update target: %.3f mm" % config.monitor_update_distance_mm
    )
    print(
        "Early stop: %s after %d stable updates; directions=%s; "
        "execution=safe segment boundary"
        % (
            "enabled" if config.early_stop_enabled else "disabled",
            config.early_stop_stable_updates,
            ",".join(config.early_stop_allowed_directions),
        )
    )
    print(
        "Covered-footprint uncertainty monitor threshold: %.3f"
        % model.uncertainty_stop_threshold
    )
    print(
        "EARLY STOP EXECUTION: %s"
        % (
            "ENABLED at safe segment boundaries"
            if config.early_stop_enabled
            else "DISABLED"
        )
    )
    print("Matplotlib process: spawn-isolated from scan/HTTP execution")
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
                # /main1 waits for a new force contact. Keep /scan_status and
                # /health responsive to the validation orchestrator meanwhile.
                threaded=True,
            )
            return
    run_builtin_server(model, config)


if __name__ == "__main__":
    main()
