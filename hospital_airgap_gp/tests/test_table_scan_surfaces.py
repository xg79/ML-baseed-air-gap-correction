import sys
import unittest
from pathlib import Path

import numpy as np


SCRIPTS = Path(__file__).resolve().parents[1] / "scripts"
if str(SCRIPTS) not in sys.path:
    sys.path.insert(0, str(SCRIPTS))

from plot_table_scan_surfaces import (  # noqa: E402
    derive_evidence_maps,
    intended_bounds,
    interpolate_feature_surfaces,
    regular_grid,
)


class TableScanSurfaceTest(unittest.TestCase):
    def test_linear_feature_surface_reconstructs_linear_fields(self):
        coords = np.asarray(
            [[-1.0, -1.0], [1.0, -1.0], [-1.0, 1.0], [1.0, 1.0]]
        )
        values = np.column_stack(
            [coords[:, 0] + 2.0 * coords[:, 1], -coords[:, 0] + coords[:, 1]]
        )
        _, _, xx, yy, query = regular_grid((-1.0, 1.0, -1.0, 1.0), 7)
        surfaces, valid, method = interpolate_feature_surfaces(
            coords, values, query, xx.shape
        )

        np.testing.assert_allclose(surfaces[0], xx + 2.0 * yy, atol=1e-12)
        np.testing.assert_allclose(surfaces[1], -xx + yy, atol=1e-12)
        self.assertTrue(np.all(valid))
        self.assertEqual(method, "linear_with_nearest_boundary_fill")

    def test_original_rule_is_applied_after_amplitude_phase_interpolation(self):
        amplitude_log = np.asarray([[-1.6, -1.4], [-1.4, -1.4]])
        phase_log = np.asarray([[-1.4, -1.4], [-1.6, -1.4]])
        amplitude, phase, severity, air = derive_evidence_maps(
            amplitude_log, phase_log, -1.5
        )

        np.testing.assert_allclose(amplitude, -amplitude_log)
        np.testing.assert_allclose(phase, -phase_log)
        np.testing.assert_allclose(severity, np.maximum(-amplitude_log, -phase_log))
        np.testing.assert_array_equal(
            air, np.asarray([[True, False], [True, False]])
        )
        np.testing.assert_array_equal(air, severity >= 1.5)

    def test_requested_path_defines_complete_plane_bounds(self):
        measured = np.asarray([[-0.8, -0.7], [0.9, 0.8]])
        requested = np.asarray([[-1.0, -2.0], [3.0, 4.0]])
        self.assertEqual(
            intended_bounds(measured, requested), (-1.0, 3.0, -2.0, 4.0)
        )


if __name__ == "__main__":
    unittest.main()
