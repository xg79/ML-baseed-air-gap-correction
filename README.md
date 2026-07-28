# ML-Based Air-Gap Correction for THz Scans

This repository records the development from a small scan-level LSTM pilot to
hospital-data spatial reconstruction, continuous stage routes, and a
physics-based synthetic THz study.

## Latest Result

The latest result is not that a Gaussian Process magically finds an unmeasured
air gap.

- A direct non-GP rule can stop after measured point probabilities become
  strongly gap-like.
- In synthetic positive cases, direct stopping saves `74.9%` of the outer-in
  route and `69.3%` of the 12-pass zig-zag.
- GP saves essentially the same distance: `74.9%` and `68.9%`.
- Outer-in scanning finds edge gaps earlier but delays center gaps.
- GP improves 2D field RMSE, but its nominal 95% uncertainty currently covers
  only about `55-76%` and is not controller-ready.

Current route recommendation:

```text
known edge/actionable-gap prior: outer perimeter first
unknown location/full coverage: 12-pass zig-zag
next physical experiment: outer perimeter followed by zig-zag interior
```

Start with the complete bilingual study:

- [English](hospital_airgap_gp/README_EN.md)
- [中文](hospital_airgap_gp/README_ZH.md)
- [Standalone GP setup](hospital_airgap_gp/README_GP_SETUP_EN.md)
- [Short summary](hospital_airgap_gp/README.md)

## Repository Stages

### 1. Original LSTM pilot

The root `scripts/`, `models/`, and `data/` contain the original 31-scan pilot.
Its best six-class holdout result was `5/6 = 83.3%`, which is too small to
support a deployment claim.

### 2. Hospital fixed-pattern baseline

`hospital_airgap/` contains the earlier manual-label curation, fixed zig-zag
prefix models, and first spatial GP baseline:

- [English](hospital_airgap/README_EN.md)
- [中文](hospital_airgap/README_ZH.md)

### 3. Spatial GP, continuous routes, and synthetic THz

`hospital_airgap_gp/` contains the newest work:

- 127 control/ROI hospital scans with `excised=0`;
- sparse-line GP reconstruction and simple interpolation baselines;
- continuous zig-zag and outer-in route replay using stage distance;
- air-reference-calibrated multilayer THz simulation;
- explicit `quartz -> air gap -> skin` physics;
- frequency-dependent 2D spot averaging;
- dry-skin versus air-gap point modeling;
- direct, nearest, RBF, and GP positive stopping on 160 synthetic scenarios;
- bilingual limitations and next experiments.

Hospital raw data, photographs, calibration files, patient-linked outputs, and
large generated arrays are intentionally excluded.

## Intended Use

This code is an offline research and experiment-design tool. It is not ready to
issue autonomous probe corrections or early good-contact decisions.
