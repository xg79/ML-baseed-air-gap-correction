# Four-Direction Force-Prior Dual-GP Training

## Immediate Conclusion

- Two separate anisotropic Matérn-5/2 kernels were tuned successfully on all
  **32 scans** (aroundx_towards_neg_y=8, aroundx_towards_pos_y=8, aroundy_towards_neg_x=5, aroundy_towards_pos_x=11). Amplitude and phase are modeled
  directly; no severity map is a GP input.
- Every kernel likelihood used only the **161 samples on the inset outer-in
  route** (`4 mm` pitch, `[-7,7] mm`, `80 mm` total). Full 2D surfaces were used
  only as replay references.
- Force is a learned directional **mean prior**, not a kernel input. Of the
  32 force traces, 20 passed deployable SNR/concentration
  gates and were used to fit the deployable slope. Of those, 11
  also agreed with the known experimental direction and are reported as a
  diagnostic subset only. 5 damaged bag indexes were read
  through a non-destructive sequential fallback.
- The exported model is ready for supervised hardware replay, but autonomous
  stopping remains disabled. All validation below reuses scans seen during
  hyperparameter fitting, so it is an optimistic reconstruction check rather
  than evidence for performance on a new patient/contact.
- The force mean did **not** improve this seen-data ablation. At `80 mm`, the
  same-kernel THz-only replay reached mean F1 `0.810`
  and median centroid offset `1.069 mm`,
  versus F1 `0.797` and offset
  `1.013 mm` with runtime force.
  Therefore v2 is an A/B-test candidate, not a justified default replacement.

## Tuned Parameters

Normalized lengthscales use the full `22 mm x 22 mm` prediction domain.

| feature | Lx norm (mm) | Ly norm (mm) | signal std | noise std | target mean | target std | force slope | beta |
|---|---:|---:|---:|---:|---:|---:|---:|---:|
| amplitude_error_log | 0.0917 (2.02) | 0.0695 (1.53) | 0.7757 | 0.0100 | -1.5047 | 0.9103 | -0.8302 | 2.863 |
| phase_error_log | 0.1261 (2.77) | 0.0997 (2.19) | 0.7757 | 0.0582 | -1.4763 | 0.9085 | -0.8115 | 2.249 |

The force prior is

`m_f(q) = mu_f + s_force * b_f * (r_force(q) - 0.5)`,

where `r_force` is a 0-to-1 directional ramp toward the force-estimated gap
side and `s_force=0.1` is the deployed attenuation. The GP kernel is fitted to
`(feature - m_f) / target_std`. At runtime a
failed force-quality check falls back to the constant mean `mu_f`.

## Seen-Data Replay

The reference is the original-client rule applied to the interpolated full
surface: `amplitude <= -1.5 OR phase <= -1.5`.

`thz_only` disables the directional mean, `runtime_force` uses only live
SNR/concentration gates, and `aligned_force` is a label-assisted diagnostic
that cannot be reproduced on an unknown deployment scan.

| distance (mm) | mean mask F1 | mean IoU | median centroid offset (mm) | uncertain grid | certainly wrong grid |
|---:|---:|---:|---:|---:|---:|
| 20 | 0.570 | 0.464 | 3.318 | 94.1% | 0.0% |
| 40 | 0.662 | 0.556 | 1.288 | 89.1% | 0.0% |
| 60 | 0.737 | 0.627 | 1.086 | 83.2% | 0.0% |
| 80 | 0.797 | 0.687 | 1.013 | 74.9% | 0.0% |

The provisional monitor policy is `uncertain_fraction <= 0.10`
after at least `40 mm`. In this seen-data
replay it selects a mean distance of `80.0 mm`
and saves `0.0 mm`; this threshold is
monitor-only and must be independently validated before it can stop the stage.

## Coordinate and Force Calibration

- THz view: `+X` right, `+Y` up.
- Robot/force frame to THz: `(x_thz, y_thz) = (x_robot, -y_robot)`.
- Contact direction uses the local XY baseline `[-0.25,-0.05] s` and response
  `[+0.02,+0.15] s` around first touch. No additional gap-direction sign flip is
  applied.
- Known directory directions are used only for offline force calibration. A
  deployed scan has no such label, so occasional wrong force directions remain
  a hardware risk and are included in the `runtime_force` replay.

## Outputs

- `amplitude_phase_force_prior_v2.json`: deployable fixed parameter artifact.
- `tables/kernel_parameters.csv`: tuned covariance parameters.
- `tables/force_mean_parameters.csv`: learned force means/slopes.
- `tables/replay_metrics.csv`: per-scan, per-distance, per-mode replay results.
- `tables/replay_summary.csv`: aggregate route progress results.
- `tables/replay_by_direction.csv`: separate `+X/-X/+Y/-Y` summaries.
- `tables/monitor_threshold_tradeoff.csv`: provisional uncertainty policies.
- `figures/kernel_optimization.png`: objective evaluations and best-so-far NLL.
- `figures/force_prior_fit.png`: compact force-mean fit check.
- `figures/representative_seen_replays.png`: five selected replay examples.
