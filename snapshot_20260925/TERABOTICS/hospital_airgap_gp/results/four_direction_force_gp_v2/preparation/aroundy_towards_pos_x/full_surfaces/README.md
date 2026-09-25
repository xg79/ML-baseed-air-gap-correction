# Table Scan Surface Analysis

## Summary

- Input NPZ files: `11`
- Full spatial scans processed: `11`
- Incomplete files given diagnostic figures: `0`
- Output grid: `161 x 161` over each requested full plane
- Per-file reference: `ref_start`
- Original base threshold: `-1.5`
- Coordinate frame: THz front view (`+X` right, `+Y` up)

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

Severity is retained only to reproduce and visualize the original-client
threshold rule. It is not an input to the route-only amplitude/phase GPs.

## Angle Summary

| Angle (deg) | Measured air | Surface air | Median severity | Surface centroid (mm) |
|---:|---:|---:|---:|---:|
| 0.0 | 74.1% | 74.1% | 1.776 | (-1.43, 0.01) |
| 2.0 | 75.2% | 75.5% | 1.958 | (-1.33, -0.15) |
| 4.0 | 6.5% | 7.1% | 0.569 | (1.31, -0.32) |
| 6.0 | 5.1% | 6.7% | 0.657 | (0.96, 0.06) |
| 8.0 | 8.3% | 9.0% | 1.053 | (0.75, -0.18) |
| 10.0 | 41.0% | 40.8% | 1.244 | (2.57, 0.14) |
| 12.0 | 57.0% | 56.1% | 1.693 | (2.06, -0.02) |
| 14.0 | 71.9% | 71.7% | 1.982 | (0.65, 0.22) |
| 16.0 | 86.5% | 86.1% | 2.333 | (-0.96, 0.02) |
| 18.0 | 87.2% | 86.5% | 2.553 | (-0.96, 0.03) |
| 20.0 | 87.4% | 86.4% | 2.639 | (-0.98, 0.05) |

## Outputs

- `figures/`: one four-panel result or diagnostic figure per input NPZ
- `surfaces/`: interpolated arrays and masks for every complete scan
- `table_scan_summary.csv`: per-file numerical results
- `table_scan_angle_summary.png`: angle trend overview
