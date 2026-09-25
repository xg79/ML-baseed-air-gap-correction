import sys
import unittest
from pathlib import Path

import numpy as np


SCRIPTS = Path(__file__).resolve().parents[1] / "scripts"
if str(SCRIPTS) not in sys.path:
    sys.path.insert(0, str(SCRIPTS))

from run_directional_uncertainty_experiment import (  # noqa: E402
    attach_fold_target_scaling,
    calibrate_feature_betas,
    feature_confidence_maps,
    predict_prefix_gp,
    prepare_prefix_gp,
    recommend_threshold,
    rotate_surface_record,
    select_uncertainty_stop,
)
from run_table_scan_gp_experiment import SurfaceRecord  # noqa: E402
from gp_common import fit_gp_predict  # noqa: E402


def record_with_surface(surface):
    surface = np.asarray(surface, dtype=np.float64)
    axis = np.linspace(-1.0, 1.0, surface.shape[0])
    return SurfaceRecord(
        scan_id="test",
        source_group="test",
        source_path=Path("test.npz"),
        angle_deg=0.0,
        x_axis=axis,
        y_axis=axis.copy(),
        amplitude_error_log=surface,
        phase_error_log=surface + 1.0,
        severity=-surface,
        air_mask=surface < 0.0,
        linear_valid_mask=np.ones_like(surface, dtype=bool),
        surface_path=Path("test_surface.npz"),
    )


