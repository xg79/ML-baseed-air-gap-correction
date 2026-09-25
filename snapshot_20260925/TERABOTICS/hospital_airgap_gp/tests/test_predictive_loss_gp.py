import sys
import unittest
from pathlib import Path

import numpy as np


SCRIPTS = Path(__file__).resolve().parents[1] / "scripts"
if str(SCRIPTS) not in sys.path:
    sys.path.insert(0, str(SCRIPTS))

from train_predictive_loss_gp import (  # noqa: E402
    FeatureTrainingData,
    balanced_rmse,
    balanced_supervision_weights,
    calibrate_covariance_scale,
    conditional_posterior_normalized,
    distance_bins,
    route_distances,
)


class PredictiveLossGPTest(unittest.TestCase):
    def test_route_footprint_is_excluded_and_bins_are_balanced(self):
        route = np.asarray([[-1.0, 0.0], [1.0, 0.0]])
        query = np.asarray(
            [
                [-1.0, 0.0],
                [0.0, 0.0],
                [0.0, 2.0],
                [0.0, 3.0],
                [0.0, 5.0],
            ]
        )
        distances = route_distances(query, route)
        bins = distance_bins(distances, 1.5, (2.5, 4.0))
        self.assertEqual(bins[0], -1)
        self.assertEqual(bins[1], -1)
        self.assertEqual(tuple(bins[2:]), (0, 1, 2))

        valid = np.ones((len(query), 2), dtype=bool)
        weights = balanced_supervision_weights(valid, bins)
        np.testing.assert_allclose(np.sum(weights, axis=0), [0.5, 0.5])
        for scan_index in range(2):
            for bin_index in range(3):
                self.assertAlmostEqual(
                    float(np.sum(weights[bins == bin_index, scan_index])), 1.0 / 6.0
                )
        self.assertEqual(float(np.sum(weights[bins < 0])), 0.0)

    def test_smooth_kernel_predicts_smooth_off_route_field_better_than_short_kernel(self):
        axis = np.linspace(-1.0, 1.0, 13)
        xx, yy = np.meshgrid(axis, axis)
        query = np.column_stack([xx.ravel(), yy.ravel()])
        route_mask = (
            np.isclose(np.abs(query[:, 0]), 1.0)
            | np.isclose(np.abs(query[:, 1]), 1.0)
            | (np.isclose(query[:, 1], 0.0) & (query[:, 0] >= 0.0))
        )
        route = query[route_mask]
        target = (
            0.7 * np.cos(1.1 * query[:, 0])
            + 0.4 * np.sin(1.3 * query[:, 1])
            + 0.2 * query[:, 0] * query[:, 1]
        )
        route_target = (
            0.7 * np.cos(1.1 * route[:, 0])
            + 0.4 * np.sin(1.3 * route[:, 1])
            + 0.2 * route[:, 0] * route[:, 1]
        )[:, None]
        target = target[:, None]
        weights = np.zeros_like(target)
        weights[~route_mask] = 1.0 / np.sum(~route_mask)

        smooth, _, _ = conditional_posterior_normalized(
            route, query, route_target, 0.45, 0.45, 1.0, 0.03
        )
        short, _, _ = conditional_posterior_normalized(
            route, query, route_target, 0.025, 0.025, 1.0, 0.03
        )
        self.assertLess(
            balanced_rmse(smooth, target, weights),
            balanced_rmse(short, target, weights),
        )

    def test_covariance_scale_calibration_returns_consistent_signal_noise_ratio(self):
        route = np.asarray([[-1.0, 0.0], [0.0, 0.0], [1.0, 0.0]])
        query = np.asarray([[-1.0, 0.0], [-0.5, 0.0], [0.5, 0.0], [1.0, 0.0]])
        route_targets = np.asarray([[-1.0], [0.0], [1.0]])
        full_targets = query[:, :1]
        weights = np.full((len(query), 1), 1.0 / len(query))
        data = FeatureTrainingData(
            feature="amplitude_error_log",
            route_normalized=route,
            query_normalized=query,
            route_targets=route_targets,
            full_targets=full_targets,
            full_values=full_targets,
            full_prior=np.zeros_like(full_targets),
            valid_masks=np.ones_like(full_targets, dtype=bool),
            supervision_weights=weights,
            distance_to_route_mm=np.ones(len(query)),
            distance_bin=np.zeros(len(query), dtype=np.int8),
            target_std=1.0,
        )
        ratio = 0.08
        signal, noise, nll = calibrate_covariance_scale(data, 0.4, 0.4, ratio)
        self.assertGreater(signal, 0.0)
        self.assertAlmostEqual(noise / signal, ratio)
        self.assertTrue(np.isfinite(nll))


if __name__ == "__main__":
    unittest.main()
