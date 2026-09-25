from pathlib import Path
import sys

import numpy as np


MODULE_DIR = Path(__file__).resolve().parents[1]
if str(MODULE_DIR) not in sys.path:
    sys.path.insert(0, str(MODULE_DIR))

from force_prior import (  # noqa: E402
    DirectionalFeatureMean,
    ForceTrace,
    detect_contact_transient,
    directional_probability,
    matern52_kernel,
    predict_prefix,
    prepare_prefix_geometry,
    prepare_prefix_targets,
)


def test_directional_probability_runs_contact_to_gap():
    points = np.asarray([[0.0, -10.0], [0.0, 0.0], [0.0, 10.0]])
    probability = directional_probability(
        points, (0.0, 1.0), (-10.0, 10.0, -10.0, 10.0)
    )
    np.testing.assert_allclose(probability, [0.0, 0.5, 1.0])


def test_feature_mean_is_lower_toward_gap_for_negative_slope():
    prior = DirectionalFeatureMean(
        global_mean=-1.0,
        contact_to_gap_slope=-0.8,
        gap_direction_image_xy=(0.0, 1.0),
        bounds=(-10.0, 10.0, -10.0, 10.0),
    )
    values = prior(np.asarray([[0.0, -10.0], [0.0, 10.0]]))
    assert values[1] < values[0]


def test_contact_detector_applies_y_flip_and_opposite_gap_direction():
    time_s = np.arange(0.0, 4.0, 0.01)
    force = np.zeros((len(time_s), 3), dtype=np.float64)
    onset = time_s >= 2.0
    force[onset, 2] = -3.0
    force[(time_s >= 2.0) & (time_s < 2.15), 2] = -4.0
    force[time_s >= 2.15, 0] = 0.1
    force[time_s >= 2.15, 1] = 0.5
    trace = ForceTrace(Path("synthetic.bag"), "/force", "base", time_s, force)
    estimate = detect_contact_transient(trace)
    # Sensor +Y becomes image -Y contact, so the opposite gap is image +Y.
    assert estimate.gap_direction_image_xy[1] > 0.9
    assert estimate.delta_force_sensor_xyz[2] < 0.0


def test_prefix_nonzero_mean_matches_direct_full_gp():
    route = np.asarray([[-1.0, 0.0], [0.0, 0.0], [1.0, 0.0]])
    query = np.asarray([[-0.5, 0.0], [0.5, 0.0]])
    values = np.asarray([-0.8, -1.1, -1.4])
    parameters = {
        "lengthscale_x": 0.4,
        "lengthscale_y": 0.4,
        "signal_std": 1.2,
        "noise_std": 0.1,
    }
    prior = lambda xy: -1.0 - 0.2 * xy[:, 0]
    target_std = 0.7
    geometry = prepare_prefix_geometry(route, query, parameters)
    targets = prepare_prefix_targets(
        geometry, route, values, query, prior, target_std
    )
    result = predict_prefix(geometry, targets, len(route))

    all_points = np.vstack([route, query])
    minimum = np.min(all_points, axis=0)
    span = np.ptp(all_points, axis=0)
    span[span < 1e-9] = 1.0
    train = (route - minimum) / span
    test = (query - minimum) / span
    kernel = matern52_kernel(
        train,
        train,
        parameters["lengthscale_x"],
        parameters["lengthscale_y"],
        parameters["signal_std"] ** 2,
    )
    kernel.flat[:: len(route) + 1] += parameters["noise_std"] ** 2 + 1e-6
    cross = matern52_kernel(
        train,
        test,
        parameters["lengthscale_x"],
        parameters["lengthscale_y"],
        parameters["signal_std"] ** 2,
    )
    residual = (values - prior(route)) / target_std
    expected = prior(query) + target_std * cross.T @ np.linalg.solve(kernel, residual)
    np.testing.assert_allclose(result.mean, expected, rtol=1e-10, atol=1e-10)
