"""Candidate live force-prior adapter; it does not modify the current client.

The caller owns force acquisition and passes a short contact-window array.  A
failed quality gate returns constant GP means, which is the THz-only fallback.
"""

from __future__ import annotations

from dataclasses import asdict, dataclass
import json
from pathlib import Path
import sys

import numpy as np


MODULE_DIR = Path(__file__).resolve().parents[1]
if str(MODULE_DIR) not in sys.path:
    sys.path.insert(0, str(MODULE_DIR))

from force_prior import (  # noqa: E402
    ContactTransient,
    DirectionalFeatureMean,
    ForceTrace,
    MeanFunction,
    detect_contact_transient,
)


FEATURES = ("amplitude_error_log", "phase_error_log")


@dataclass(frozen=True)
class ForcePriorQualityConfig:
    minimum_xy_jump_snr: float = 3.0
    minimum_direction_concentration: float = 0.90
    prior_strength: float = 1.0


@dataclass(frozen=True)
class ForcePriorBuildResult:
    transient: ContactTransient
    force_prior_enabled: bool
    fallback_reason: str
    mean_functions: dict[str, MeanFunction]
    quality_config: ForcePriorQualityConfig

    def serializable(self) -> dict:
        return {
            "transient": self.transient.serializable(),
            "force_prior_enabled": self.force_prior_enabled,
            "fallback_reason": self.fallback_reason,
            "quality_config": asdict(self.quality_config),
        }


def constant_mean(value: float) -> MeanFunction:
    return lambda coordinates: np.full(
        len(np.asarray(coordinates)), float(value), dtype=np.float64
    )


def load_prior_slopes(run_metadata_path: Path) -> dict:
    with Path(run_metadata_path).open() as stream:
        metadata = json.load(stream)
    return metadata["prior_calibration"]["directional_feature_slopes"]


def build_live_force_prior(
    time_s: np.ndarray,
    force_xyz: np.ndarray,
    bounds: tuple[float, float, float, float],
    gp_parameters: dict,
    directional_slopes: dict,
    *,
    quality: ForcePriorQualityConfig | None = None,
    frame_id: str = "base_link",
) -> ForcePriorBuildResult:
    """Create per-feature mean functions from one live contact transient."""

    quality = quality or ForcePriorQualityConfig()
    trace = ForceTrace(
        bag_path=Path("live_force_window"),
        topic="live",
        frame_id=frame_id,
        time_s=np.asarray(time_s, dtype=np.float64),
        force_xyz=np.asarray(force_xyz, dtype=np.float64),
    )
    transient = detect_contact_transient(trace)
    reasons = []
    if transient.xy_jump_snr < quality.minimum_xy_jump_snr:
        reasons.append(
            f"xy_jump_snr={transient.xy_jump_snr:.3f} below "
            f"{quality.minimum_xy_jump_snr:.3f}"
        )
    if (
        transient.settled_direction_concentration
        < quality.minimum_direction_concentration
    ):
        reasons.append(
            "settled direction concentration "
            f"{transient.settled_direction_concentration:.3f} below "
            f"{quality.minimum_direction_concentration:.3f}"
        )
    enabled = not reasons
    means = {}
    for feature in FEATURES:
        global_mean = float(gp_parameters[feature]["target_mean"])
        if enabled:
            means[feature] = DirectionalFeatureMean(
                global_mean=global_mean,
                contact_to_gap_slope=float(
                    directional_slopes[feature]["contact_to_gap_slope"]
                ),
                gap_direction_image_xy=transient.gap_direction_image_xy,
                bounds=bounds,
                strength=quality.prior_strength,
            )
        else:
            means[feature] = constant_mean(global_mean)
    return ForcePriorBuildResult(
        transient=transient,
        force_prior_enabled=enabled,
        fallback_reason="; ".join(reasons),
        mean_functions=means,
        quality_config=quality,
    )

