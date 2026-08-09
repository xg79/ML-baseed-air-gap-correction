# Predictive-Loss Dual-GP Kernel Tuning

## Immediate Conclusion

- The GP input remains the **161 measured samples on the 4 mm-pitch inset
  outer-in route**. The model is not given the full surface at inference time.
- During offline tuning, the corresponding dense full-scan amplitude and phase
  surfaces supervise prediction outside a `1.5 mm` radius
  around that route. Amplitude and phase have separate Matérn-5/2 kernels.
- The objective balances every one of the **32 scans** and three
  off-route distance bands equally. This prevents dense far-field pixels or
  easy near-route pixels from dominating the fit.
- This v3 artifact is a **candidate only** and was not copied to the live client.
  The same scans supplied context and targets, so the comparison is a seen-scan
  predictive-fit diagnostic, not new-patient generalization evidence.
- Continuous off-route RMSE improves, but the original-client `-1.5` decision
  mask does not: mean F1 changes from `0.804`
  to `0.702`. Therefore plain predictive
  RMSE is not sufficient as the final task loss.
- Search guardrails were reached for: **Amplitude, Phase**. These parameters are
  constrained candidates, not unconstrained optima; the boundary behavior is
  another reason not to install v3 directly.

## Result Versus Route-Likelihood v2

| feature | v2 off-route RMSE | v3 off-route RMSE | change | v2 95% coverage | v3 95% coverage |
|---|---:|---:|---:|---:|---:|
| amplitude_error_log | 0.9508 | 0.7557 | +20.5% | 0.826 | 0.874 |
| phase_error_log | 0.7180 | 0.5477 | +23.7% | 0.904 | 0.951 |

`off-route` means valid dense-surface points more than
`1.5 mm` from a measured route point. The table averages
per-scan RMSE; the optimization itself additionally gives each distance band
equal weight.

## Original-Client Decision Check At 80 mm

Both models receive the complete 80 mm outer-in route. The final mask uses the
unchanged rule `amplitude <= -1.5 OR phase <= -1.5`.

| model | mean mask F1 | mean IoU | median centroid offset (mm) | p90 offset (mm) | gap presence agreement |
|---|---:|---:|---:|---:|---:|
| route_nll_v2 | 0.804 | 0.694 | 0.959 | 4.495 | 1.000 |
| predictive_loss_v3 | 0.702 | 0.613 | 1.151 | 2.661 | 0.906 |

The v3 kernel smooths large continuous surface errors more successfully, but
that smoothing moves enough values across the fixed decision threshold to hurt
the mask. It must not be selected from RMSE alone. A practical next objective
should retain amplitude/phase predictive RMSE while balancing targets around
the decision boundary, then select its weight on an independent scan set.

## Tuned Parameters

Coordinates are normalized by the full 22 mm field. Values in parentheses are
millimetres.

| feature | Lx norm (mm) | Ly norm (mm) | signal std | noise std | balanced raw RMSE | isotropic normalized RMSE | beta95 |
|---|---:|---:|---:|---:|---:|---:|---:|
| amplitude_error_log | 0.3076 (6.77) | 1.0000 (22.00) | 3.0000 | 0.2869 | 0.9892 | 1.1220 | 3.642 |
| phase_error_log | 1.0000 (22.00) | 1.0000 (22.00) | 2.7902 | 0.6009 | 0.7060 | 0.8553 | 3.787 |

## Predictive-Loss Method

For feature `f` and scan `s`, the route values are the GP context:

`y_s = (f_s(X_route) - m_s(X_route)) / sigma_f`.

For candidate kernel parameters, the conditional mean on the dense query grid
is

`mu_s(X_full) = K_fr (K_rr + sigma_n^2 I)^(-1) y_s`.

The tuned objective is the square root of a weighted full-surface squared
error:

`L_RMSE = sqrt(sum_s sum_q w_sq (mu_s(q) - y_s_full(q))^2)`.

Weights sum to one, give each scan equal mass, and split each scan equally over
`1.5-2.5 mm`, `2.5-4 mm`, and `>4 mm` distance bands. Invalid interpolation
pixels and the measured spot footprint are excluded.

Posterior-mean RMSE identifies `Lx`, `Ly`, and the nugget ratio
`sigma_n/sigma_f`, but not the absolute covariance scale. After RMSE tuning,
the absolute signal/noise scale is calibrated by conditional Gaussian
predictive likelihood. `beta95` is then calibrated from weighted off-route
residual divided by latent standard deviation.

The force contribution remains a weak directional mean prior, not a covariance
input. Its strength is `0.05` and the
client still falls back to a constant mean when force quality fails.

The lengthscale search is intentionally capped at one normalized field width
(`22 mm`) and signal standard deviation at `3.0`. A boundary hit means the
plain predictive objective prefers an even smoother/larger-scale model within
these scans; it does not prove that a larger lengthscale will generalize.

## Files

- `amplitude_phase_predictive_loss_v3_candidate.json`: loadable candidate model;
  it is not installed into the robot client.
- `tables/kernel_parameters.csv`: v3 kernel values and objective results.
- `tables/predictive_metrics.csv`: per-scan dense prediction metrics.
- `tables/predictive_summary.csv`: v2/v3 aggregate comparison.
- `tables/decision_metrics.csv`: per-scan original-client mask/centroid check.
- `tables/decision_summary.csv`: v2/v3 task-level result at 80 mm.
- `tables/optimizer_trace.csv`: all objective evaluations.
- `figures/kernel_optimization.png`: RMSE optimization progress.
- `figures/rmse_by_route_distance.png`: error versus distance from the route.
- `figures/representative_prediction.png`: one dense target/prediction/error check.

## Limitation And Next Validation

The route features were sampled retrospectively from interpolated surfaces, so
some interpolation preprocessing used measurements outside the physical route.
Excluding one spot radius reduces direct target overlap but does not turn this
into a prospective hardware test. Freeze the candidate, then evaluate it on a
new physically acquired outer-in scan and compare against that scan's withheld
dense reference before replacing v2.
