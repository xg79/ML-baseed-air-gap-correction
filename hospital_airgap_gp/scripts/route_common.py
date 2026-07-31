import math
from dataclasses import dataclass

import numpy as np
from scipy.interpolate import LinearNDInterpolator, NearestNDInterpolator
from scipy.spatial import cKDTree

from gp_common import (
    describe_predicted_field,
    describe_reference_field,
    descriptor_comparison,
    direction_from_descriptor,
    fit_gp_predict,
    interpolate_baselines,
    regression_metrics,
    weighted_centroid,
)


ACTION_DIRECTIONS = {"left", "right", "top", "bottom", "global"}
NO_ACTION_DIRECTIONS = {"good_contact", "unclear_center"}


@dataclass
class Route:
    name: str
    points: np.ndarray
    cumulative_distance: np.ndarray
    vertices: np.ndarray
    nominal_pitch_mm: float
    design: str

    @property
    def length_mm(self):
        return float(self.cumulative_distance[-1])


def sample_polyline(vertices, spacing_mm):
    vertices = np.asarray(vertices, dtype=np.float64)
    points = [vertices[0]]
    for start, end in zip(vertices[:-1], vertices[1:]):
        length = float(np.linalg.norm(end - start))
        if length < 1e-12:
            continue
        count = max(1, int(math.ceil(length / spacing_mm)))
        for fraction in np.linspace(0.0, 1.0, count + 1)[1:]:
            points.append(start + fraction * (end - start))
    points = np.asarray(points, dtype=np.float64)
    cumulative = np.concatenate(
        [
            [0.0],
            np.cumsum(np.linalg.norm(np.diff(points, axis=0), axis=1)),
        ]
    )
    return points, cumulative


def zigzag_vertices(bounds, passes):
    xmin, xmax, ymin, ymax = bounds
    line_positions = np.linspace(ymax, ymin, int(passes))
    vertices = []
    for index, y_value in enumerate(line_positions):
        if index % 2 == 0:
            endpoints = [(xmin, y_value), (xmax, y_value)]
        else:
            endpoints = [(xmax, y_value), (xmin, y_value)]
        if not vertices:
            vertices.append(endpoints[0])
        elif vertices[-1] != endpoints[0]:
            vertices.append(endpoints[0])
        vertices.append(endpoints[1])
    return np.asarray(vertices, dtype=np.float64)


def rectangular_spiral_vertices(bounds, pitch_mm):
    left, right, bottom, top = [float(value) for value in bounds]
    original_center = np.asarray(
        [(left + right) / 2.0, (bottom + top) / 2.0]
    )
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

    if np.linalg.norm(np.asarray(vertices[-1]) - original_center) > tolerance:
        vertices.append(tuple(original_center))
    return np.asarray(vertices, dtype=np.float64)


def perimeter_then_zigzag_vertices(bounds, maximum_pitch_mm):
    left, right, bottom, top = [float(value) for value in bounds]
    height = top - bottom
    interval_count = max(2, int(math.ceil(height / maximum_pitch_mm)))
    line_positions = np.linspace(top, bottom, interval_count + 1)[1:-1]
    vertices = [
        (left, top),
        (right, top),
        (right, bottom),
        (left, bottom),
        (left, top),
    ]
    for index, y_value in enumerate(line_positions):
        if index % 2 == 0:
            start = (left, float(y_value))
            end = (right, float(y_value))
        else:
            start = (right, float(y_value))
            end = (left, float(y_value))
        if vertices[-1] != start:
            vertices.append(start)
        vertices.append(end)
    actual_pitch = height / interval_count
    return np.asarray(vertices, dtype=np.float64), float(actual_pitch)


