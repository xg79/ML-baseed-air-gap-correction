# Directional Scan Batch Preparation

## Immediate Conclusion

- No GP kernel was tuned by this run. These are preparation and QC outputs.
- Force topic: `/cartesian_wrench_tool_biased`.
- Expected gap direction: THz `+y` (`+X` right, `+Y` up).
- The controller's recorded contact state agrees with the sustained 1 N rule:
  confirmation minus recorded-state median is `-9.0 ms`
  (maximum absolute difference `22.1 ms`).
- First touch is detected from the first small sustained Fz departure and is
  intentionally earlier than the 1 N gate. Its median offset from the recorded
  state is `-1244.7 ms`. XY direction is measured in
  the 0.10-0.35 s window after this event, before the PID overshoot.
- For the strongest tilts (>=14 deg), mean alignment with the expected direction
  is `+0.813` with force-Y inversion versus
  `-0.813` without inversion. This is evidence for or against
  the inversion, but physical calibration is still required.
- The current live quality gates accept angles `[2, 4, 6, 8, 10, 14]` and reject
  `[0, 18]`. A correct sign alone is not sufficient for an active
  force prior; XY SNR and direction concentration must also pass.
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
| 0 | 4.700 | 4.822 | 2.190 | +0.083 | (-0.24,+0.97) | -0.023 | (-1.38,-0.09) |
| 2 | 2.890 | 3.011 | 1.870 | +0.305 | (+0.16,+0.99) | -0.412 | (-0.92,-2.52) |
| 4 | 3.192 | 3.307 | 2.100 | +0.202 | (-0.15,+0.99) | +0.060 | (-2.98,+0.97) |
| 6 | 4.220 | 4.329 | 2.398 | +0.101 | (+0.15,+0.99) | -0.386 | (-0.07,-2.98) |
| 8 | 2.838 | 2.954 | 2.120 | +0.150 | (+0.47,+0.88) | +0.016 | (+3.38,+0.81) |
| 10 | 3.390 | 3.502 | 2.220 | +0.098 | (+0.65,+0.76) | +0.100 | (-0.59,+0.82) |
| 14 | 3.380 | 3.496 | 2.090 | +0.123 | (+0.40,+0.92) | +0.534 | (-1.05,+3.23) |
| 18 | 3.190 | 3.304 | 2.150 | +0.068 | (+0.70,+0.71) | +0.258 | (-0.95,+1.48) |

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
