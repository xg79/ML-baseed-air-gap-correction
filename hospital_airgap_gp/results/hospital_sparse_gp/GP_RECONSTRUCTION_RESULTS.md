# GP Sparse-Line Reconstruction Run

- Generated: 2026-07-23T10:36:24.615685+00:00
- Scans evaluated: 127
- Allowed regions: `control, ROI` (paths containing `excised` are rejected)
- Target: `combined_severity`
- Severity threshold: `2.0` (existing_rule_based_detector)
- Skipped or failed scan/configuration operations: 3

## Best GP field RMSE at each line count

| Lines | Pattern | Scan fraction | RMSE | Centroid error (mm) | Direction agreement | False-safe rate* | 95% coverage |
|---:|---|---:|---:|---:|---:|---:|---:|
| 2 | progressive | 0.092 | 0.501 | 3.50 | 0.543 | 0.424 | 0.876 |
| 4 | uniform | 0.184 | 0.358 | 2.14 | 0.724 | 0.207 | 0.867 |
| 6 | progressive | 0.275 | 0.277 | 1.75 | 0.764 | 0.174 | 0.806 |
| 8 | uniform | 0.367 | 0.233 | 1.45 | 0.756 | 0.130 | 0.739 |
| 12 | progressive | 0.547 | 0.220 | 1.42 | 0.897 | 0.077 | 0.703 |

## Eight-line method comparison

| Pattern | Method | RMSE | Centroid error (mm) | Direction agreement | False-safe rate* |
|---|---|---:|---:|---:|---:|
| prefix | gp | 0.568 | 4.06 | 0.591 | 0.239 |
| prefix | linear | 0.629 | 3.54 | 0.669 | 0.174 |
| prefix | nearest | 0.629 | 3.49 | 0.685 | 0.174 |
| prefix | rbf | 0.862 | 4.53 | 0.606 | 0.130 |
| progressive | gp | 0.257 | 1.77 | 0.795 | 0.130 |
| progressive | linear | 0.266 | 1.53 | 0.772 | 0.163 |
| progressive | nearest | 0.325 | 1.62 | 0.803 | 0.043 |
| progressive | rbf | 0.249 | 1.71 | 0.811 | 0.109 |
| uniform | gp | 0.233 | 1.45 | 0.756 | 0.130 |
| uniform | linear | 0.243 | 1.28 | 0.795 | 0.152 |
| uniform | nearest | 0.303 | 1.48 | 0.843 | 0.065 |
| uniform | rbf | 0.228 | 1.31 | 0.811 | 0.098 |

\* False-safe rate is conditional on scans whose full measured severity reference indicates an action rather than good contact.

## Interpretation limits

The full measured scan is a retrospective reference, not an independent optical air-gap ground truth. The GP reconstructs the existing THz rule-based severity field and cannot by itself separate correctable probe tilt from scars, dry skin, local topography, or other tissue effects.

Rows with different line counts reuse the same scan and must not be treated as independent samples. Kernel settings and the fixed severity threshold were not tuned on held-out patients in this proof of concept.
