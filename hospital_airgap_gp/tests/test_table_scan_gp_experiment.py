import sys
import unittest
from pathlib import Path

import numpy as np


SCRIPTS = Path(__file__).resolve().parents[1] / "scripts"
if str(SCRIPTS) not in sys.path:
    sys.path.insert(0, str(SCRIPTS))

from run_table_scan_gp_experiment import (  # noqa: E402
    SurfaceRecord,
    _training_matrix,
    _training_route_matrix,
    apply_quality_exclusions,
    apply_early_stop_policy,
    centroid_offsets,
    combine_feature_posteriors,
    directional_probability,
    shared_kernel_nll,
    tune_shared_kernel,
)


def surface_record(scan_id, surface, valid=None):
    surface = np.asarray(surface, dtype=np.float64)
    axis = np.linspace(-11.0, 11.0, surface.shape[0])
    if valid is None:
        valid = np.ones_like(surface, dtype=bool)
    return SurfaceRecord(
        scan_id=scan_id,
        source_group="test",
        source_path=Path(f"{scan_id}.npz"),
        angle_deg=0.0,
        x_axis=axis,
        y_axis=axis.copy(),
        amplitude_error_log=surface,
        phase_error_log=surface + 0.1,
        severity=-surface,
        air_mask=surface <= -1.5,
        linear_valid_mask=np.asarray(valid, dtype=bool),
        surface_path=Path(f"{scan_id}_surface.npz"),
    )