def build_routes(coords, route_config, spot_size_mm):
    coords = np.asarray(coords, dtype=np.float64)
    minimum = np.min(coords, axis=0)
    maximum = np.max(coords, axis=0)
    xmin, ymin = minimum
    xmax, ymax = maximum
    bounds = (xmin, xmax, ymin, ymax)
    height = float(ymax - ymin)
    spacing = float(route_config["path_sample_spacing_mm"])
    full_passes = int(route_config["full_coverage_zigzag_passes"])
    aggressive_passes = int(route_config["aggressive_zigzag_passes"])
    overlap_pitch = height / max(full_passes - 1, 1)
    hybrid_vertices, hybrid_pitch = perimeter_then_zigzag_vertices(
        bounds,
        float(
            route_config.get(
                "hybrid_interior_max_pitch_mm", spot_size_mm
            )
        ),
    )

    specifications = [
        (
            "zigzag_12",
            zigzag_vertices(bounds, full_passes),
            overlap_pitch,
            "continuous_boustrophedon_full_coverage_baseline",
        ),
        (
            "zigzag_8",
            zigzag_vertices(bounds, aggressive_passes),
            height / max(aggressive_passes - 1, 1),
            "continuous_boustrophedon_aggressive_spot_spacing",
        ),
        (
            "spiral_overlap",
            rectangular_spiral_vertices(bounds, overlap_pitch),
            overlap_pitch,
            "continuous_outer_to_inner_same_overlap_as_zigzag_12",
        ),
        (
            "spiral_3mm",
            rectangular_spiral_vertices(bounds, float(spot_size_mm)),
            float(spot_size_mm),
            "continuous_outer_to_inner_aggressive_nominal_spot_pitch",
        ),
        (
            "hybrid_perimeter_zigzag",
            hybrid_vertices,
            hybrid_pitch,
            "continuous_outer_perimeter_then_interior_zigzag",
        ),
    ]
    routes = {}
    for name, vertices, pitch, design in specifications:
        points, cumulative = sample_polyline(vertices, spacing)
        routes[name] = Route(
            name=name,
            points=points,
            cumulative_distance=cumulative,
            vertices=vertices,
            nominal_pitch_mm=float(pitch),
            design=design,
        )
    return routes


def build_replay_surface(coords, severity):
    coords = np.asarray(coords, dtype=np.float64)
    severity = np.asarray(severity, dtype=np.float64)
    nearest = NearestNDInterpolator(coords, severity)
    try:
        linear = LinearNDInterpolator(coords, severity, fill_value=np.nan)
    except Exception:
        linear = None

    def replay(query_coords):
        query_coords = np.asarray(query_coords, dtype=np.float64)
        if linear is None:
            return np.asarray(nearest(query_coords), dtype=np.float64)
        values = np.asarray(linear(query_coords), dtype=np.float64)
        missing = ~np.isfinite(values)
        if np.any(missing):
            values[missing] = np.asarray(
                nearest(query_coords[missing]), dtype=np.float64
            )
        return values

    return replay


def prefix_indices(route, distance_mm):
    if distance_mm >= route.length_mm - 1e-9:
        return np.arange(len(route.points), dtype=np.int64)
    indices = np.flatnonzero(route.cumulative_distance <= distance_mm)
    if len(indices) < 2:
        return np.arange(min(2, len(route.points)), dtype=np.int64)
    return indices


def evenly_subsample(indices, max_count):
    indices = np.asarray(indices, dtype=np.int64)
    if len(indices) <= max_count:
        return indices
    positions = np.rint(
        np.linspace(0, len(indices) - 1, int(max_count))
    ).astype(np.int64)
    return indices[positions]


def route_distance_budgets(route, step_mm):
    budgets = list(np.arange(step_mm, route.length_mm, step_mm))
    if not budgets or route.length_mm - budgets[-1] > 1e-6:
        budgets.append(route.length_mm)
    return [float(value) for value in budgets]


def route_coverage(query_coords, traversed_points, spot_size_mm):
    distances = cKDTree(traversed_points).query(query_coords)[0]
    radius = float(spot_size_mm) / 2.0
    return {
        "coverage_fraction": float(np.mean(distances <= radius)),
        "maximum_uncovered_distance_mm": float(np.max(distances)),
        "distance_to_path": distances,
    }


def reconstruct_route_prefix(
    query_coords,
    route_points,
    route_values,
    model_config,
):
    gp_fit = fit_gp_predict(
        route_points,
        route_values,
        query_coords,
        model_config["gp"],
    )
    reconstructions = {
        "gp": {
            "mean": gp_fit.mean,
            "std": gp_fit.std,
            "parameters": gp_fit.parameters,
        }
    }
    baseline_values = interpolate_baselines(
        route_points,
        route_values,
        query_coords,
        model_config["baselines"],
    )
    for method, values in baseline_values.items():
        reconstructions[method] = {
            "mean": values,
            "std": None,
            "parameters": {},
        }
    return reconstructions


