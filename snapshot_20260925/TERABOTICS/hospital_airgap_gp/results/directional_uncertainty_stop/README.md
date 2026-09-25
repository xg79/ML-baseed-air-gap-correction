# Amplitude/Phase GP Uncertainty Replay

## Conclusion First

This corrected experiment uses **two GPs only**: one for
`amplitude_error_log` and one for `phase_error_log`. It does not build or fit a
severity field. The posterior means are classified with the unchanged original
client rule:

```text
air_gap = (amplitude_error_log <= -1.5) OR
          (phase_error_log <= -1.5)
```

All `10` retained scans were replayed in `-Y/-X/+Y/+X`, for
`40` correlated cases. Only `-Y` was physically measured; the
other directions are deterministic surface rotations and are not independent
physical data. Each case is updated every `0.5 mm`, producing
about `333` posterior updates and one full-route uncertainty-map
video. The videos do not execute early stopping.

The feature-specific latent bounds are:

```text
A_L = mean_A - beta_A * latent_std_A
A_U = mean_A + beta_A * latent_std_A
P_L = mean_P - beta_P * latent_std_P
P_U = mean_P + beta_P * latent_std_P
```

with `beta_A=1.824` and `beta_P=2.099`, calibrated to
`95.0%` pointwise held-out coverage using only physical
`-Y` LOSO residuals. Each fold also fixes the feature mean and scale from its
nine training surfaces. It never estimates uncertainty scale from the current
prefix, which would be falsely narrow before signal variation is observed.
Decision states are computed directly from the original OR rule:

```text
definitely air  = (A_U <= T) OR (P_U <= T)
definitely good = (A_L >  T) AND (P_L >  T)
uncertain       = NOT(definitely air OR definitely good)
```

The stopping score is the fraction of the 2D grid marked `uncertain`. A
retrospective candidate threshold is `0.5`. At its first crossing,
the replay saves `23.5%` of route on average, gives gap/no-gap agreement
`1.000`, median centroid offset `0.21 mm`, and pooled P90
offset `0.49 mm` relative to the original-client result on the complete
surface. The threshold was selected only when every synthetic direction met
the binary and P90 target (`1.5 mm`). It is a candidate for a
prospective test, not a robot-safety threshold.

| Synthetic direction | Mean route saved | Binary agreement | Median offset (mm) | P90 offset (mm) |
|---|---:|---:|---:|---:|
| -Y | 22.2% | 1.000 | 0.22 | 0.38 |
| -X | 24.9% | 1.000 | 0.22 | 0.59 |
| +Y | 23.1% | 1.000 | 0.35 | 0.47 |
| +X | 23.7% | 1.000 | 0.20 | 0.31 |

## Runtime

Across all posterior updates, mean compute time was
`84.1 ms/update` and P95 was
`140.5 ms/update` on this workstation,
excluding video encoding. This supports per-sample offline replay; deployment
latency must be measured again on the robot computer.

## Interpretation and Limits

The black pixels in each video are decision-uncertain; white pixels are already
certain as either air or good contact. `uncertainty_fraction` is therefore a
direct observable curve for selecting a time/accuracy operating point. The
reference here is the original client applied to the complete interpolated
amplitude/phase surface. It is not physical correction success or manually
verified robot-action ground truth.

`final_deployment_gp_parameters.json` separately contains kernels and fixed
feature scaling trained on all 10 retained scans. It is intended for a new
11th scan. Replaying one of the same 10 scans with that artifact would be an
in-sample reconstruction, not an independent accuracy measurement.

## Outputs

- `videos/*.mp4`: `40` full-route uncertainty-only replays
- `uncertainty_traces/*.npz`: every binary uncertainty map and distance
- `tables/checkpoint_uncertainty.csv`: every `0.5 mm` update
- `tables/threshold_sweep.csv`: candidate threshold trade-off
- `figures/uncertainty_curves.png`: all 40 uncertainty trajectories
- `figures/threshold_tradeoff.png`: route saving, binary agreement, and offset
- `final_deployment_gp_parameters.json`: all-10 parameters for a future new scan
