# Table Scan Surface Analysis

## Summary

- Input NPZ files: `8`
- Full spatial scans processed: `8`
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
| 0.0 | 72.2% | 72.4% | 1.745 | (-1.43, 0.09) |
| 2.0 | 75.6% | 75.7% | 1.901 | (-1.42, -0.25) |
| 4.0 | 26.3% | 25.4% | 1.132 | (-0.12, -0.12) |
| 6.0 | 8.0% | 7.8% | 0.598 | (-0.87, -0.95) |
| 8.0 | 11.4% | 11.3% | 1.097 | (-1.00, -1.18) |
| 10.0 | 50.3% | 50.0% | 1.502 | (-1.28, -3.94) |
| 12.0 | 58.7% | 57.9% | 1.736 | (-1.07, -3.23) |
| 14.0 | 68.9% | 68.1% | 2.037 | (-0.79, -2.07) |

## Outputs

- `figures/`: one four-panel result or diagnostic figure per input NPZ
- `surfaces/`: interpolated arrays and masks for every complete scan
- `table_scan_summary.csv`: per-file numerical results
- `table_scan_angle_summary.png`: angle trend overview
