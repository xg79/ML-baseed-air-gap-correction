# THz Air-Gap Spatial GP and Continuous-Route Study

[English](README_EN.md) | [中文](README_ZH.md) |
[Standalone GP setup](README_GP_SETUP_EN.md)

## Result At A Glance

- A scan can stop early **without a GP**: convert each newly measured THz
  waveform to an air-gap probability, then stop when the mean of the five
  strongest measured probabilities exceeds a validation-selected threshold.
- In the final synthetic test, GP did **not** reduce route distance beyond this
  direct rule. Direct and GP saved about `74.9%` on the outer-in spiral and
  `69%` on the 12-pass zig-zag, conditional on a gap being present.
- The outer-in spiral finds edge gaps earlier, but finds center gaps later.
  There is no universally best route.
- GP's measurable benefit is lower 2D field-reconstruction RMSE, not earlier
  discovery of an unmeasured gap.
- Nominal 95% GP intervals cover only about `55-76%` of the synthetic field.
  The uncertainty is not calibrated for robot control.

Recommended interpretation:

```text
edge/actionable-gap screening: outer perimeter first is promising
complete coverage or unknown gap location: 12-pass zig-zag is safer
next route to test physically: one outer perimeter, then zig-zag interior
```

The detailed bilingual reports begin with the same conclusions and then cover
the hospital-data GP, continuous-stage routes, synthetic THz physics, direct
non-GP stopping, baselines, limitations, and reproduction commands.
