#!/usr/bin/env python3
"""Confidence-aware Air Gap correction diagnostics.

This module is intentionally control-free.  It estimates correction features
from a saved/live GP map but never converts them to a robot angle itself.  The
THz bridge may consume these features through its separately bounded and
logged ``smart_bounded_v1`` policy.
"""

from __future__ import annotations

from typing import Optional

import numpy as np


SHADOW_ESTIMATOR_VERSION = 1


def _finite_vector(values, length=2) -> Optional[np.ndarray]:
    if values is None:
        return None
    vector = np.asarray(values, dtype=np.float64).reshape(-1)
    if len(vector) != length or not np.all(np.isfinite(vector)):
        return None
    return vector


def _normalized_direction(values) -> Optional[np.ndarray]:
    vector = _finite_vector(values)
    if vector is None:
        return None
    magnitude = float(np.linalg.norm(vector))
    if magnitude <= 1e-12:
        return None
    return vector / magnitude


def _uncertainty_reliability(width, covered) -> np.ndarray:
    """Convert an uncalibrated uncertainty width to a relative [0, 1] weight."""

    if width is None:
        return np.ones(len(covered), dtype=np.float64)
    values = np.asarray(width, dtype=np.float64).reshape(-1)
    if len(values) != len(covered):
        raise ValueError("uncertainty width and covered mask sizes differ")
    finite = covered & np.isfinite(values) & (values >= 0.0)
    if not np.any(finite):
        return np.ones(len(covered), dtype=np.float64)
    positive = values[finite & (values > 0.0)]
    scale = float(np.quantile(positive, 0.90)) if len(positive) else 1.0
    scale = max(scale, 1e-12)
    output = np.zeros(len(covered), dtype=np.float64)
    output[finite] = np.exp(-values[finite] / scale)
    return output


def _weighted_plane(
    coordinates: np.ndarray,
    values: np.ndarray,
    weights: np.ndarray,
):
    minimum = np.min(coordinates, axis=0)
    maximum = np.max(coordinates, axis=0)
    center = 0.5 * (minimum + maximum)
    scale = np.maximum(0.5 * (maximum - minimum), 1e-9)
    design = np.column_stack(
        [np.ones(len(coordinates)), (coordinates - center) / scale]
    )
    weighted_design = weights[:, None] * design
    normal = design.T @ weighted_design
    # The slope regularizer only stabilizes a nearly uniform/saturated map.
    normal += np.diag([0.0, 1e-3, 1e-3])
    rhs = design.T @ (weights * values)
    coefficients = np.linalg.solve(normal, rhs)
    fitted = design @ coefficients
    weighted_mean = float(np.average(values, weights=weights))
    total = float(np.sum(weights * np.square(values - weighted_mean)))
    residual = float(np.sum(weights * np.square(values - fitted)))
    r_squared = 0.0 if total <= 1e-12 else max(-1.0, 1.0 - residual / total)
    gradient = coefficients[1:] / scale
    return coefficients, gradient, r_squared


