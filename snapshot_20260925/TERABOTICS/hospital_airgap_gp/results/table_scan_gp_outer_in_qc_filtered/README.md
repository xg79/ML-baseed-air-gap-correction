# Table-Scan Amplitude/Phase GP and Outer-In Early Stopping

## One-Minute Conclusion

This experiment retains `10` complete scans from `table_scan` and
`table_scan2`; `3` user-confirmed invalid acquisitions are
excluded from both training and evaluation. Raw 1504-sample waveforms are
interpolated first onto a 0.5 mm full-plane grid, then the original-client
amplitude and phase log-RMSE
features are extracted. Kernel optimization is enabled during training.

The primary endpoint is now a continuous centroid comparison, not 11-class
classification. The reference point is the largest-cluster centroid returned
by the original client on the complete interpolated surface. The GP point is
the centroid predicted from the outer-in prefix. Offsets are `GP - original`:
positive `dx` is rightward and positive `dy` is upward in stage coordinates.
This reference is algorithmic, not an independently measured physical truth.

All acquisitions tilt the probe toward image `-Y`. To prevent this known
direction from becoming an `X`/`Y` covariance preference, every training
surface contributes `0/90/180/270-degree` versions and the tuned Matérn-5/2
kernel is constrained to one isotropic length scale (`lx = ly`). Rotations of a
held-out scan never enter its fold. These deterministic rotations enforce
coordinate symmetry; they do not count as new physical acquisitions.

Leakage-free leave-one-scan-out evaluation tunes both kernels on the other
`9` scans before predicting each held-out scan. Under the
balanced policy, tuned GP saves
`40.9%` of the
`166.2 mm` route on average. Among
`8` scans with both centroids, mean signed
offset is `dx=-0.67 mm`,
`dy=-0.69 mm`; median and
90th-percentile offset distance are
`0.77 mm` and
`1.90 mm`.

The fixed balanced baseline saves
`33.4%` with median /
90th-percentile offset of
`0.65 mm` /
`1.55 mm`. At the
complete 4 mm route, tuned versus fixed median centroid offset is
`0.16 mm` versus
`0.16 mm`; mean mask IoU is
`0.940` versus
`0.945`. Tuned amplitude/phase empirical 95%
coverage is `97.6%` /
`97.1%`.

## Exact Tuned Kernel Parameters

The final deployment artifact was tuned on all `10` retained scans.
Coordinates were normalized over the 22 mm field, so physical length scale is
`l_normalized * 22 mm`. Feature targets were standardized per surface;
therefore `signal_std` and `noise_std` are in standardized feature units.

| Feature GP | `lx = ly` normalized | `lx = ly` mm | signal std | noise std | Optimized NLL | NLL / target | Evaluations |
|---|---:|---:|---:|---:|---:|---:|---:|
| amplitude log-RMSE | 0.264054316 | 5.809194949 | 1.659034498 | 0.276816128 | 4843.227112 | 0.538136346 | 56 |
| phase log-RMSE | 0.269393633 | 5.926659936 | 1.120930879 | 0.339519047 | 5351.940710 | 0.594660079 | 80 |

Both use an isotropic Matérn-5/2 kernel with jitter `1e-6`:

```text
r = sqrt((dx/l)^2 + (dy/l)^2)
k(r) = signal_std^2 * (1 + sqrt(5)r + 5r^2/3) * exp(-sqrt(5)r)
```

The fixed comparator uses `l=0.200000000` normalized (`4.400000000 mm`),
`signal_std=1.000000000`, and `noise_std=0.080000000` for both features.
Optimization reduced amplitude NLL from
`17984.085532` to `4843.227112` and phase
NLL from `26152.062132` to `5351.940710`. This is
training-objective improvement, not proof of better localization.

`trained_table_gp_kernel.json` contains these deployable hyperparameters. It
contains no reusable patient weights: a new scan still conditions a new GP
posterior on its own outer-in observations. Online re-optimization is disabled
after offline training.
The comparison figures use leakage-free LOSO tuning: each held-out scan uses
parameters fitted on the other `9` scans. Those fold-specific
values are recorded in `tables/fold_kernel_parameters.csv`; they are not the
same object as the final all-scan artifact above.

## Early-Stop Policies

