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
| 0.0 | 74.7% | 74.4% | 1.757 | (-1.38, -0.09) |
| 2.0 | 54.6% | 55.0% | 1.626 | (-0.92, -2.52) |
| 4.0 | 3.4% | 3.2% | 0.036 | (-2.98, 0.97) |
| 6.0 | 32.0% | 32.1% | 1.085 | (-0.07, -2.98) |
| 8.0 | 4.2% | 4.1% | 0.572 | (3.38, 0.81) |
| 10.0 | 5.6% | 5.2% | 0.969 | (-0.59, 0.82) |
| 14.0 | 59.8% | 58.8% | 1.865 | (-1.05, 3.23) |
| 18.0 | 75.6% | 74.5% | 2.187 | (-0.95, 1.48) |

## Outputs

- `figures/`: one four-panel result or diagnostic figure per input NPZ
- `surfaces/`: interpolated arrays and masks for every complete scan
- `table_scan_summary.csv`: per-file numerical results
- `table_scan_angle_summary.png`: angle trend overview
