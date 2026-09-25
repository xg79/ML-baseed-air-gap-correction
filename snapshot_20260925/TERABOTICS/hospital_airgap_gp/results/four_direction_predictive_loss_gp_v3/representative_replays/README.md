# Predictive-Loss v3 Representative Replays

## Immediate Conclusion

Five seen-scan cases were replayed with the latest predictive-loss amplitude
and phase kernels. Every replay conditions only on the acquired outer-in route
prefix and updates at `20/40/60/80 mm`; the dense surface is used only as the
retrospective original-client reference. No early stopping is executed.

The three clear directional cases are reconstructed reasonably by the end of
the route. The small `+Y 4 deg` and challenging `-X 8 deg` cases expose the
failure mode already identified in the aggregate experiment: smooth
amplitude/phase RMSE can improve while the fixed `-1.5` mask misses a small
threshold-level gap. These plots are diagnostics, not independent validation,
because all five scans contributed to kernel tuning.

## Final 80 mm Results

| case | direction | angle | force prior | mask F1 | centroid offset (mm) | covered uncertainty | client output |
|---|---|---:|---|---:|---:|---:|---|
| small_gap_boundary_pos_y_04deg | +Y | 4 | active | 0.000 | n/a | 3.0% | good |
| strong_gap_pos_y_18deg | +Y | 18 | active | 0.920 | 0.65 | 28.2% | gap |
| strong_gap_neg_y_14deg | -Y | 14 | active | 0.898 | 0.88 | 30.2% | gap |
| moderate_gap_pos_x_10deg | +X | 10 | active | 0.912 | 0.47 | 61.5% | gap |
| challenging_gap_neg_x_08deg | -X | 8 | fallback | 0.000 | n/a | 56.4% | good |

## How To Read Each Figure

- Column 1 is the complete dense reference and original-client mask.
- Columns 2-5 show the GP after `20`, `40`, `60`, and `80 mm` of the same
  continuous outer-in route.
- Amplitude/phase panels: white dashed contour is the dense reference
  `-1.5` boundary; red contour is the GP-mean boundary.
- Decision panel: blue is definitely good, orange definitely air, and black
  uncertain according to `mean +/- beta*latent_std` for both GPs.
- Cyan `+` is the dense-reference centroid. Red `x` is emitted only when the
  current client gates report a gap; otherwise the panel says `Client=good`.
- `covered U` is uncertainty only inside the 1.5 mm spot footprint of the
  route acquired so far. It is monitor-only and never stops this replay.

## Outputs

- `figures/*_replay.png`: one four-checkpoint analysis per selected scan.
- `figures/representative_replay_summary.png`: F1, centroid offset, and covered
  uncertainty versus route distance.
- `tables/representative_replay_metrics.csv`: numerical values for every case
  and checkpoint.
