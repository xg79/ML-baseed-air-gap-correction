import tempfile
import unittest
from pathlib import Path

import numpy as np

from multi_air_gap_capture import (
    capture_zigzag_scan,
    save_scan,
    stage_to_saved_coords,
    zigzag_line_targets,
)


class FakeClient:
    def __init__(self, pulse_length=12):
        self.pulse_length = pulse_length
        self.pulse_index = 0

    def _pulse(self):
        pulse = np.full(self.pulse_length, self.pulse_index, dtype=float)
        self.pulse_index += 1
        return pulse

    def scan_lines(
        self,
        lines,
        position_tolerance,
        segment_timeout,
        before_move_delay,
        sample_start_delay,
    ):
        raw_positions = []
        raw_waveforms = []
        raw_line_ids = []
        for line_index, (start, end) in enumerate(np.asarray(lines)):
            positions = np.linspace(start, end, 12)
            raw_positions.append(positions)
            raw_waveforms.append(
                np.stack([self._pulse() for _ in range(positions.shape[0])])
            )
            raw_line_ids.append(
                np.full(positions.shape[0], line_index, dtype=int)
            )
        return {
            "raw_stage_coords": np.concatenate(raw_positions),
            "raw_wfs": np.concatenate(raw_waveforms),
            "raw_line_ids": np.concatenate(raw_line_ids),
            "line_durations": np.full(len(lines), 1.0),
            "time": np.arange(self.pulse_length, dtype=float),
        }


class MultiAirGapCaptureTests(unittest.TestCase):
    def test_zigzag_targets_have_equal_alternating_lines(self):
        targets = zigzag_line_targets(
            radius=7.0, num_lines=8, samples_per_line=5
        )

        self.assertEqual(targets.shape, (8, 5, 2))
        np.testing.assert_allclose(targets[0, 0], [-7.0, -7.0])
        np.testing.assert_allclose(targets[0, -1], [7.0, -7.0])
        np.testing.assert_allclose(targets[1, 0], [7.0, -5.0])
        np.testing.assert_allclose(targets[1, -1], [-7.0, -5.0])
        np.testing.assert_allclose(targets[-1, 0], [7.0, 7.0])
        np.testing.assert_allclose(targets[-1, -1], [-7.0, 7.0])

    def test_capture_has_exactly_the_requested_samples_on_every_line(self):
        scan = capture_zigzag_scan(
            FakeClient(),
            radius=7.0,
            num_lines=8,
            samples_per_line=6,
            position_tolerance=0.001,
            position_timeout=0.1,
            before_move_delay=0.0,
            sample_start_delay=0.0,
        )

        self.assertEqual(scan["line_wfs"].shape, (8, 6, 12))
        self.assertEqual(scan["line_stage_coords"].shape, (8, 6, 2))
        self.assertEqual(scan["line_coords"].shape, (8, 6, 2))
        np.testing.assert_allclose(
            scan["line_coords"], stage_to_saved_coords(scan["line_stage_coords"])
        )
        self.assertTrue(np.all(np.diff(scan["grid_stage_coords"][:, :, 0]) >= 0))
        self.assertGreater(scan["raw_wfs"].shape[0], 8 * 2)
        self.assertEqual(scan["raw_samples_per_line"].shape, (8,))
        self.assertEqual(scan["line_max_raw_spacing_mm"].shape, (8,))

    def test_saved_file_keeps_sequence_grid_and_raw_arrays(self):
        num_lines = 4
        samples_per_line = 5
        scan = capture_zigzag_scan(
            FakeClient(pulse_length=8),
            radius=3.0,
            num_lines=num_lines,
            samples_per_line=samples_per_line,
            position_tolerance=0.001,
            position_timeout=0.1,
            before_move_delay=0.0,
            sample_start_delay=0.0,
        )

        with tempfile.TemporaryDirectory() as directory:
            path = Path(directory) / "scan.npz"
            save_scan(
                path,
                scan,
                reference=np.arange(8, dtype=float),
                time_axis=np.asarray([0.0, 1.0]),
                radius=3.0,
                num_lines=num_lines,
                samples_per_line=samples_per_line,
                scan_index=1,
                label="test",
                captured_at="2026-06-13T12:00:00+01:00",
            )

            with np.load(str(path)) as data:
                self.assertEqual(data["coords"].shape, (20, 2))
                self.assertEqual(data["wfs"].shape, (20, 8))
                self.assertEqual(data["line_coords"].shape, (4, 5, 2))
                self.assertEqual(data["line_wfs"].shape, (4, 5, 8))
                self.assertEqual(data["grid_wfs"].shape, (4, 5, 8))
                np.testing.assert_array_equal(
                    np.bincount(data["line_ids"]), [5, 5, 5, 5]
                )
                self.assertEqual(data["scan_pattern"].item(), "zigzag")
                self.assertEqual(data["raw_wfs"].shape[1], 8)
                self.assertEqual(data["raw_samples_per_line"].shape, (4,))
                self.assertEqual(data["line_max_raw_spacing_mm"].shape, (4,))
                np.testing.assert_array_equal(data["ref_start"], np.arange(8))


if __name__ == "__main__":
    unittest.main()
