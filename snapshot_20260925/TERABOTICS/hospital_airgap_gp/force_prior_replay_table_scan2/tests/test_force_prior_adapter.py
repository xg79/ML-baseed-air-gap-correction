from pathlib import Path
import sys

import numpy as np


CANDIDATE_DIR = Path(__file__).resolve().parents[1] / "candidate_client"
if str(CANDIDATE_DIR) not in sys.path:
    sys.path.insert(0, str(CANDIDATE_DIR))

from force_prior_adapter import (  # noqa: E402
    ForcePriorQualityConfig,
    build_live_force_prior,
)


def synthetic_contact(xy_scale=1.0):
    time_s = np.arange(0.0, 4.0, 0.01)
    force = np.zeros((len(time_s), 3))
    force[time_s >= 2.0, 2] = -3.0
    force[(time_s >= 2.0) & (time_s < 2.15), 2] = -4.0
    force[time_s >= 2.15, 0] = 0.1 * xy_scale
    force[time_s >= 2.15, 1] = 0.5 * xy_scale
    return time_s, force


def model_inputs():
    parameters = {
        feature: {"target_mean": -1.0}
        for feature in ("amplitude_error_log", "phase_error_log")
    }
    slopes = {
        feature: {"contact_to_gap_slope": -0.5}
        for feature in ("amplitude_error_log", "phase_error_log")
    }
    return parameters, slopes


def test_live_adapter_builds_direction_only_means():
    time_s, force = synthetic_contact()
    parameters, slopes = model_inputs()
    result = build_live_force_prior(
        time_s,
        force,
        (-10.0, 10.0, -10.0, 10.0),
        parameters,
        slopes,
        quality=ForcePriorQualityConfig(minimum_xy_jump_snr=0.0),
    )
    assert result.force_prior_enabled
    points = np.asarray([[0.0, -10.0], [0.0, 10.0]])
    values = result.mean_functions["phase_error_log"](points)
    assert values[1] < values[0]


def test_live_adapter_falls_back_when_quality_gate_is_impossible():
    time_s, force = synthetic_contact()
    parameters, slopes = model_inputs()
    result = build_live_force_prior(
        time_s,
        force,
        (-10.0, 10.0, -10.0, 10.0),
        parameters,
        slopes,
        quality=ForcePriorQualityConfig(minimum_xy_jump_snr=1e12),
    )
    assert not result.force_prior_enabled
    points = np.asarray([[-3.0, -4.0], [7.0, 8.0]])
    values = result.mean_functions["phase_error_log"](points)
    np.testing.assert_allclose(values, [-1.0, -1.0])

