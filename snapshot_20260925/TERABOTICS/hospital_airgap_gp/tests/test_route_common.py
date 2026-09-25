import sys
import unittest
from pathlib import Path

import numpy as np


SCRIPTS = Path(__file__).resolve().parents[1] / "scripts"
if str(SCRIPTS) not in sys.path:
    sys.path.insert(0, str(SCRIPTS))

from route_common import (  # noqa: E402
    build_routes,
    derive_positive_stop_rows,
    direct_observation_descriptor,
    route_coverage,
)


EVALUATION = {
    "severity_threshold": 2.0,
    "min_gap_area_fraction": 0.01,
    "global_gap_area_fraction": 0.35,
    "center_tolerance": 0.15,
}


class RouteCommonTest(unittest.TestCase):
    def test_hybrid_route_is_continuous_and_covers_three_mm_spot_grid(self):
        x, y = np.meshgrid(np.arange(23.0), np.arange(22.0))
        coords = np.column_stack([x.ravel(), y.ravel()])
        routes = build_routes(
            coords,
            {
                "path_sample_spacing_mm": 0.5,
                "full_coverage_zigzag_passes": 12,
                "aggressive_zigzag_passes": 8,
                "hybrid_interior_max_pitch_mm": 3.0,
            },
            3.0,
        )
        hybrid = routes["hybrid_perimeter_zigzag"]
        expected_perimeter = np.asarray(
            [[0.0, 21.0], [22.0, 21.0], [22.0, 0.0], [0.0, 0.0], [0.0, 21.0]]
        )
        np.testing.assert_allclose(hybrid.vertices[:5], expected_perimeter)
        self.assertLessEqual(np.max(np.linalg.norm(np.diff(hybrid.points, axis=0), axis=1)), 0.5 + 1e-12)
        self.assertLessEqual(hybrid.nominal_pitch_mm, 3.0)
        coverage = route_coverage(coords, hybrid.points, 3.0)
        self.assertEqual(coverage["coverage_fraction"], 1.0)

    def test_direct_descriptor_uses_only_observed_points_for_left_direction(self):
        query_x, query_y = np.meshgrid(np.linspace(-10, 10, 11), np.linspace(-10, 10, 11))
        query = np.column_stack([query_x.ravel(), query_y.ravel()])
        observed = np.column_stack([np.linspace(-10, 10, 10), np.zeros(10)])
        values = np.zeros(10)
        values[:2] = [4.0, 3.0]
        result = direct_observation_descriptor(query, observed, values, EVALUATION)
        self.assertEqual(result["direction"], "left")
        self.assertEqual(result["gap_point_count"], 2)
        self.assertAlmostEqual(result["gap_fraction"], 0.2)

    def test_direct_positive_stop_requires_stable_direction(self):
        base = {
            "scan_id": "scan",
            "patient_id": "patient",
            "region_type": "ROI",
            "route": "route",
            "method": "direct",
            "route_full_length_mm": 200.0,
            "distance_fraction_of_zigzag_12": 0.0,
            "reference_direction": "left",
            "observed_max_severity": 4.0,
            "severity_threshold": 2.0,
            "direct_top5_mean_severity": 3.0,
            "observed_gap_point_count": 7,
        }
        rows = []
        for checkpoint, distance, direction in (
            ("50", 50.0, "left"),
            ("100", 100.0, "left"),
            ("full", 200.0, "left"),
        ):
            row = dict(base)
            row.update(
                {
                    "checkpoint": checkpoint,
                    "actual_distance_mm": distance,
                    "distance_fraction_of_route": distance / 200.0,
                    "distance_fraction_of_zigzag_12": distance / 200.0,
                    "predicted_direction": direction,
                }
            )
            rows.append(row)
        result = derive_positive_stop_rows(
            rows,
            {
                "minimum_distance_mm": 50.0,
                "stable_checkpoints": 2,
                "minimum_direct_top5_severity": 2.0,
                "minimum_direct_gap_points": 5,
            },
            method="direct",
        )[0]
        self.assertEqual(result["selected_distance_mm"], 100.0)
        self.assertEqual(result["early_positive_stop"], 1)
        self.assertEqual(result["correct_early_action"], 1)


if __name__ == "__main__":
    unittest.main()
