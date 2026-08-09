import sys
import unittest
from pathlib import Path

import numpy as np


SCRIPTS = Path(__file__).resolve().parents[1] / "scripts"
if str(SCRIPTS) not in sys.path:
    sys.path.insert(0, str(SCRIPTS))

from compare_original_client_outer_in import (  # noqa: E402
    centroid_to_grid_label,
    rectangular_spiral_vertices,
    sample_polyline,
    snap_route_to_measured_points,
    spot_coverage_fraction,
)


class OriginalClientOuterInTest(unittest.TestCase):
    def test_four_mm_spiral_is_outer_to_inner_and_ends_at_center(self):
        vertices = rectangular_spiral_vertices((-10.0, 10.0, -10.0, 10.0), 4.0)
        np.testing.assert_allclose(
            vertices[:5],
            [
                [-10.0, 10.0],
                [10.0, 10.0],
                [10.0, -10.0],
                [-10.0, -10.0],
                [-10.0, 6.0],
            ],
        )
        np.testing.assert_allclose(vertices[-1], [0.0, 0.0])
        points, cumulative = sample_polyline(vertices, spacing_mm=0.3)
        self.assertEqual(len(points), len(cumulative))
        self.assertTrue(np.all(np.diff(cumulative) > 0.0))

    def test_route_replay_uses_unique_nearby_measured_points(self):
        coords = np.asarray([[0.0, 0.0], [1.0, 0.0], [2.0, 0.0]])
        route = np.asarray([[0.1, 0.0], [0.2, 0.0], [1.1, 0.0], [5.0, 0.0]])
        indices, distances, unmatched, total = snap_route_to_measured_points(
            coords, route, maximum_distance_mm=0.5
        )
        np.testing.assert_array_equal(indices, [0, 1])
        np.testing.assert_allclose(distances, [0.1, 0.1])
        self.assertEqual(unmatched, 1)
        self.assertEqual(total, 4)

    def test_spot_coverage_and_grid_label(self):
        route = np.asarray([[0.0, 0.0], [2.0, 0.0]])
        query = np.asarray([[0.0, 0.0], [1.0, 1.0], [1.0, 2.0]])
        coverage, maximum = spot_coverage_fraction(query, route, 3.0)
        self.assertAlmostEqual(coverage, 2.0 / 3.0)
        self.assertAlmostEqual(maximum, np.sqrt(5.0))

        grid = np.asarray([[-10.0, -10.0], [10.0, 10.0]])
        self.assertEqual(centroid_to_grid_label(None, grid), "good_contact")
        self.assertEqual(
            centroid_to_grid_label(np.asarray([8.0, 8.0]), grid),
            "top_right_gap",
        )


if __name__ == "__main__":
    unittest.main()
