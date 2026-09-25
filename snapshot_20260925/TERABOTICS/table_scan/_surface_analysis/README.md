# Table Scan Surface Analysis

## Summary

- Input NPZ files: `9`
- Full spatial scans processed: `7`
- Incomplete files given diagnostic figures: `2`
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
| 0.0 | 0.0% | 0.0% | 0.844 | none |
| 5.0 | 0.0% | 0.0% | 0.769 | none |
| 10.0 | 34.3% | 34.1% | 1.212 | (-1.80, 4.38) |
| 15.0 | 65.2% | 63.7% | 2.033 | (-0.88, 2.75) |
| 20.0 | 84.6% | 83.8% | 2.290 | (-1.07, 0.33) |
| 25.0 | 87.1% | 86.2% | 2.604 | (-1.02, 0.06) |
| 30.0 | 87.6% | 86.7% | 2.757 | (-1.01, 0.06) |

## Outputs

- `figures/`: one four-panel result or diagnostic figure per input NPZ
- `surfaces/`: interpolated arrays and masks for every complete scan
- `table_scan_summary.csv`: per-file numerical results
- `table_scan_angle_summary.png`: angle trend overview
