import sys
import unittest
from pathlib import Path

import numpy as np


SCRIPTS = Path(__file__).resolve().parents[1] / "scripts"
if str(SCRIPTS) not in sys.path:
    sys.path.insert(0, str(SCRIPTS))

from evaluate_outer_in_gp_prediction import (  # noqa: E402
    evenly_spaced_indices,
    fit_one_gp,
)


class OuterInGPPredictionTest(unittest.TestCase):
    def test_evenly_spaced_indices_preserves_full_input_or_subsamples(self):
        indices = np.asarray([2, 4, 8, 16, 32])
        np.testing.assert_array_equal(evenly_spaced_indices(indices, None), indices)
        np.testing.assert_array_equal(
            evenly_spaced_indices(indices, 3), np.asarray([2, 8, 32])
        )

    def test_hidden_severity_values_cannot_change_gp_prediction(self):
        axis = np.linspace(-1.0, 1.0, 7)
        xx, yy = np.meshgrid(axis, axis)
        coords = np.column_stack([xx.ravel(), yy.ravel()])
        severity = 1.0 + 0.3 * np.sin(xx.ravel()) + 0.2 * np.cos(yy.ravel())
        boundary = (
            np.isclose(np.abs(coords[:, 0]), 1.0)
            | np.isclose(np.abs(coords[:, 1]), 1.0)
        )
        train_indices = np.flatnonzero(boundary)

        corrupted_hidden = severity.copy()
        corrupted_hidden[~boundary] = 1_000.0
        original_fit = fit_one_gp(
            coords, severity, train_indices, optimize=False, maxiter=5
        )
        corrupted_fit = fit_one_gp(
            coords, corrupted_hidden, train_indices, optimize=False, maxiter=5
        )

        np.testing.assert_allclose(original_fit.mean, corrupted_fit.mean)
        np.testing.assert_allclose(original_fit.std, corrupted_fit.std)
        self.assertEqual(original_fit.mean.shape, severity.shape)
        self.assertTrue(np.all(np.isfinite(original_fit.mean)))
        self.assertTrue(np.all(original_fit.std > 0.0))


if __name__ == "__main__":
    unittest.main()
