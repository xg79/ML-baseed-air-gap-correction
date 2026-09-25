# Predictive-Loss v3 Hospital Replay

## Immediate conclusion

The compliant-bed v3 artifact was frozen and replayed on `133` unique
hospital control/ROI rasters from `71` coded acquisition
groups.  No hospital scan was used to fit a kernel,
feature scale, uncertainty multiplier, decision threshold, or gate.  The
historical data physically followed a 22-line zig-zag, so this is a
retrospective outer-in route-proxy stress test, not prospective clinical
validation.

On the `79` manual-only scans, the operational v3 decision had
binary accuracy `54.4%`, gap recall
`83.3%`, and good-contact specificity
`36.7%`.  The dense threshold detector on the
same subset had `41.8%` accuracy,
`100.0%` recall, and
`6.1%` specificity.  The secondary
all-valid-label v3 accuracy was `68.3%` on
`120` scans; this subset includes accepted pseudo-labels.

Across all `133` replays, mean off-route normalized RMSE was
`0.744` for amplitude
and `0.518` for phase.
Mean off-route threshold-mask F1 was
`0.475`.  These numbers measure domain
transfer from the compliant-bed model to complex skin data; they are not
comparable to a hospital-trained model because none was fitted here.

## Evaluation boundary

- Frozen artifact: `/home/xg/Documents/TERABOTICS/hospital_airgap_gp/results/four_direction_predictive_loss_gp_v3/amplitude_phase_predictive_loss_v3_candidate.json`
- Hospital inputs: deduplicated 22-line `control` and `ROI` rasters only;
  excised tissue is excluded.
- Route: each full scan field is inset by 4 mm, then sampled along the frozen
  4 mm-pitch outer-in spiral at 0.5 mm spacing (nominally 80 mm / 161 points).
- Route samples are nearest measured waveform proxies within the 1.5 mm THz
  spot radius.  Full-raster values farther than 1.5 mm from every GP input are
  held out for reconstruction metrics.
- THz-only fallback is used because synchronized force transients do not exist
  for these historical scans.
- Manual labels were assigned with the stored THz review maps plus endoscope
  and external-camera photographs.  They are scan-level 11-class labels, not
  registered pixel masks or exact centroids.
- The common T076 air reference and the original `-1.5` amplitude/phase rule
  are retained exactly as in the preceding hospital review pipeline.

## Representative cases

- `correct good`: `25.01.25__T016__ROI`
- `correct gap`: `21.02.26__T069__ROI_1771665316`
- `false positive`: `14.06.25__T038__control`
- `false negative`: `01.03.25__T023__control`

## Outputs

- `per_scan_results.csv`: every reconstruction, uncertainty, route, and
  classification value.
- `classification_summary.csv`: manual-only and all-valid point estimates with
  patient-bootstrap 95% intervals.
- `paired_differences.csv`: v3 minus dense-threshold paired bootstrap results.
- `reconstruction_summary.json`: aggregate continuous-field and mask metrics.
- `hospital_v3_summary.png`: compact aggregate diagnostic.
- `representative_cases.png`: selected success/failure maps for inspection.
- `run_metadata.json`: frozen inputs and limitations.
