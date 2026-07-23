# Continuous Route Experiment

- Generated: 2026-07-23T12:44:09.340942+00:00
- Scans: 127 control/ROI scans; excised scans excluded
- Sensor spot diameter: 3.0 mm
- Route observations: simulated replay from the complete measured hospital raster

## Full Route Geometry

| Route | Mean length (mm) | Fraction of measured raster | Mean pitch (mm) | Mean 3 mm spot coverage | Worst max distance (mm) |
|---|---:|---:|---:|---:|---:|
| spiral_3mm | 200.9 | 0.410 | 3.00 | 0.988 | 2.11 |
| spiral_overlap | 287.1 | 0.588 | 1.93 | 1.000 | 1.16 |
| zigzag_12 | 285.4 | 0.584 | 1.93 | 1.000 | 1.02 |
| zigzag_8 | 197.3 | 0.404 | 3.03 | 0.977 | 1.57 |

## Equal 200 mm Stage Budget

| Route | Spot coverage | RMSE | Centroid error (mm) | Direction agreement | Missed action |
|---|---:|---:|---:|---:|---:|
| spiral_overlap | 0.738 | 0.253 | 1.54 | 0.858 | 0.083 |
| zigzag_12 | 0.725 | 0.277 | 1.83 | 0.811 | 0.167 |

## GP At Full Route

| Route | Distance (mm) | Spot coverage | RMSE | Centroid error (mm) | Direction agreement | Missed action |
|---|---:|---:|---:|---:|---:|---:|
| spiral_3mm | 200.9 | 0.988 | 0.193 | 1.38 | 0.787 | 0.190 |
| spiral_overlap | 287.1 | 1.000 | 0.166 | 0.90 | 0.890 | 0.119 |
| zigzag_12 | 285.4 | 1.000 | 0.164 | 1.02 | 0.843 | 0.167 |
| zigzag_8 | 197.3 | 0.977 | 0.191 | 1.25 | 0.835 | 0.167 |

## Conservative Positive-Stop Policy

The policy never declares good contact early. It stops only after two consecutive checkpoints predict the same actionable direction, an observed sample exceeds the fixed severity threshold, and peak GP gap probability is at least 0.95.

| Route | Mean selected distance (mm) | Early stop | Correct early / action scans | Wrong early / action scans | False early / no-action scans |
|---|---:|---:|---:|---:|---:|
| spiral_3mm | 178.8 | 0.472 | 0.619 | 0.071 | 0.047 |
| spiral_overlap | 218.3 | 0.583 | 0.762 | 0.071 | 0.093 |
| zigzag_12 | 212.1 | 0.583 | 0.702 | 0.131 | 0.093 |
| zigzag_8 | 166.4 | 0.472 | 0.595 | 0.095 | 0.047 |

## Interpretation Boundary

The spiral was not physically acquired in hospital. Its values are sampled from a linear interpolation of the complete 1 mm raster, so this is a route-planning replay, not independent evidence that the spiral will achieve the same clinical performance.

The action reference is still the complete THz severity field, not a manual correctable-versus-non-correctable label. The policy therefore cannot yet be used as a robot controller.
