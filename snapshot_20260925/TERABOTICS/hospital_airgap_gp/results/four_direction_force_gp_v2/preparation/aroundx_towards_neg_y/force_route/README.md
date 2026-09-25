# Directional Scan Batch Preparation

## Immediate Conclusion

- No GP kernel was tuned by this run. These are preparation and QC outputs.
- Force topic: `/cartesian_wrench_tool_biased`.
- Expected gap direction: THz `-y` (`+X` right, `+Y` up).
- The controller's recorded contact state agrees with the sustained 1 N rule:
  confirmation minus recorded-state median is `-2.8 ms`
  (maximum absolute difference `88.5 ms`).
- First touch is detected from the first small sustained Fz departure and is
  intentionally earlier than the 1 N gate. Its median offset from the recorded
  state is `-1924.7 ms`. XY direction is measured in
  the 0.02-0.15 s window after this event relative to the immediate pre-touch
  baseline, before robot drift or PID overshoot dominates.
- For the highest two available non-zero tilts, mean alignment with the expected direction
  is `+0.972` with force-Y inversion versus
  `-0.972` without inversion. This is evidence for or against
  the inversion, but physical calibration is still required.
- The current live quality gates accept angles `[2, 4, 8, 12, 14]` and reject
  `[0, 6, 10]`. A correct sign alone is not sufficient for an active
  force prior; XY SNR and direction concentration must also pass.
- For offline force-mean fitting, the known physical-direction gate additionally
  accepts angles `[2, 4, 8, 12, 14]`. This label-only gate is not used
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
| 0 | 4.609 | 4.675 | 2.250 | -0.015 | (+0.97,+0.23) | +0.005 | (-1.43,+0.09) |
| 2 | 4.150 | 4.161 | 2.290 | +0.207 | (-0.42,-0.91) | -0.041 | (-1.42,-0.25) |
| 4 | 3.740 | 3.850 | 2.270 | +0.179 | (-0.28,-0.96) | +0.088 | (-0.12,-0.12) |
| 6 | 4.071 | 4.182 | 2.361 | +0.108 | (-0.53,-0.85) | -0.139 | (-0.87,-0.95) |
| 8 | 3.740 | 3.853 | 2.220 | +0.174 | (-0.18,-0.98) | -0.183 | (-1.00,-1.18) |
| 10 | 3.949 | 4.069 | 2.090 | +0.063 | (+0.25,-0.97) | -0.641 | (-1.28,-3.94) |
| 12 | 4.009 | 4.114 | 2.041 | +0.098 | (+0.25,-0.97) | -0.524 | (-1.07,-3.23) |
| 14 | 3.970 | 4.084 | 1.930 | +0.133 | (+0.21,-0.98) | -0.349 | (-0.79,-2.07) |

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