def top_mean(values, count=5):
    values = np.asarray(values, dtype=np.float64)
    count = min(max(1, int(count)), len(values))
    return float(np.mean(np.partition(values, -count)[-count:]))


def direct_observation_descriptor(
    query_coords,
    observed_points,
    observed_values,
    evaluation_config,
):
    observed_values = np.asarray(observed_values, dtype=np.float64)
    threshold = float(evaluation_config["severity_threshold"])
    gap_mask = observed_values > threshold
    excess = np.maximum(observed_values - threshold, 0.0)
    centroid = weighted_centroid(observed_points, excess)
    gap_fraction = float(np.mean(gap_mask))
    direction = direction_from_descriptor(
        query_coords,
        centroid,
        gap_fraction,
        float(evaluation_config["min_gap_area_fraction"]),
        float(evaluation_config["global_gap_area_fraction"]),
        float(evaluation_config["center_tolerance"]),
    )
    return {
        "centroid": centroid,
        "direction": direction,
        "gap_fraction": gap_fraction,
        "gap_point_count": int(np.sum(gap_mask)),
        "top5_mean_severity": top_mean(observed_values, 5),
    }


def evaluate_route_reconstruction(
    dataset,
    route,
    distance_budget_mm,
    checkpoint_label,
    traversed_points,
    traversed_values,
    observed_points,
    observed_values,
    coverage,
    method,
    reconstruction,
    evaluation_config,
    zigzag_12_length_mm,
):
    severity = dataset["severity"]
    mean = reconstruction["mean"]
    std = reconstruction["std"]
    full_metrics = regression_metrics(severity, mean, std)
    uncovered = coverage["distance_to_path"] > (
        float(evaluation_config.get("spot_size_mm", 3.0)) / 2.0
    )
    if np.any(uncovered):
        uncovered_metrics = regression_metrics(
            severity[uncovered],
            mean[uncovered],
            std[uncovered] if std is not None else None,
        )
    else:
        uncovered_metrics = {
            "mae": "",
            "rmse": "",
            "r2": "",
            "nlpd": "",
            "coverage_68": "",
            "coverage_95": "",
            "mean_posterior_std": "",
        }

    reference = describe_reference_field(
        dataset["coords"], severity, evaluation_config
    )
    predicted = describe_predicted_field(
        dataset["coords"], mean, std, evaluation_config
    )
    comparison = descriptor_comparison(reference, predicted)
    metadata = dataset.get("metadata", {})
    actual_distance = float(
        min(distance_budget_mm, route.length_mm)
    )
    return {
        "scan_id": dataset["scan_id"],
        "patient_id": metadata.get("patient_id", ""),
        "region_type": metadata.get("region_type", ""),
        "route": route.name,
        "route_design": route.design,
        "checkpoint": checkpoint_label,
        "method": method,
        "actual_distance_mm": actual_distance,
        "route_full_length_mm": route.length_mm,
        "distance_fraction_of_route": actual_distance / route.length_mm,
        "distance_fraction_of_zigzag_12": (
            actual_distance / zigzag_12_length_mm
        ),
        "nominal_pitch_mm": route.nominal_pitch_mm,
        "spot_coverage_fraction": coverage["coverage_fraction"],
        "maximum_distance_to_path_mm": coverage[
            "maximum_uncovered_distance_mm"
        ],
        "route_sample_count": len(traversed_points),
        "model_observation_count": len(observed_points),
        "observed_max_severity": float(np.max(traversed_values)),
        "observed_gap_point_count": int(
            np.sum(
                np.asarray(traversed_values)
                > float(evaluation_config["severity_threshold"])
            )
        ),
        "observed_gap_fraction": float(
            np.mean(
                np.asarray(traversed_values)
                > float(evaluation_config["severity_threshold"])
            )
        ),
        "direct_top5_mean_severity": top_mean(traversed_values, 5),
        "severity_threshold": float(
            evaluation_config["severity_threshold"]
        ),
        "full_field_mae": full_metrics["mae"],
        "full_field_rmse": full_metrics["rmse"],
        "full_field_r2": full_metrics["r2"],
        "full_field_nlpd": full_metrics["nlpd"],
        "full_field_coverage_95": full_metrics["coverage_95"],
        "uncovered_point_count": int(np.sum(uncovered)),
        "uncovered_mae": uncovered_metrics["mae"],
        "uncovered_rmse": uncovered_metrics["rmse"],
        "uncovered_r2": uncovered_metrics["r2"],
        "uncovered_coverage_95": uncovered_metrics["coverage_95"],
        "reference_gap_area_fraction": reference["gap_area_fraction"],
        "predicted_gap_area_fraction": predicted["gap_area_fraction"],
        "reference_direction": reference["direction"],
        "predicted_direction": predicted["direction"],
        "reference_centroid_x": ""
        if reference["centroid"] is None
        else float(reference["centroid"][0]),
        "reference_centroid_y": ""
        if reference["centroid"] is None
        else float(reference["centroid"][1]),
        "predicted_centroid_x": ""
        if predicted["centroid"] is None
        else float(predicted["centroid"][0]),
        "predicted_centroid_y": ""
        if predicted["centroid"] is None
        else float(predicted["centroid"][1]),
        **comparison,
        "maximum_gap_probability": float(
            np.max(predicted["probability"])
        ),
        "mean_gap_probability": float(
            np.mean(predicted["probability"])
        ),
        "simulated_from_full_raster": 1,
    }


