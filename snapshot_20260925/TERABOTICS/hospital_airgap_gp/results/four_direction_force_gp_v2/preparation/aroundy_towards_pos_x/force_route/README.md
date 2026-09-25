# Directional Scan Batch Preparation

## Immediate Conclusion

- No GP kernel was tuned by this run. These are preparation and QC outputs.
- Force topic: `/cartesian_wrench_tool_biased`.
- Expected gap direction: THz `+x` (`+X` right, `+Y` up).
- The controller's recorded contact state agrees with the sustained 1 N rule:
  confirmation minus recorded-state median is `-9.0 ms`
  (maximum absolute difference `15.5 ms`).
- First touch is detected from the first small sustained Fz departure and is
  intentionally earlier than the 1 N gate. Its median offset from the recorded
  state is `-2133.6 ms`. XY direction is measured in
  the 0.02-0.15 s window after this event relative to the immediate pre-touch
  baseline, before robot drift or PID overshoot dominates.
- For the highest two available non-zero tilts, mean alignment with the expected direction
  is `+0.857` with force-Y inversion versus
  `+0.857` without inversion. This is evidence for or against
  the inversion, but physical calibration is still required.
- The current live quality gates accept angles `[0, 2, 4, 6, 10, 12, 14, 16]` and reject
  `[8, 18, 20]`. A correct sign alone is not sufficient for an active
  force prior; XY SNR and direction concentration must also pass.
- For offline force-mean fitting, the known physical-direction gate additionally
  accepts angles `[10, 12, 14, 16]`. This label-only gate is not used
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
| 0 | 4.551 | 4.670 | 2.071 | -0.132 | (+0.09,+1.00) | +0.000 | (-1.43,+0.01) |
| 2 | 3.281 | 3.395 | 2.251 | +0.151 | (-0.29,-0.96) | -0.025 | (-1.33,-0.15) |
| 4 | 3.540 | 3.650 | 2.230 | +0.185 | (-0.30,-0.95) | -0.008 | (+1.31,-0.32) |
| 6 | 4.749 | 4.869 | 2.499 | +0.131 | (-0.65,-0.76) | -0.001 | (+0.96,+0.06) |
| 8 | 4.349 | 4.458 | 2.279 | +0.064 | (+0.84,-0.54) | -0.003 | (+0.75,-0.18) |
| 10 | 4.170 | 4.286 | 2.220 | +0.093 | (+0.76,-0.65) | +0.010 | (+2.57,+0.14) |
| 12 | 4.251 | 4.364 | 2.230 | +0.099 | (+0.92,-0.39) | +0.003 | (+2.06,-0.02) |
| 14 | 4.191 | 4.295 | 2.330 | +0.135 | (+0.84,-0.55) | +0.050 | (+0.65,+0.22) |
| 16 | 4.680 | 4.789 | 2.190 | -0.112 | (+0.87,+0.49) | +0.002 | (-0.96,+0.02) |
| 18 | 4.090 | 4.209 | 2.030 | +0.083 | (+0.90,-0.43) | +0.005 | (-0.96,+0.03) |
| 20 | 4.070 | 4.175 | 2.090 | +0.059 | (+0.81,-0.58) | +0.009 | (-0.98,+0.05) |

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
