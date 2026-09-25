# Table Scan 2 Force-Directional-Prior Replay

## Executive Summary

- Everything added for this experiment is isolated in this directory. No existing client, kernel, result, or video was overwritten.
- All six `table_scan2` force bags were parsed. Following the existing THz quality exclusions, GP replay uses only 12/16/20 degrees; 0/4/8 degrees remain force diagnostics only.
- Each replay uses its own matching force bag in a live-equivalent way: the 12-degree THz scan uses the 12-degree force transient, and likewise for 16 and 20 degrees.
- Absolute force magnitude is not mapped to air-gap severity. Only the normalized force direction is used; magnitude is retained solely for a relative SNR quality gate.
- Both methods use the same amplitude/phase GPs, 4 mm outer-in route, 0.5 mm posterior updates, and unchanged original-client `OR` rule. No severity field is used, and no early stop is executed.
- The improvement is small: force prior reduces the mean route-integrated centroid error by only `0.024 mm` across the three scans and does not reach `uncertainty <= 0.5` earlier. The current result does not support a claim of reduced scan time.
- This is retrospective replay, not robot-safety validation. The shared kernel includes these three `table_scan2` scans, so this comparison is in-sample and is not an independent generalization estimate.

## Force Contact Extraction

The `/force_xyz/original` and `/force_xyz/biased` topics have identical dynamics and differ only by an offset. This experiment reads `biased`, then subtracts a pre-contact baseline, so direction does not depend on the absolute zero.

1. Smooth Fz and select the strongest negative slope as contact onset:

   `t_onset = argmin d(smooth(Fz))/dt`

2. Select the following Fz minimum within 0.6 s as the PID contact overshoot.
3. Compute the baseline median over `0.25...0.05 s` before onset and the settled median over `0.15...0.35 s` after the Fz minimum:

   `Delta F = median(F_settled) - median(F_baseline)`

4. Image coordinates use `+X` right and `+Y` up. The observed transform is:

   `[Delta Fx_image, Delta Fy_image] = [Delta Fx_sensor, -Delta Fy_sensor]`

5. The normalized image XY change is the first-contact direction; the inferred gap direction is its opposite.

| Angle | Delta Fx | Delta Fy | Delta Fz | Inferred gap direction (image) | XY SNR | Replayed |
|---:|---:|---:|---:|---:|---:|:---:|
| 0° | 0.214 | -0.474 | -1.462 | (-0.411, -0.912) | 20.99 | No |
| 4° | 0.037 | -0.317 | -1.048 | (-0.115, -0.993) | 31.74 | No |
| 8° | 0.138 | -0.232 | -1.588 | (-0.511, -0.860) | 30.47 | No |
| 12° | 0.088 | 0.278 | -1.171 | (-0.302, +0.953) | 21.95 | Yes |
| 16° | 0.039 | 0.362 | -1.713 | (-0.107, +0.994) | 9.16 | Yes |
| 20° | 0.045 | 0.067 | -1.655 | (-0.561, +0.828) | 2.07 | Yes, low confidence |

The 12/16/20-degree force directions all point toward image `+Y`, consistent with the dominant air region in the complete original-client THz maps. The 20-degree direction concentration is still 0.971, but its XY SNR is only 2.07. The old candidate adapter used SNR 3; the new supervised live client defaults to SNR 2 so that 20 degrees remains active while visibly reporting its quality. This gate still requires independent validation.

## How Force Enters the GP

### Direction field

For every grid point `q=(x,y)`, its projection onto the inferred unit gap direction `d` is normalized to `[0,1]`. The contact side is 0 and the inferred gap side is 1; this is `r_force(q)`.

### Feature means

Amplitude and phase remain separate GPs. Force changes only their deterministic means:

`m_f(q) = mu_f + alpha * s_f * (r_force(q) - 0.5)`

- `mu_f` is the fixed target mean from the joint ten-scan model.
- `r_force(q)` is computed from the matching current force bag.
- `alpha=1` is the current provisional trust weight and is independent of absolute force magnitude.
- `s_f` converts the unitless direction field into feature units. To avoid leaking each replayed `table_scan2` complete THz surface into its prior, it is fit only from the first seven `table_scan` THz surfaces:
  - amplitude: `s_A = -0.171636`
  - phase: `s_P = -0.772117`

The first seven scans do not supply force priors. They only provide these two fixed offline feature-unit coefficients. Negative slopes mean that the inferred gap side has lower, more air-like original-client features.

The GP conditions on residuals relative to the mean:

