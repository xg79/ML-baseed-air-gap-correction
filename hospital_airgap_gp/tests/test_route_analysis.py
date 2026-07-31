import sys
import unittest
from pathlib import Path

import numpy as np


SCRIPTS = Path(__file__).resolve().parents[1] / "scripts"
if str(SCRIPTS) not in sys.path:
    sys.path.insert(0, str(SCRIPTS))

from analyze_route_tradeoff import pareto_frontier, summarize_rows  # noqa: E402
from analyze_spatial_correlation import correlation_from_stats  # noqa: E402


class RouteAnalysisTest(unittest.TestCase):
    def test_operational_accuracy_keeps_action_and_no_action_separate(self):
        rows = [
            {
                "scan_id": "a",
                "patient_id": "p1",
                "reference_direction": "left",
                "predicted_direction": "left",
                "actual_distance_mm": "50",
                "distance_fraction_of_zigzag_12": "0.2",
            },
            {
                "scan_id": "b",
                "patient_id": "p2",
                "reference_direction": "right",
                "predicted_direction": "good_contact",
                "actual_distance_mm": "50",
                "distance_fraction_of_zigzag_12": "0.2",
            },
            {
                "scan_id": "c",
                "patient_id": "p3",
                "reference_direction": "good_contact",
                "predicted_direction": "left",
                "actual_distance_mm": "50",
                "distance_fraction_of_zigzag_12": "0.2",
            },
            {
                "scan_id": "d",
                "patient_id": "p4",
                "reference_direction": "unclear_center",
                "predicted_direction": "unclear_center",
                "actual_distance_mm": "50",
                "distance_fraction_of_zigzag_12": "0.2",
            },
        ]
        result = summarize_rows(
            rows, "actual_distance_mm", "predicted_direction"
        )
        self.assertEqual(result["exact_action_direction_rate"], 0.5)
        self.assertEqual(result["no_action_specificity"], 0.5)
        self.assertEqual(result["balanced_operational_accuracy"], 0.5)
        self.assertEqual(result["action_detection_sensitivity"], 0.5)

    def test_pareto_frontier_removes_slower_less_accurate_point(self):
        rows = [
            {
                "name": "fast",
                "n_scans": 10,
                "mean_distance_mm": 50.0,
                "balanced_operational_accuracy": 0.70,
            },
            {
                "name": "dominated",
                "n_scans": 10,
                "mean_distance_mm": 100.0,
                "balanced_operational_accuracy": 0.60,
            },
            {
                "name": "accurate",
                "n_scans": 10,
                "mean_distance_mm": 120.0,
                "balanced_operational_accuracy": 0.90,
            },
        ]
        names = {row["name"] for row in pareto_frontier(rows)}
        self.assertEqual(names, {"fast", "accurate"})

    def test_pair_statistics_return_perfect_positive_correlation(self):
        x = np.asarray([-1.0, 0.0, 1.0])
        stats = np.asarray(
            [
                len(x),
                np.sum(x),
                np.sum(x),
                np.sum(x * x),
                np.sum(x * x),
                np.sum(x * x),
                0.0,
            ]
        )
        correlation, difference = correlation_from_stats(stats)
        self.assertAlmostEqual(correlation, 1.0)
        self.assertEqual(difference, 0.0)


if __name__ == "__main__":
    unittest.main()
