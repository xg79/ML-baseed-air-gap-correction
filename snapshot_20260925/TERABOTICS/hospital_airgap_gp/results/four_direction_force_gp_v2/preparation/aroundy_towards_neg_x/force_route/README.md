# Directional Scan Batch Preparation

## Immediate Conclusion

- No GP kernel was tuned by this run. These are preparation and QC outputs.
- Force topic: `/cartesian_wrench_tool_biased`.
- Expected gap direction: THz `-x` (`+X` right, `+Y` up).
- The controller's recorded contact state agrees with the sustained 1 N rule:
  confirmation minus recorded-state median is `-1.6 ms`
  (maximum absolute difference `8.2 ms`).
- First touch is detected from the first small sustained Fz departure and is
  intentionally earlier than the 1 N gate. Its median offset from the recorded
  state is `-1365.5 ms`. XY direction is measured in
  the 0.02-0.15 s window after this event relative to the immediate pre-touch
  baseline, before robot drift or PID overshoot dominates.
- For the highest two available non-zero tilts, mean alignment with the expected direction
  is `+0.954` with force-Y inversion versus
  `+0.954` without inversion. This is evidence for or against
  the inversion, but physical calibration is still required.
- The current live quality gates accept angles `[2]` and reject
  `[0, 4, 6, 8]`. A correct sign alone is not sufficient for an active
  force prior; XY SNR and direction concentration must also pass.
- For offline force-mean fitting, the known physical-direction gate additionally
  accepts angles `[]`. This label-only gate is not used
  by the live client.
- Future dual-GP inputs contain only the deployment route: full bounds
  `(-11.0, 11.0, -11.0, 11.0)`, route bounds
  `(-7.0, 7.0, -7.0, 7.0)`, 4 mm pitch,
  outermost ring excluded, `161` points at 0.5 mm spacing,
  and `80.0 mm` total distance.

## Contact and Direction Table

Times are relative to the first message on the selected force topic. The 1 N
crossing is searched only after `force_controller_start`; pre-bias force values
must not be used.

| angle | 1 N crossing | recorded settling | first touch | dFy sensor | force gap THz | upper-lower air | surface centroid |
|---:|---:|---:|---:|---:|---:|---:|---:|
| 0 | 4.520 | 4.632 | 2.080 | -0.007 | (+0.99,+0.12) | +0.018 | (-1.43,+0.11) |
| 2 | 3.680 | 3.787 | 2.250 | +0.240 | (-0.32,-0.95) | +0.072 | (-0.63,+0.52) |
| 4 | 3.362 | 3.466 | 2.100 | -0.019 | (-0.97,+0.24) | +0.072 | (+2.04,+0.59) |
| 6 | 3.160 | 3.268 | 2.000 | +0.009 | (-1.00,-0.06) | -0.015 | (-1.36,-1.23) |
| 8 | 3.120 | 3.228 | 2.070 | +0.084 | (-0.91,-0.41) | +0.003 | (-0.97,-0.44) |

## Output Meaning

- `../full_surfaces/`: amplitude/phase surfaces generated separately by
  `plot_table_scan_surfaces.py`.
- `force_contact_comparison.csv/json`: synchronized contact methods, force
  direction, and THz directional checks.
- `force_figures/`: one contact/force/surface diagnostic per angle.
- `route_only_inputs/`: amplitude and phase values only on the inset live route,
  plus raw stage coordinates, THz coordinates, cumulative distance, and the
  unit force-direction profile. These files are inputs for later kernel tuning;
  they are not trained models.
- No severity feature is exported or used for future GP training.

## Training Hold

Do not tune the final amplitude or phase kernel until the other physical tilt
directions are available and manually reviewed. When training starts, tune two
separate kernels on route observations. If force is included as a mean prior,
tune covariance parameters on residuals `feature - force_mean`, not on a
severity map and not on the full 2D surface grid.