`mu_post(q) = m_f(q) + K(q,X)[K(X,X)+sigma_n^2 I]^-1[y-m_f(X)]`

A deterministic force mean does not change the kernel or independently reduce posterior standard deviation. With identical coordinates and kernels, THz-only and force-prior latent standard deviations are exactly equal. Their decision-uncertainty maps can still differ because the posterior intervals move relative to the `-1.5` decision threshold.

## Kernel, Route, and Uncertainty

- Kernel: shared isotropic Matérn-5/2 tuned on seven retained `table_scan` plus three retained `table_scan2` surfaces.
- Amplitude length scale: `5.809 mm`; phase length scale: `5.927 mm`.
- Outer-in pitch: `4 mm`.
- Continuous route length: `166.243 mm`.
- Update spacing: `0.5 mm`, producing `334` posterior states per scan.
- Original-client rule: `amplitude <= -1.5 OR phase <= -1.5`.
- Bounds: `L=mean-beta*std`, `U=mean+beta*std`, with `beta_A=1.824` and `beta_P=2.099`.
- A grid point is uncertain when the two feature intervals do not imply either definite air or definite good under the original OR rule.
- The candidate `uncertain grid fraction <= 0.5` crossing is recorded, but the replay always completes the full route.

## Replay Results

The reference is the original client applied to the complete interpolated surface. It is not ground truth that the robot can necessarily act on.

| Angle | Baseline error AUC (mm) | Force error AUC (mm) | Improvement (mm) | Baseline/force final offset (mm) | Stable `uncertainty<=0.5` baseline/force (mm) |
|---:|---:|---:|---:|---:|---:|
| 12° | 2.641 | 2.626 | +0.015 | 0.045 / 0.054 | 137.0 / 137.0 |
| 16° | 1.853 | 1.830 | +0.023 | 0.291 / 0.291 | 138.5 / 141.5 |
| 20° | 1.091 | 1.057 | +0.034 | 0.528 / 0.517 | 134.5 / 134.5 |

Force prior slightly improves the route-integrated centroid trajectory in all three scans, but by far less than 1 mm. Final centroid improves only at 20 degrees and slightly worsens at 12 degrees. It does not advance the uncertainty threshold and delays it by 3 mm at 16 degrees. This shows that the implementation works but the current prior is weak; it does not establish earlier stopping.

## Dynamic Outputs

`results/replay/videos/` contains full 12/16/20-degree videos:

- left: THz-only constant mean;
- right: force directional mean from the matching bag;
- black: the original-client air/good decision remains uncertain;
- white: the point is either definite air or definite good;
- all 166.243 mm are replayed; videos are not truncated at a candidate threshold.

`traces/*.npz` stores every 0.5 mm state. Decision-state encoding is `0=definite_good`, `1=uncertain`, and `2=definite_air`.

## Next Steps

1. Collect a new session not used for kernel tuning, with synchronized force and THz, multiple gap directions, and good-contact cases.
2. Continue using a unit direction rather than calibrating absolute force to severity. Use baseline-relative SNR only to reject unreliable directions.
3. Select one fixed trust weight on independent training/validation data, for example comparing `alpha=0, 0.25, 0.5, 1.0`. Do not select it separately on each test surface.
4. Record complete THz maps, visible-contact images, and whether the robot correction actually improves contact. Otherwise evaluation is limited to map/centroid reconstruction rather than robot-action accuracy.
5. Do not enable force-based early stopping on hardware until an independent validation succeeds.

## Files and Commands

- `analyze_force_bags.py`: force-bag contact extraction and diagnostics.
- `run_force_prior_replay.py`: complete two-GP baseline/force-prior replay.
- `render_uncertainty_videos.py`: video rendering from saved traces without rerunning the GPs.
- `force_prior.py`: contact extraction, direction field, and non-zero-mean prefix GP helpers.
- `candidate_client/`: isolated live adapter candidate; the current client is unchanged.
- `live_client/`: isolated supervised hardware client with live force subscription, dual-GP uncertainty maps, and a hard full-route guarantee.
- `results/force_diagnostics/`: six force diagnostics plus CSV/JSON.
- `results/replay/`: metrics, plots, videos, and NPZ traces.

```bash
python3 hospital_airgap_gp/force_prior_replay_table_scan2/analyze_force_bags.py
python3 hospital_airgap_gp/force_prior_replay_table_scan2/run_force_prior_replay.py --skip-video
python3 hospital_airgap_gp/force_prior_replay_table_scan2/render_uncertainty_videos.py
```