def estimate_airgap_shadow(
    query_coords,
    gap_probability,
    covered_mask,
    *,
    amplitude_uncertainty=None,
    phase_uncertainty=None,
    gap_area_fraction=None,
    legacy_centroid=None,
    legacy_direction=None,
    force_direction=None,
    global_area_threshold=0.35,
):
    """Return JSON-safe shadow correction features in the THz XY frame.

    ``direction_thz_xy`` points toward increasing predicted air gap.  Its
    magnitude is deliberately not interpreted as an angle; that calibration is
    learned offline from robot-pose and post-correction labels.
    """

    coordinates = np.asarray(query_coords, dtype=np.float64)
    probability = np.asarray(gap_probability, dtype=np.float64).reshape(-1)
    covered = np.asarray(covered_mask, dtype=bool).reshape(-1)
    if coordinates.ndim != 2 or coordinates.shape[1] != 2:
        raise ValueError("query coordinates must have shape (N, 2)")
    if len(coordinates) != len(probability) or len(probability) != len(covered):
        raise ValueError("query, probability and covered sizes differ")
    valid = covered & np.isfinite(probability) & np.all(
        np.isfinite(coordinates), axis=1
    )
    if np.sum(valid) < 3:
        return {
            "version": SHADOW_ESTIMATOR_VERSION,
            "mode": "insufficient_data",
            "strategy": "do_not_correct",
            "reason": "fewer_than_three_covered_probability_cells",
            "apply_to_robot": False,
            "angle_calibrated": False,
        }

    probability = np.clip(probability, 0.001, 0.999)
    amplitude_reliability = _uncertainty_reliability(
        amplitude_uncertainty, valid
    )
    phase_reliability = _uncertainty_reliability(phase_uncertainty, valid)
    uncertainty_reliability = np.sqrt(
        amplitude_reliability * phase_reliability
    )
    probability_confidence = np.clip(2.0 * np.abs(probability - 0.5), 0.0, 1.0)
    reliability = uncertainty_reliability * probability_confidence

    # This centroid uses continuous air probability and explicitly downweights
    # high-uncertainty cells.  It is a diagnostic fallback, not a complete
    # planar tilt estimator.
    air_evidence = np.square(np.clip(2.0 * probability - 1.0, 0.0, 1.0))
    centroid_weights = np.where(valid, air_evidence * uncertainty_reliability, 0.0)
    weight_sum = float(np.sum(centroid_weights))
    soft_centroid = None
    soft_offset = None
    if weight_sum > 1e-12:
        soft_centroid = np.sum(
            coordinates * centroid_weights[:, None], axis=0
        ) / weight_sum
        bounds_center = 0.5 * (
            np.min(coordinates[valid], axis=0)
            + np.max(coordinates[valid], axis=0)
        )
        soft_offset = soft_centroid - bounds_center

    selected_probability = probability[valid]
    selected_coordinates = coordinates[valid]
    selected_reliability = np.maximum(reliability[valid], 0.02)
    logits = np.log(selected_probability / (1.0 - selected_probability))
    _, gradient, fit_r_squared = _weighted_plane(
        selected_coordinates,
        logits,
        selected_reliability,
    )
    gradient_norm = float(np.linalg.norm(gradient))
    gradient_direction = _normalized_direction(gradient)
    probability_p10 = float(np.quantile(selected_probability, 0.10))
    probability_p90 = float(np.quantile(selected_probability, 0.90))
    probability_contrast = probability_p90 - probability_p10

    area = (
        float(gap_area_fraction)
        if gap_area_fraction is not None
        else float(np.mean(selected_probability >= 0.5))
    )
    global_gap = bool(legacy_direction == "global" or area >= global_area_threshold)
    saturated_global = bool(global_gap and area >= 0.80 and probability_contrast < 0.10)
    gradient_reliable = bool(
        probability_contrast >= 0.10
        and gradient_norm >= 0.02
        and fit_r_squared >= 0.20
    )
    soft_direction = _normalized_direction(soft_offset)
    soft_offset_norm = (
        0.0 if soft_offset is None else float(np.linalg.norm(soft_offset))
    )
    force_unit = _normalized_direction(force_direction)

    if legacy_direction == "good_contact" and area < 0.05:
        mode = "good_contact"
        strategy = "do_not_correct"
        chosen_direction = None
        reason = "air_gap_area_below_action_threshold"
    elif gradient_reliable:
        mode = "global" if global_gap else "local"
        strategy = "probability_gradient"
        chosen_direction = gradient_direction
        reason = "confidence_weighted_logit_plane_has_directional_contrast"
    elif not global_gap and soft_direction is not None and soft_offset_norm >= 0.5:
        mode = "local"
        strategy = "confidence_weighted_centroid"
        chosen_direction = soft_direction
        reason = "local_gap_without_reliable_probability_plane"
    elif force_unit is not None:
        mode = "global_saturated" if saturated_global else "ambiguous"
        strategy = "force_direction_active_probe"
        chosen_direction = force_unit
        reason = "probability_map_has_no_reliable_direction;probe_before_correction"
    else:
        mode = "global_saturated" if saturated_global else "ambiguous"
        strategy = "active_probe_required"
        chosen_direction = None
        reason = "probability_map_has_no_reliable_direction_or_force_prior"

    legacy = _finite_vector(legacy_centroid)
    payload = {
        "version": SHADOW_ESTIMATOR_VERSION,
        "coordinate_frame": "thz_front_view_mm",
        "mode": mode,
        "strategy": strategy,
        "reason": reason,
        "apply_to_robot": False,
        "angle_calibrated": False,
        "recommended_probe_step_deg": 2.0
        if "active_probe" in strategy
        else 0.0,
        "gap_area_fraction": area,
        "global_gap": global_gap,
        "saturated_global_gap": saturated_global,
        "covered_cell_count": int(np.sum(valid)),
        "probability_p10": probability_p10,
        "probability_p90": probability_p90,
        "probability_contrast": probability_contrast,
        "mean_probability_confidence": float(
            np.mean(probability_confidence[valid])
        ),
        "mean_uncertainty_reliability": float(
            np.mean(uncertainty_reliability[valid])
        ),
        "legacy_centroid_thz_mm": None if legacy is None else legacy.tolist(),
        "soft_centroid_thz_mm": None
        if soft_centroid is None
        else soft_centroid.tolist(),
        "soft_centroid_offset_thz_mm": None
        if soft_offset is None
        else soft_offset.tolist(),
        "soft_centroid_offset_norm_mm": soft_offset_norm,
        "probability_logit_gradient_per_mm": gradient.tolist(),
        "probability_gradient_norm_per_mm": gradient_norm,
        "probability_plane_r_squared": float(fit_r_squared),
        "gradient_reliable": gradient_reliable,
        "force_direction_thz_xy": None
        if force_unit is None
        else force_unit.tolist(),
        "direction_thz_xy": None
        if chosen_direction is None
        else chosen_direction.tolist(),
    }
    return payload