def evaluate_direct_observations(
    dataset,
    route,
    distance_budget_mm,
    checkpoint_label,
    traversed_points,
    traversed_values,
    coverage,
    evaluation_config,
    zigzag_12_length_mm,
):
    reference = describe_reference_field(
        dataset["coords"], dataset["severity"], evaluation_config
    )
    direct = direct_observation_descriptor(
        dataset["coords"],
        traversed_points,
        traversed_values,
        evaluation_config,
    )
    predicted = {
        "centroid": direct["centroid"],
        "direction": direct["direction"],
    }
    comparison = descriptor_comparison(reference, predicted)
    metadata = dataset.get("metadata", {})
    actual_distance = float(min(distance_budget_mm, route.length_mm))
    return {
        "scan_id": dataset["scan_id"],
        "patient_id": metadata.get("patient_id", ""),
        "region_type": metadata.get("region_type", ""),
        "route": route.name,
        "route_design": route.design,
        "checkpoint": checkpoint_label,
        "method": "direct",
        "actual_distance_mm": actual_distance,
        "route_full_length_mm": route.length_mm,
        "distance_fraction_of_route": actual_distance / route.length_mm,
        "distance_fraction_of_zigzag_12": (
            actual_distance / zigzag_12_length_mm
        ),
        "nominal_pitch_mm": route.nominal_pitch_mm,
        "spot_coverage_fraction": coverage["coverage_fraction"],
        "maximum_distance_to_path_mm": coverage[
            "maximum_uncovered_distance_mm"
        ],
        "route_sample_count": len(traversed_points),
        "model_observation_count": len(traversed_points),
        "observed_max_severity": float(np.max(traversed_values)),
        "observed_gap_point_count": direct["gap_point_count"],
        "observed_gap_fraction": direct["gap_fraction"],
        "direct_top5_mean_severity": direct["top5_mean_severity"],
        "severity_threshold": float(
            evaluation_config["severity_threshold"]
        ),
        "full_field_mae": "",
        "full_field_rmse": "",
        "full_field_r2": "",
        "full_field_nlpd": "",
        "full_field_coverage_95": "",
        "uncovered_point_count": int(
            np.sum(
                coverage["distance_to_path"]
                > float(evaluation_config.get("spot_size_mm", 3.0)) / 2.0
            )
        ),
        "uncovered_mae": "",
        "uncovered_rmse": "",
        "uncovered_r2": "",
        "uncovered_coverage_95": "",
        "reference_gap_area_fraction": reference["gap_area_fraction"],
        "predicted_gap_area_fraction": direct["gap_fraction"],
        "reference_direction": reference["direction"],
        "predicted_direction": direct["direction"],
        "reference_centroid_x": ""
        if reference["centroid"] is None
        else float(reference["centroid"][0]),
        "reference_centroid_y": ""
        if reference["centroid"] is None
        else float(reference["centroid"][1]),
        "predicted_centroid_x": ""
        if direct["centroid"] is None
        else float(direct["centroid"][0]),
        "predicted_centroid_y": ""
        if direct["centroid"] is None
        else float(direct["centroid"][1]),
        **comparison,
        "maximum_gap_probability": "",
        "mean_gap_probability": "",
        "simulated_from_full_raster": 1,
    }