class DirectionalUncertaintyExperimentTest(unittest.TestCase):
    def test_fold_target_scaling_excludes_held_out_surface(self):
        first = record_with_surface(np.zeros((3, 3)))
        first.scan_id = "first"
        second = record_with_surface(np.full((3, 3), 2.0))
        second.scan_id = "second"
        held_out = record_with_surface(np.full((3, 3), 100.0))
        held_out.scan_id = "held"
        parameters = {
            ("test", "held"): {
                "amplitude_error_log": {},
                "phase_error_log": {},
            }
        }
        attach_fold_target_scaling(parameters, [first, second, held_out])
        amplitude = parameters[("test", "held")]["amplitude_error_log"]
        self.assertAlmostEqual(amplitude["target_mean"], 1.0)
        self.assertAlmostEqual(amplitude["target_std"], 1.0)

    def test_prefix_gp_matches_direct_fit_without_future_value_leakage(self):
        route = np.asarray(
            [[-1.0, -1.0], [-0.5, 0.5], [0.0, -0.25], [0.5, 0.75], [1.0, 1.0]]
        )
        query = np.asarray(
            [[-1.0, -1.0], [-0.25, 0.25], [0.5, -0.5], [1.0, 1.0]]
        )
        values = np.asarray([-1.0, -0.5, 0.3, 0.8, 1.2])
        parameters = {
            "lengthscale_x": 0.35,
            "lengthscale_y": 0.35,
            "signal_std": 1.1,
            "noise_std": 0.08,
            "target_mean": 0.1,
            "target_std": 0.9,
            "optimize_kernel": False,
        }
        prepared = prepare_prefix_gp(route, values, query, parameters)
        accelerated = predict_prefix_gp(prepared, 3)
        direct = fit_gp_predict(route[:3], values[:3], query, parameters)
        np.testing.assert_allclose(accelerated.mean, direct.mean, atol=1e-10)
        np.testing.assert_allclose(
            accelerated.latent_std, direct.latent_std, atol=1e-10
        )
        np.testing.assert_allclose(accelerated.std, direct.std, atol=1e-10)

        changed_future = values.copy()
        changed_future[3:] = [100.0, -100.0]
        changed = predict_prefix_gp(
            prepare_prefix_gp(route, changed_future, query, parameters), 3
        )
        np.testing.assert_allclose(accelerated.mean, changed.mean, atol=1e-10)
        np.testing.assert_allclose(
            accelerated.latent_std, changed.latent_std, atol=1e-10
        )

    def test_recommendation_enforces_p90_target_in_every_direction(self):
        rows = []
        for threshold, saved in ((0.5, 0.2), (0.6, 0.3)):
            rows.append(
                {
                    "uncertainty_stop_threshold": threshold,
                    "synthetic_direction": "all",
                    "binary_accuracy": 1.0,
                    "p90_centroid_offset_mm": 1.0,
                    "mean_saved_distance_fraction": saved,
                }
            )
            for direction in ("-Y", "-X", "+Y", "+X"):
                rows.append(
                    {
                        "uncertainty_stop_threshold": threshold,
                        "synthetic_direction": direction,
                        "binary_accuracy": 1.0,
                        "p90_centroid_offset_mm": (
                            2.0 if threshold == 0.6 and direction == "+Y" else 1.0
                        ),
                        "mean_saved_distance_fraction": saved,
                    }
                )
        recommended, target = recommend_threshold(rows, target_p90_mm=1.5)
        self.assertEqual(recommended["uncertainty_stop_threshold"], 0.5)
        self.assertEqual(target, 1.5)

    def test_beta_calibration_uses_only_physical_minus_y_cases(self):
        context = {
            "true_amplitude": np.asarray([0.0, 0.0]),
            "true_phase": np.asarray([0.0, 0.0]),
        }
        minus_y_payload = {
            "amplitude_mean": np.asarray([1.0, 2.0]),
            "amplitude_latent_std": np.ones(2),
            "phase_mean": np.asarray([2.0, 4.0]),
            "phase_latent_std": np.ones(2),
        }
        ignored_payload = {
            "amplitude_mean": np.asarray([100.0, 100.0]),
            "amplitude_latent_std": np.ones(2),
            "phase_mean": np.asarray([100.0, 100.0]),
            "phase_latent_std": np.ones(2),
        }
        calibrated = calibrate_feature_betas(
            [
                {
                    "direction": "-Y",
                    "context": context,
                    "payloads": [minus_y_payload],
                },
                {
                    "direction": "+X",
                    "context": context,
                    "payloads": [ignored_payload],
                },
            ],
            target_coverage=0.75,
        )
        self.assertAlmostEqual(calibrated["amplitude"], 1.75)
        self.assertAlmostEqual(calibrated["phase"], 3.5)

    def test_rot90_labels_match_physical_origin_lower_axes(self):
        surface = np.zeros((3, 3), dtype=np.float64)
        surface[0, 1] = 1.0  # Physical -Y side.
        record = record_with_surface(surface)

        minus_x = rotate_surface_record(record, 1).amplitude_error_log
        plus_y = rotate_surface_record(record, 2).amplitude_error_log
        plus_x = rotate_surface_record(record, 3).amplitude_error_log
        self.assertEqual(tuple(np.argwhere(minus_x == 1.0)[0]), (1, 0))
        self.assertEqual(tuple(np.argwhere(plus_y == 1.0)[0]), (2, 1))
        self.assertEqual(tuple(np.argwhere(plus_x == 1.0)[0]), (1, 2))

    def test_feature_bounds_follow_original_client_or_rule(self):
        payload = {
            "amplitude_mean": np.asarray([-2.0, -1.5, 0.0, -1.5]),
            "amplitude_std": np.asarray([0.1, 0.2, 0.1, 0.2]),
            "phase_mean": np.asarray([0.0, 0.0, 0.0, -2.0]),
            "phase_std": np.asarray([0.1, 0.1, 0.1, 0.1]),
        }
        maps = feature_confidence_maps(payload, beta=1.0, base_threshold=-1.5)
        np.testing.assert_array_equal(
            maps["definite_air"], [True, False, False, True]
        )
        np.testing.assert_array_equal(
            maps["definite_good"], [False, False, True, False]
        )
        np.testing.assert_array_equal(
            maps["uncertain"], [False, True, False, False]
        )

    def test_stop_uses_only_first_uncertainty_threshold_crossing(self):
        rows = [
            {
                "checkpoint_index": 1,
                "uncertainty_fraction": 0.30,
                "distance_mm": 10.0,
                "route_length_mm": 30.0,
                "distance_fraction": 1.0 / 3.0,
            },
            {
                "checkpoint_index": 2,
                "uncertainty_fraction": 0.08,
                "distance_mm": 20.0,
                "route_length_mm": 30.0,
                "distance_fraction": 2.0 / 3.0,
            },
            {
                "checkpoint_index": 3,
                "uncertainty_fraction": 0.02,
                "distance_mm": 30.0,
                "route_length_mm": 30.0,
                "distance_fraction": 1.0,
            },
        ]
        selected = select_uncertainty_stop(rows, 0.10)
        self.assertEqual(selected["checkpoint_index"], 2)
        self.assertEqual(selected["early_stopped"], 1)
        self.assertAlmostEqual(selected["saved_distance_fraction"], 1.0 / 3.0)

        never = select_uncertainty_stop(rows, 0.01)
        self.assertEqual(never["checkpoint_index"], 3)
        self.assertEqual(never["early_stopped"], 0)


if __name__ == "__main__":
    unittest.main()
