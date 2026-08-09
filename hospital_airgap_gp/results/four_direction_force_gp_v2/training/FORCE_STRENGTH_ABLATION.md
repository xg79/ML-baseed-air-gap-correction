# Force-Prior Strength Ablation

## Conclusion

The client should continue every normal THz scan and use force only as a weak
mean prior. The recommended supervised-test value is
`AIRGAP_FORCE_PRIOR_STRENGTH=0.1`.

| strength | 80 mm mean mask F1 | median centroid offset | uncertain grid |
|---:|---:|---:|---:|
| 0.00 | 0.810 | 1.069 mm | 74.9% |
| 0.10 | 0.797 | 1.013 mm | 74.9% |
| 0.25 | 0.781 | 1.086 mm | 74.9% |
| 0.50 | 0.764 | 1.270 mm | 74.9% |
| 0.75 | 0.755 | 1.426 mm | 74.9% |
| 1.00 | 0.748 | 1.525 mm | 74.9% |

Strength `0.1` retains a non-zero force contribution and gives the best median
centroid offset among the tested values, but it does not beat force-off on mask
F1. A failed SNR/concentration gate must therefore fall back to THz-only while
the full route continues. These are seen-data replays, not independent
generalization results.

Detailed results are in `tables/force_strength_ablation_details.csv` and
`tables/force_strength_ablation_summary.csv`.