def summarize_route_rows(rows):
    groups = {}
    for row in rows:
        key = (row["route"], row["checkpoint"], row["method"])
        groups.setdefault(key, []).append(row)
    summary = []
    for (route, checkpoint, method), group in sorted(groups.items()):
        def values(name, subset=None):
            source = group if subset is None else subset
            return np.asarray(
                [
                    float(row[name])
                    for row in source
                    if row.get(name, "") not in {"", None}
                    and np.isfinite(float(row[name]))
                ],
                dtype=np.float64,
            )

        action_rows = [
            row
            for row in group
            if row["reference_direction"] in ACTION_DIRECTIONS
        ]
        no_action_rows = [
            row
            for row in group
            if row["reference_direction"] in NO_ACTION_DIRECTIONS
        ]
        directional_rows = [
            row
            for row in group
            if row["reference_direction"] in {"left", "right", "top", "bottom"}
        ]
        centroid = values("centroid_error_mm")
        false_action = np.asarray(
            [
                float(row["predicted_direction"] in ACTION_DIRECTIONS)
                for row in no_action_rows
            ]
        )
        missed_action = np.asarray(
            [
                float(row["predicted_direction"] not in ACTION_DIRECTIONS)
                for row in action_rows
            ]
        )
        wrong_direction = np.asarray(
            [
                float(row["predicted_direction"] != row["reference_direction"])
                for row in directional_rows
            ]
        )
        summary.append(
            {
                "route": route,
                "checkpoint": checkpoint,
                "method": method,
                "n_scans": len(group),
                "mean_actual_distance_mm": float(
                    np.mean(values("actual_distance_mm"))
                ),
                "mean_distance_fraction_of_zigzag_12": float(
                    np.mean(values("distance_fraction_of_zigzag_12"))
                ),
                "mean_spot_coverage_fraction": float(
                    np.mean(values("spot_coverage_fraction"))
                ),
                "mean_full_field_rmse": float(
                    np.mean(values("full_field_rmse"))
                )
                if len(values("full_field_rmse"))
                else "",
                "mean_uncovered_rmse": float(
                    np.mean(values("uncovered_rmse"))
                )
                if len(values("uncovered_rmse"))
                else "",
                "mean_centroid_error_mm": float(np.mean(centroid))
                if len(centroid)
                else "",
                "direction_agreement": float(
                    np.mean(values("same_direction"))
                ),
                "n_reference_action": len(action_rows),
                "missed_action_rate": float(np.mean(missed_action))
                if len(missed_action)
                else "",
                "n_reference_no_action": len(no_action_rows),
                "false_action_rate": float(np.mean(false_action))
                if len(false_action)
                else "",
                "wrong_direction_rate": float(np.mean(wrong_direction))
                if len(wrong_direction)
                else "",
                "mean_gp_coverage_95": float(
                    np.mean(values("full_field_coverage_95"))
                )
                if len(values("full_field_coverage_95"))
                else "",
            }
        )
    return summary


