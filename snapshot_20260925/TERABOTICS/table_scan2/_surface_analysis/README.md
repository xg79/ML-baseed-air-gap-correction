# Table Scan Surface Analysis

## Summary

- Input NPZ files: `6`
- Full spatial scans processed: `6`
- Incomplete files given diagnostic figures: `0`
- Output grid: `161 x 161` over each requested full plane
- Per-file reference: `ref_start`
- Original base threshold: `-1.5`

## Processing

At each real measured coordinate, the frequency-domain impedance ratio from
`air_gap_client_original.py` is converted into amplitude and phase log-RMSE.
Those two scalar maps are linearly interpolated over the full plane; pixels
outside the measured convex hull use nearest-neighbour fill. This does not
interpolate raw waveforms.

The full-plane outputs are then calculated as:

```text
amplitude_evidence = -amplitude_error_log
phase_evidence     = -phase_error_log
severity           = max(amplitude_evidence, phase_evidence)
air                = amplitude_error_log <= -1.5
                     OR phase_error_log <= -1.5
```

The original largest-cluster rule is applied to every interpolated grid pixel,
not only to a perimeter or sparse route. The black star is that full-plane
centroid; the cyan cross is the centroid from measured points before
interpolation.

## Angle Summary

| Angle (deg) | Measured air | Surface air | Median severity | Surface centroid (mm) |
|---:|---:|---:|---:|---:|
| 0.0 | 59.3% | 59.0% | 1.606 | (-1.28, 0.95) |
| 4.0 | 3.5% | 3.7% | 0.383 | (-0.75, 1.73) |
| 8.0 | 4.0% | 4.3% | 0.746 | (-1.02, 0.92) |
| 12.0 | 49.6% | 49.1% | 1.473 | (-1.16, 4.07) |
| 16.0 | 66.2% | 64.8% | 1.948 | (-0.91, 2.58) |
| 20.0 | 81.1% | 80.3% | 2.249 | (-1.00, 0.80) |

## Outputs

- `figures/`: one four-panel result or diagnostic figure per input NPZ
- `surfaces/`: interpolated arrays and masks for every complete scan
- `table_scan_summary.csv`: per-file numerical results
- `table_scan_angle_summary.png`: angle trend overview