class TableScanGPExperimentTest(unittest.TestCase):
    def test_centroid_offsets_are_gp_minus_original(self):
        dx, dy, distance = centroid_offsets([1.0, -2.0], [2.5, 2.0])
        self.assertEqual(dx, 1.5)
        self.assertEqual(dy, 4.0)
        self.assertAlmostEqual(distance, np.hypot(1.5, 4.0))
        self.assertEqual(centroid_offsets(None, [1.0, 2.0]), ("", "", ""))

    def test_quality_exclusion_matches_exact_group_and_scan_id(self):
        records = [
            surface_record("keep", np.zeros((5, 5))),
            surface_record("drop", np.ones((5, 5))),
        ]
        exclusions = {
            ("test", "drop"): {
                "source_group": "test",
                "scan_id": "drop",
                "reason": "confirmed invalid",
            }
        }
        retained, excluded = apply_quality_exclusions(records, exclusions)
        self.assertEqual([record.scan_id for record in retained], ["keep"])
        self.assertEqual([row["scan_id"] for row in excluded], ["drop"])

    def test_rotation_augmentation_and_full_plane_coordinate_scale(self):
        surface = np.arange(49, dtype=np.float64).reshape(7, 7)
        valid = np.zeros((7, 7), dtype=bool)
        valid[1:-1, 1:-1] = True
        coords, targets, span = _training_matrix(
            [surface_record("one", surface, valid)],
            "amplitude_error_log",
            training_grid_size=7,
        )

        self.assertEqual(targets.shape[1], 4)
        np.testing.assert_allclose(span, [22.0, 22.0])
        self.assertGreaterEqual(np.min(coords), 0.0)
        self.assertLessEqual(np.max(coords), 1.0)
        for column in range(4):
            self.assertAlmostEqual(float(np.mean(targets[:, column])), 0.0)
            self.assertAlmostEqual(float(np.std(targets[:, column])), 1.0)

    def test_tuned_kernel_is_isotropic_and_improves_nll(self):
        axis = np.linspace(-1.0, 1.0, 7)
        xx, yy = np.meshgrid(axis, axis)
        records = [
            surface_record(
                f"scan_{index}",
                -1.0 + 0.3 * np.cos(2.0 * xx + phase)
                + 0.2 * np.sin(2.0 * yy - phase),
            )
            for index, phase in enumerate((0.0, 0.3, 0.6))
        ]
        gap_directions = {record.scan_id: (0.0, 1.0) for record in records}
        slopes = {"amplitude_error_log": 0.2, "phase_error_log": 0.2}
        tuned = tune_shared_kernel(
            records,
            "amplitude_error_log",
            pitch_mm=0.4,
            route_spacing_mm=0.1,
            max_observations=100,
            gap_directions=gap_directions,
            slopes=slopes,
            force_prior_strength=1.0,
            optimizer_maxiter=30,
            optimizer_restarts=2,
        )

        self.assertEqual(tuned["kernel"], "isotropic_matern_5_2")
        self.assertEqual(tuned["lengthscale_x"], tuned["lengthscale_y"])
        self.assertEqual(tuned["augmented_surface_count"], 12)
        self.assertLessEqual(tuned["optimized_nll"], tuned["fixed_nll"] + 1e-7)

    def test_route_matrix_rotation_augmentation_and_scale(self):
        surface = np.arange(49, dtype=np.float64).reshape(7, 7)
        record = surface_record("one", surface)
        gap_directions = {"one": (0.0, 1.0)}
        slopes = {"amplitude_error_log": 0.0, "phase_error_log": 0.0}

        coords, targets, span = _training_route_matrix(
            [record],
            "amplitude_error_log",
            pitch_mm=2.0,
            route_spacing_mm=0.5,
            max_observations=200,
            gap_directions=gap_directions,
            slopes=slopes,
            force_prior_strength=1.0,
        )

        self.assertEqual(targets.shape[1], 4)
        np.testing.assert_allclose(span, [22.0, 22.0])
        self.assertGreaterEqual(np.min(coords), 0.0)
        self.assertLessEqual(np.max(coords), 1.0)
        for column in range(4):
            self.assertAlmostEqual(float(np.mean(targets[:, column])), 0.0)
            self.assertAlmostEqual(float(np.std(targets[:, column])), 1.0)

    def test_route_matrix_force_mean_rotates_with_surface(self):
        axis = np.linspace(-11.0, 11.0, 9)
        xx, yy = np.meshgrid(axis, axis)
        bounds = (float(axis[0]), float(axis[-1]), float(axis[0]), float(axis[-1]))
        relative_field = directional_probability(
            np.column_stack([xx.ravel(), yy.ravel()]), (0.0, 1.0), bounds
        ).reshape(xx.shape)
        slope = 2.0
        surface = 5.0 + slope * (relative_field - 0.5)
        record = surface_record("one", surface)
        gap_directions = {"one": (0.0, 1.0)}
        slopes = {"amplitude_error_log": slope, "phase_error_log": slope}

        _, targets, _ = _training_route_matrix(
            [record],
            "amplitude_error_log",
            pitch_mm=2.0,
            route_spacing_mm=0.5,
            max_observations=200,
            gap_directions=gap_directions,
            slopes=slopes,
            force_prior_strength=1.0,
        )

        # The surface is an exact affine function of the (unrotated) force
        # direction field, so if the field is rotated in lock-step with the
        # surface for every augmentation copy, every column's residual after
        # subtracting the force-informed mean is ~0 -- not just column 0.
        self.assertEqual(targets.shape[1], 4)
        for column in range(4):
            self.assertLess(float(np.std(targets[:, column])), 1e-6)

    def test_shared_nll_is_invariant_to_rotating_targets(self):
        axis = np.linspace(0.0, 1.0, 5)
        xx, yy = np.meshgrid(axis, axis)
        coords = np.column_stack([xx.ravel(), yy.ravel()])
        target = (xx + 2.0 * yy).ravel()
        rotated = np.rot90(target.reshape(5, 5)).ravel()
        parameters = np.log([0.2, 1.0, 0.1])

        original_nll = shared_kernel_nll(parameters, coords, target[:, None])
        rotated_nll = shared_kernel_nll(parameters, coords, rotated[:, None])

        self.assertAlmostEqual(original_nll, rotated_nll, places=8)

    def test_feature_probabilities_use_original_client_or_rule(self):
        result = combine_feature_posteriors(
            amplitude_mean=np.asarray([-2.0, 0.0]),
            amplitude_std=np.asarray([0.1, 0.1]),
            phase_mean=np.asarray([0.0, -2.0]),
            phase_std=np.asarray([0.1, 0.1]),
            base_threshold=-1.5,
        )

        self.assertTrue(np.all(result["air_probability"] > 0.99))
        np.testing.assert_array_equal(result["mean_rule_mask"], [True, True])

    def test_early_stop_requires_consecutive_stable_checkpoints(self):
        rows = []
        for index, distance in enumerate((25.0, 50.0, 75.0, 100.0), start=1):
            rows.append(
                {
                    "scan_id": "scan",
                    "source_group": "test",
                    "angle_deg": 10.0,
                    "method": "tuned",
                    "checkpoint_index": index,
                    "checkpoint": str(int(distance)),
                    "distance_mm": distance,
                    "route_length_mm": 100.0,
                    "reference_label": "bottom_center",
                    "predicted_label": "bottom_center",
                    "predicted_centroid_x_mm": 0.0,
                    "predicted_centroid_y_mm": -8.0 + 0.1 * index,
                    "reference_centroid_x_mm": 0.0,
                    "reference_centroid_y_mm": -8.0,
                    "centroid_offset_x_mm": 0.0,
                    "centroid_offset_y_mm": 0.1 * index,
                    "centroid_offset_distance_mm": 0.1 * index,
                    "maximum_air_probability": 0.99,
                    "observed_air_points": 10,
                    "centroid_error_mm": 0.2,
                    "mask_iou": 0.8,
                }
            )
        policy = {
            "name": "test",
            "minimum_distance_mm": 50.0,
            "stable_checkpoints": 2,
            "minimum_peak_probability": 0.95,
            "minimum_observed_air_points": 5,
            "centroid_tolerance_mm": 1.0,
        }

        selected = apply_early_stop_policy(rows, policy)

        self.assertEqual(selected["selected_distance_mm"], 75.0)
        self.assertEqual(selected["early_stopped"], 1)
        self.assertEqual(selected["incorrect_early_stop"], 0)
        self.assertEqual(selected["wrong_location_early_stop"], 0)

        for row in rows[1:3]:
            row["predicted_label"] = "top_center"
        wrong_location = apply_early_stop_policy(rows, policy)
        self.assertEqual(wrong_location["selected_distance_mm"], 75.0)
        self.assertEqual(wrong_location["binary_incorrect_early_stop"], 0)
        self.assertEqual(wrong_location["incorrect_early_stop"], 1)
        self.assertEqual(wrong_location["wrong_location_early_stop"], 1)


if __name__ == "__main__":
    unittest.main()
