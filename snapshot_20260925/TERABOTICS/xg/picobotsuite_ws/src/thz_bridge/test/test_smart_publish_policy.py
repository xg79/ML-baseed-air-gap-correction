#!/usr/bin/env python3
import importlib.util
import pathlib
import unittest


BRIDGE = pathlib.Path(__file__).resolve().parents[1] / "scripts" / "thz_flask_bridge.py"
SPEC = importlib.util.spec_from_file_location("thz_smart_policy_test", str(BRIDGE))
MODULE = importlib.util.module_from_spec(SPEC)
SPEC.loader.exec_module(MODULE)


POLICY = {
    "strategy": "smart_bounded_v1",
    "minimum_gap_area_fraction": 0.05,
    "minimum_probability_contrast": 0.20,
    "minimum_gradient_norm_per_mm": 0.05,
    "minimum_plane_r_squared": 0.35,
    "minimum_uncertainty_reliability": 0.35,
    "minimum_covered_cells": 300,
    "minimum_angle_deg": 1.0,
    "maximum_angle_deg": 6.0,
    "maximum_centroid_fallback_angle_deg": 4.0,
    "minimum_centroid_offset_mm": 1.0,
    "roll_from_thz_xy": [0.0, -1.0],
    "pitch_from_thz_xy": [-1.0, 0.0],
}


def payload(**updates):
    shadow = {
        "mode": "local",
        "strategy": "probability_gradient",
        "direction_thz_xy": [-0.8, -0.6],
        "gap_area_fraction": 0.25,
        "probability_contrast": 0.8,
        "probability_gradient_norm_per_mm": 0.3,
        "probability_plane_r_squared": 0.7,
        "mean_uncertainty_reliability": 0.5,
        "mean_probability_confidence": 0.8,
        "covered_cell_count": 750,
        "soft_centroid_offset_norm_mm": 5.0,
        "saturated_global_gap": False,
    }
    shadow.update(updates)
    return {"gap_area_fraction": shadow["gap_area_fraction"], "shadow_correction": shadow}


class SmartPublishPolicyTest(unittest.TestCase):
    def decide(self, **updates):
        return MODULE.build_smart_correction_decision(
            payload(**updates), dict(POLICY)
        )

    def test_good_contact_is_zero_rotation_hold(self):
        decision = self.decide(
            mode="good_contact",
            strategy="do_not_correct",
            direction_thz_xy=None,
            gap_area_fraction=0.0,
        )
        self.assertFalse(decision["apply_rotation"])
        self.assertEqual(decision["strategy_used"], "smart_hold")
        self.assertEqual(decision["total_angle_deg"], 0.0)

    def test_reliable_gradient_uses_hardware_mapping_and_total_limit(self):
        decision = self.decide()
        self.assertTrue(decision["apply_rotation"])
        self.assertEqual(decision["strategy_used"], "probability_gradient")
        self.assertGreater(decision["roll_deg"], 0.0)
        self.assertGreater(decision["pitch_deg"], 0.0)
        self.assertLessEqual(decision["total_angle_deg"], 6.0)

    def test_low_confidence_gradient_is_held(self):
        decision = self.decide(probability_plane_r_squared=0.1)
        self.assertFalse(decision["apply_rotation"])
        self.assertIn("plane_fit", decision["reason"])

    def test_centroid_fallback_uses_its_four_degree_limit(self):
        decision = self.decide(
            strategy="confidence_weighted_centroid",
            gap_area_fraction=1.0,
            mean_probability_confidence=1.0,
            mean_uncertainty_reliability=1.0,
            soft_centroid_offset_norm_mm=8.0,
        )
        self.assertTrue(decision["apply_rotation"])
        self.assertEqual(
            decision["strategy_used"], "confidence_weighted_centroid"
        )
        self.assertAlmostEqual(decision["total_angle_deg"], 4.0)

    def test_saturated_global_map_requires_active_probe(self):
        decision = self.decide(
            mode="global_saturated",
            saturated_global_gap=True,
        )
        self.assertFalse(decision["apply_rotation"])
        self.assertIn("not_saturated_global", decision["reason"])


if __name__ == "__main__":
    unittest.main()
