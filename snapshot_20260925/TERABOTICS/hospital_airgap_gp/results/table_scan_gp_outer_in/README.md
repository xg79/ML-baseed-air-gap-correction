# Table-Scan Amplitude/Phase GP and Outer-In Early Stopping

> **Superseded:** this run includes the user-confirmed invalid `table_scan2`
> 0/4/8-degree acquisitions. Use `table_scan_gp_outer_in_qc_filtered` instead.

## One-Minute Conclusion

This experiment uses `13` complete scans from `table_scan` and
`table_scan2`. Raw 1504-sample waveforms are interpolated first onto a 0.5 mm
full-plane grid, then the original-client amplitude and phase log-RMSE
features are extracted. Kernel optimization is enabled during training.

All acquisitions tilt the probe toward image `-Y`. To prevent this known
direction from becoming an `X`/`Y` covariance preference, every training
surface contributes `0/90/180/270-degree` versions and the tuned Matérn-5/2
kernel is constrained to one isotropic length scale (`lx = ly`). Rotations of a
held-out scan never enter its fold. These deterministic rotations enforce
coordinate symmetry; they do not count as new physical acquisitions.

Leakage-free leave-one-scan-out evaluation tunes both kernels on the other 12
scans before predicting each held-out scan. With the primary balanced early
stop policy, the tuned model stops on
`69.2%` of scans, saves
`27.6%` of the
`166.2 mm` outer-in route on average, and has binary/exact-label
accuracy of
`13/13 (100.0%; 95% Wilson CI 77.2%-100.0%)` /
`10/13 (76.9%; 95% Wilson CI 49.7%-91.8%)`.
The fixed-kernel
baseline saves `28.3%`
with `13/13` /
`11/13` accuracy.

Kernel tuning therefore did **not** improve reconstruction or early-stop label
accuracy on these scans. Its clear benefit is uncertainty calibration: at the
full route, tuned amplitude/phase empirical 95% coverage is
`97.7%` /
`97.1%`, versus
`85.0%` /
`82.5%` for the fixed kernel.
For a prospective test specifically of the learned GP, tuned-conservative is
the safest tuned policy: it saves
`19.5%`
on average with
`11/13`
exact labels and no wrong-location early stop. However, fixed-conservative is
Pareto-superior on this retrospective set: the same exact-label count and no
wrong-location early stop while saving
`24.1%`.
The tuned GP has therefore not yet justified replacing the fixed kernel.

At the complete 4 mm route, tuned versus fixed mean mask IoU is
`0.817` versus
`0.843`, and exact-label accuracy is
`84.6%` versus
`84.6%`.

## Final All-Scan Kernel Artifact

| Feature | l normalized | l mm | signal std | noise std | Train NLL gain/value |
|---|---:|---:|---:|---:|---:|
| amplitude log-RMSE | 0.1334 | 2.93 | 1.082 | 0.261 | 2.143 |
| phase log-RMSE | 0.1913 | 4.21 | 0.966 | 0.332 | 2.273 |

`trained_table_gp_kernel.json` contains these deployable hyperparameters. It
contains no reusable patient weights: a new scan still conditions a new GP
posterior on its own outer-in observations. Online re-optimization is disabled
after offline training.
The NLL column is normalized per target value and is a training-objective gain;
the LOSO route metrics, not training NLL, measure generalization here.

## Early-Stop Policies

| Model | Policy | Stops | Mean selected mm | Mean saved | Binary correct | Exact label | Wrong-location early stops |
|---|---|---:|---:|---:|---:|---:|---:|
| fixed | permissive | 10/13 | 73.0 | 56.1% | 13/13 | 9/13 | 3 |
| fixed | balanced | 10/13 | 119.1 | 28.3% | 13/13 | 11/13 | 1 |
| fixed | conservative | 9/13 | 126.2 | 24.1% | 13/13 | 11/13 | 0 |
| tuned | permissive | 10/13 | 78.7 | 52.6% | 13/13 | 9/13 | 3 |
| tuned | balanced | 9/13 | 120.4 | 27.6% | 13/13 | 10/13 | 1 |
| tuned | conservative | 9/13 | 133.8 | 19.5% | 13/13 | 11/13 | 0 |

The balanced policy starts at 50 mm and requires two consecutive stable labels,
centroid movement <= 3 mm, peak air probability >= 0.95, and at least five
directly observed air-like route points.

Full-reference label distribution: `global_gap=9, good_contact=2, middle_center_gap=2`. “Wrong-location
early stop” means an early prediction correctly detects a gap but selects the
wrong 3x3/global location; it was previously hidden by a false-positive-only
definition.

## Interpretation Boundary

The full-plane reference is reconstructed from the same dense zig-zag scan; it
is not an independently measured pixel mask. The 13 scans are two acquisition
batches from one table experiment, not independent patients or materials.
The `table_scan2` 0-degree acquisition is strongly air-like, so table angle is
metadata rather than a reliable ground-truth label. Early stopping remains a
retrospective route replay until tested prospectively on the stage.
Because every measured tilt is toward `-Y`, performance on real `+Y/-X/+X`
gaps remains unverified despite the rotation-invariant kernel.

## Outputs

- `trained_table_gp_kernel.json`: final all-scan tuned kernel artifact
- `tables/fold_kernel_parameters.csv`: leakage-free fold parameters
- `tables/checkpoint_predictions.csv`: every held-out checkpoint prediction
- `tables/early_stop_per_scan.csv`: policy outcome per scan
- `figures/`: aggregate and per-scan prediction figures
- `preprocessed_surfaces/`: waveform-first amplitude/phase surfaces
