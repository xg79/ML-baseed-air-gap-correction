import sys
import unittest
from pathlib import Path

import numpy as np


SCRIPTS = Path(__file__).resolve().parents[1] / "scripts"
if str(SCRIPTS) not in sys.path:
    sys.path.insert(0, str(SCRIPTS))

from plot_hospital_original_client_comparison import (  # noqa: E402
    _largest_radius_component,
    compute_waveform_maps,
)


class OriginalClientComparisonTest(unittest.TestCase):
    def test_vectorized_maps_match_original_scalar_equations(self):
        rng = np.random.default_rng(17)
        waveforms = rng.normal(size=(7, 64))
        reference = rng.normal(size=64)
        time_axis = np.arange(64, dtype=np.float64) * 0.1

        result = compute_waveform_maps(
            waveforms,
            reference,
            time_axis,
            base_threshold=-1.5,
            chunk_size=3,
        )

        half = waveforms.shape[1] // 2
        frequency = np.fft.rfftfreq(half, time_axis[1] - time_axis[0])
        band = (frequency > 0.1) & (frequency < 1.0)
        reference_ratio = (
            np.fft.rfft(reference[half:]) / np.fft.rfft(reference[:half])
        )
        amplitude_errors = []
        phase_errors = []
        for waveform in waveforms:
            sample_ratio = (
                np.fft.rfft(waveform[half:])
                / np.fft.rfft(waveform[:half])
            )
            impedance = (sample_ratio / reference_ratio)[band]
            amplitude_errors.append(
                np.log(np.sqrt(np.mean((np.abs(impedance) - 1.0) ** 2)))
            )
            phase_errors.append(
                np.log(np.sqrt(np.mean(np.angle(impedance) ** 2)))
            )

        np.testing.assert_allclose(
            result["amplitude_error_log"], amplitude_errors, rtol=1e-12
        )
        np.testing.assert_allclose(
            result["phase_error_log"], phase_errors, rtol=1e-12
        )
        np.testing.assert_allclose(
            result["p2p"], np.ptp(waveforms[:, half:], axis=1)
        )
        np.testing.assert_array_equal(
            result["air_flags"], result["severity"] >= 1.5
        )

    def test_radius_component_matches_original_dbscan_tie_rule(self):
        points = np.asarray(
            [[0.0, 0.0], [0.1, 0.0], [5.0, 5.0], [5.1, 5.0], [20.0, 20.0]]
        )
        indices = _largest_radius_component(points, radius=0.2)
        np.testing.assert_array_equal(indices, [0, 1])

    def test_all_isolated_points_are_reported_as_dbscan_noise(self):
        points = np.asarray([[0.0, 0.0], [2.0, 0.0], [4.0, 0.0]])
        indices = _largest_radius_component(points, radius=0.5)
        self.assertEqual(len(indices), 0)


if __name__ == "__main__":
    unittest.main()