def derive_positive_stop_rows(rows, policy_config, method="gp"):
    groups = {}
    for row in rows:
        if row["method"] != method:
            continue
        groups.setdefault((row["scan_id"], row["route"]), []).append(row)

    policy_rows = []
    required_stability = int(policy_config["stable_checkpoints"])
    minimum_distance = float(policy_config["minimum_distance_mm"])
    probability_threshold = float(
        policy_config.get("minimum_peak_gap_probability", 0.95)
    )
    direct_threshold = float(
        policy_config.get("minimum_direct_top5_severity", 2.0)
    )
    direct_gap_points = int(
        policy_config.get("minimum_direct_gap_points", 5)
    )
    for (scan_id, route_name), group in sorted(groups.items()):
        ordered = sorted(
            group, key=lambda row: float(row["actual_distance_mm"])
        )
        stable_count = 0
        previous_direction = None
        selected = None
        for row in ordered:
            direction = row["predicted_direction"]
            candidate = (
                float(row["actual_distance_mm"]) >= minimum_distance
                and direction in ACTION_DIRECTIONS
                and float(row["observed_max_severity"])
                > float(row.get("severity_threshold", 2.0))
            )
            if method == "gp":
                candidate = candidate and (
                    float(row["maximum_gap_probability"])
                    >= probability_threshold
                )
            elif method == "direct":
                candidate = candidate and (
                    float(row["direct_top5_mean_severity"])
                    >= direct_threshold
                    and int(row["observed_gap_point_count"])
                    >= direct_gap_points
                )
            if candidate and direction == previous_direction:
                stable_count += 1
            elif candidate:
                stable_count = 1
            else:
                stable_count = 0
            previous_direction = direction if candidate else None
            if stable_count >= required_stability:
                selected = row
                break
        if selected is None:
            selected = ordered[-1]
            triggered = False
        else:
            triggered = (
                selected["checkpoint"] != "full"
                and float(selected["actual_distance_mm"])
                < float(selected["route_full_length_mm"]) - 1e-6
            )

        reference = selected["reference_direction"]
        predicted = selected["predicted_direction"]
        reference_action = reference in ACTION_DIRECTIONS
        reference_no_action = reference in NO_ACTION_DIRECTIONS
        exact = int(reference == predicted)
        policy_rows.append(
            {
                "scan_id": scan_id,
                "patient_id": selected["patient_id"],
                "region_type": selected["region_type"],
                "route": route_name,
                "method": method,
                "reference_direction": reference,
                "selected_direction": predicted,
                "early_positive_stop": int(triggered),
                "selected_distance_mm": float(
                    selected["actual_distance_mm"]
                ),
                "route_full_length_mm": float(
                    selected["route_full_length_mm"]
                ),
                "distance_fraction_of_route": float(
                    selected["actual_distance_mm"]
                )
                / float(selected["route_full_length_mm"]),
                "distance_fraction_of_zigzag_12": float(
                    selected["distance_fraction_of_zigzag_12"]
                ),
                "saved_route_distance_mm": float(
                    selected["route_full_length_mm"]
                )
                - float(selected["actual_distance_mm"]),
                "exact_direction": exact,
                "correct_early_action": int(
                    triggered and reference_action and exact
                ),
                "wrong_early_action": int(
                    triggered and reference_action and not exact
                ),
                "false_early_action": int(
                    triggered and reference_no_action
                ),
                "no_early_safe_decision": 1,
                "simulated_from_full_raster": 1,
            }
        )
    return policy_rows


def summarize_positive_stop_rows(rows):
    groups = {}
    for row in rows:
        groups.setdefault((row["route"], row["method"]), []).append(row)
    summary = []
    for (route, method), group in sorted(groups.items()):
        action = [
            row
            for row in group
            if row["reference_direction"] in ACTION_DIRECTIONS
        ]
        no_action = [
            row
            for row in group
            if row["reference_direction"] in NO_ACTION_DIRECTIONS
        ]

        def mean(name, source=group):
            return float(
                np.mean([float(row[name]) for row in source])
            )

        summary.append(
            {
                "route": route,
                "method": method,
                "n_scans": len(group),
                "mean_selected_distance_mm": mean("selected_distance_mm"),
                "mean_distance_fraction_of_route": mean(
                    "distance_fraction_of_route"
                ),
                "mean_distance_fraction_of_zigzag_12": mean(
                    "distance_fraction_of_zigzag_12"
                ),
                "mean_saved_route_distance_mm": mean(
                    "saved_route_distance_mm"
                ),
                "early_positive_stop_rate": mean("early_positive_stop"),
                "final_exact_direction_rate": mean("exact_direction"),
                "n_reference_action": len(action),
                "correct_early_action_rate_among_actions": mean(
                    "correct_early_action", action
                )
                if action
                else "",
                "wrong_early_action_rate_among_actions": mean(
                    "wrong_early_action", action
                )
                if action
                else "",
                "n_reference_no_action": len(no_action),
                "false_early_action_rate_among_no_action": mean(
                    "false_early_action", no_action
                )
                if no_action
                else "",
            }
        )
    return summary