| Model | Policy | Stops | Mean selected mm | Mean saved | Centroid pairs | Mean dx mm | Mean dy mm | Median distance mm | P90 distance mm |
|---|---|---:|---:|---:|---:|---:|---:|---:|---:|
| fixed | permissive | 8/10 | 60.7 | 63.5% | 8/10 | +0.46 | -1.12 | 1.51 | 3.39 |
| fixed | balanced | 8/10 | 110.7 | 33.4% | 8/10 | -0.57 | -0.39 | 0.65 | 1.55 |
| fixed | conservative | 8/10 | 118.2 | 28.9% | 8/10 | -0.40 | -0.32 | 0.45 | 1.55 |
| tuned | permissive | 8/10 | 60.7 | 63.5% | 8/10 | +0.64 | -2.25 | 1.83 | 4.03 |
| tuned | balanced | 8/10 | 98.2 | 40.9% | 8/10 | -0.67 | -0.69 | 0.77 | 1.90 |
| tuned | conservative | 8/10 | 115.7 | 30.4% | 8/10 | -0.43 | -0.75 | 0.76 | 1.88 |

The three policy names are manually defined stopping-rule settings, not three
different trained models. All listed conditions must hold at a 25 mm
checkpoint; otherwise scanning continues.

| Policy | Meaning | Earliest distance (mm) | Consecutive qualifying checkpoints | Minimum peak probability | Minimum directly observed air-like points | Maximum centroid movement (mm) |
|---|---|---:|---:|---:|---:|---:|
| `permissive` | earliest stop; accepts larger localization risk | 25 | 1 | 0.900 | 3 | 4.0 |
| `balanced` | default time/localization trade-off | 50 | 2 | 0.950 | 5 | 3.0 |
| `conservative` | prioritizes centroid stability over route saving | 75 | 2 | 0.975 | 8 | 2.0 |

An observed air-like point is a route sample satisfying the original-client
rule `amplitude <= -1.5 OR phase <= -1.5`; it is not a GP-filled point. Peak
probability is the maximum combined air probability on the reconstructed 2D
plane. Centroid movement compares consecutive qualifying checkpoints. Because
`permissive` needs only one checkpoint, its configured 4 mm movement tolerance
does not affect its first stop.

### How to Read `figures/early_stop_tradeoff.png`

![Early-stop policy comparison](figures/early_stop_tradeoff.png)

- `fixed` and `tuned` are kernel choices; the three names on the x-axis are
  stopping policies applied to the same GP predictions.
- Left panel, mean route distance saved: higher is faster.
- Middle panel, median centroid offset from the complete-surface original
  client: lower is better.
- Right panel, P90 centroid offset: lower is better and describes the poorer
  end of the observed localization errors.
- `balanced` is the current default trade-off, not a claim of optimality.
  `conservative` waits longer for tighter stability. `permissive` saves most
  distance but has clearly larger tail error in this small dataset.

Signed means can cancel across scans, so median and P90 Euclidean distances are
the primary offset statistics.

## Interpretation Boundary

The original-client reference centroid is reconstructed from the same dense
zig-zag scan; it is not an independently measured physical centroid. The scans
are two acquisition batches from one table experiment, not independent
patients or materials. `table_scan2` 0/4/8 degrees are excluded by the QC
manifest. Early stopping remains a retrospective replay until tested
prospectively on the stage.
Because every measured tilt is toward `-Y`, performance on real `+Y/-X/+X`
gaps remains unverified despite the rotation-invariant kernel.

## Outputs

- `trained_table_gp_kernel.json`: final all-scan tuned kernel artifact
- `tables/fold_kernel_parameters.csv`: leakage-free fold parameters
- `tables/quality_excluded.csv`: user-confirmed invalid acquisitions
- `tables/checkpoint_predictions.csv`: every held-out checkpoint prediction
- `tables/centroid_offsets_by_checkpoint.csv`: GP-original offsets at each checkpoint
- `tables/early_stop_per_scan.csv`: policy outcome per scan
- `tables/centroid_offsets_at_early_stop.csv`: selected continuous offsets
- `figures/`: aggregate and per-scan prediction figures
- `preprocessed_surfaces/`: waveform-first amplitude/phase surfaces, including
  QC-excluded scans for diagnosis only; excluded IDs never enter fitting or evaluation
