# Outer-In GP Full-Field Prediction

## One-Minute Conclusion

This run adds the missing GP stage. The model receives only the 4 mm outer-in
observations and predicts severity at every coordinate of the complete
22-line raster. It does **not** require a separately interpolated surface: the
GP posterior is the reconstructed surface.

On the primary 79-scan manual-only subset, localized 3x3 position accuracy is
`19.2%` for direct
path-only processing, `30.8%`
for fixed-kernel GP, and
`38.5%` for
observation-optimized GP. The paired 95% intervals for GP minus direct are
`[-10.7%, +33.3%]`
and
`[+0.0%, +40.0%]`.
Binary accuracy does not improve: direct is `43.0%`, fixed GP is `44.3%`,
and optimized GP is `41.8%`. The present benefit is therefore localization,
not reliable gap-versus-good-contact detection.

Full-field held-out RMSE is `0.210` for the fixed
kernel and `0.206` for the optimized kernel.
Their empirical 95% interval coverages are `70.9%`
and `92.7%` respectively. Kernel optimization
succeeded on `100.0%` of scans.

## What Was Fitted

- Input per scan: every real severity observation selected by the outer-in replay
- Query locations: all complete 22-line measured coordinates
- Target: `severity = max(-log amplitude RMSE, -log phase RMSE)`
- Air threshold: `severity >= 1.5`, equivalent to the original `-1.5` rule
- Kernel: anisotropic Matérn-5/2
- Fixed kernel: `lx=ly=0.20`, normalized noise `0.08`
- Optimized kernel: marginal likelihood using outer observations only
- Training scope: per-scan fitting; this is not yet a patient-split, globally trained deployment kernel
- Hidden full-raster values: evaluation only, never used for fitting
- Excised ROI: `0`

The optimized median parameters are `lx=0.105`,
`ly=0.136`, and normalized noise
`0.226`.

## Manual-Only Operational Accuracy

| Method | Binary accuracy | Balanced accuracy | Gap recall | Good specificity | Exact 11-class | Localized gap cell |
|---|---:|---:|---:|---:|---:|---:|
| `full_22_line` | 41.8% | 53.1% | 100.0% | 6.1% | 17.7% | 42.3% |
| `outer_in_4mm` | 43.0% | 54.1% | 100.0% | 8.2% | 11.4% | 19.2% |
| `outer_gp_fixed` | 44.3% | 55.1% | 100.0% | 10.2% | 16.5% | 30.8% |
| `outer_gp_optimized` | 41.8% | 51.8% | 93.3% | 10.2% | 19.0% | 38.5% |

## All Valid Labels (Secondary)

This includes accepted pseudo labels and is not independent manual truth.

| Method | Binary accuracy | Balanced accuracy | Gap recall | Good specificity | Exact 11-class | Localized gap cell |
|---|---:|---:|---:|---:|---:|---:|
| `full_22_line` | 48.3% | 62.7% | 100.0% | 25.3% | 31.7% | 51.5% |
| `outer_in_4mm` | 50.8% | 64.5% | 100.0% | 28.9% | 25.0% | 18.2% |
| `outer_gp_fixed` | 53.3% | 66.3% | 100.0% | 32.5% | 34.2% | 42.4% |
| `outer_gp_optimized` | 53.3% | 64.8% | 94.6% | 34.9% | 37.5% | 48.5% |

## Reconstruction Against Hidden Full Raster

| GP | Mean RMSE | Mean MAE | Mean R2 | 68% coverage | 95% coverage | Grid agreement | Median centroid error |
|---|---:|---:|---:|---:|---:|---:|---:|
| Fixed | 0.210 | 0.137 | 0.747 | 49.7% | 70.9% | 69.9% | 1.15 mm |
| Optimized | 0.206 | 0.134 | 0.761 | 78.2% | 92.7% | 76.7% | 0.80 mm |

## Interpretation Boundary

This is still retrospective: hospital scans physically followed the 22-line
zig-zag, and outer-in observations are nearest measured waveform proxies. GP
cannot infer an isolated hidden gap when the route supplies no correlated
evidence nearby. Manual labels are scan-level classes, not registered pixel
masks or exact centroids. Real outer-in acquisition remains necessary before
claiming robot performance or time savings.

## Outputs

- `gp_accuracy_overview.png`: aggregate operational and reconstruction results
- `figures/<date>/<patient>/`: six-panel prediction figures
- `gp_outputs/`: posterior mean, std, probability, observations, and fitted kernel
- `per_scan_gp_results.csv`: per-scan reconstruction and output metrics
- `accuracy_summary.csv`: manual/all-valid accuracy with patient bootstrap CIs
- `paired_method_differences.csv`: paired method differences
- `reconstruction_summary.csv`: hidden-raster reconstruction summary
