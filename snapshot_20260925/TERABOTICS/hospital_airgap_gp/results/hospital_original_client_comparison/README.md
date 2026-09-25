# Hospital Severity and Original-Client Comparison

## Summary

- Full control/ROI scans plotted: `140`
- Point-only or unusable control/ROI records skipped: `11`
- Excised ROI scans included: `0`
- Manually labelled scans: `83`
- Accepted pseudo-labelled scans: `44`
- Unresolved full scans shown for inspection: `13`
- Shared air reference: `/home/xg/Documents/TERABOTICS/21.03.26/T076/calibration_1774087768.npz` (array `ref`)
- Original client base threshold: `-1.5`

Every full scan has one three-panel figure containing the continuous severity
map, the measured second-pulse peak-to-peak amplitude, and the air/no-air map
plus largest-cluster centroid produced by the original client rule.

No GP, interpolation, or fitted kernel is used in these figures. Every plotted
point comes from a measured hospital waveform. This is the deterministic
baseline against which a trained GP should be evaluated.

## Method

For each measured waveform, the first and second temporal halves are Fourier
transformed. The sample transfer ratio is divided by the corresponding ratio
from the shared T076 calibration reference over `0.1 < f < 1.0 THz`:

```text
M_sample(f) = FFT(sample_second) / FFT(sample_first)
M_ref(f)    = FFT(ref_second) / FFT(ref_first)
Z(f)        = M_sample(f) / M_ref(f)

e_amp   = log(sqrt(mean((abs(Z) - 1)^2)))
e_phase = log(sqrt(mean(angle(Z)^2)))
severity = max(-e_amp, -e_phase)
```

The original code calls a point air-like unless **both** `e_amp` and
`e_phase` are greater than `-1.5`. This is equivalent to
`severity >= 1.5`. Air-like points are clustered with the
original DBSCAN settings (`eps = 3 x median consecutive coordinate spacing`,
`min_samples = 2`), and the output is the centroid of the largest cluster.

The p2p map is independent of the reference:

```text
p2p = max(sample_second) - min(sample_second)
```

## Plot Scales

- Severity colour range: `0` to `4`
- Shared p2p colour range (1st-99th percentile): `0.0195136` to
  `3.65034` raw waveform units

Using shared colour limits makes patient-to-patient visual comparison valid.
Values outside the p2p percentile range are colour-clipped but remain unchanged
in the saved NPZ arrays and CSV statistics.

## Label Limitation

The dashed overlay and title show the accepted scan-level label. These labels
are not registered pixel-level air-gap masks. In particular, they cannot prove
that each severity pixel is spatially correct. Rows marked `pseudo_ok` are also
not independent manual ground truth. This output is therefore a diagnostic
comparison to use before fitting and validating GP kernel hyperparameters.

## Outputs

- `figures/<date>/<patient>/`: one three-panel PNG per full control/ROI scan
- `maps/`: computed severity, p2p, original flags, cluster, and centroid arrays
- `comparison_summary.csv`: one metrics row per plotted scan
- `skipped_scans.csv`: records that could not be plotted and the reason
- `run_metadata.json`: reference, thresholds, counts, and global plot scales

## Reproduce

```bash
python hospital_airgap_gp/scripts/plot_hospital_original_client_comparison.py
python -m unittest discover -s hospital_airgap_gp/tests \
  -p 'test_original_client_comparison.py' -v
```
