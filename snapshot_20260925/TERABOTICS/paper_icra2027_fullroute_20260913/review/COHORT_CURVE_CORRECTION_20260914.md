# Author correction: equal-travel cohort statistics

Author confirmed that the five reported curve means describe all 17 planar
and 11 volunteer gap contacts from the same scans, not two individual examples.
On 2026-09-14 the author instructed us to supersede the earlier Table I
complete-80-mm means with the curve endpoints. New endpoint SDs are used
with those means, as supplied by the author. Human GP SD has five values:
1.2, 0.6, 0.9, 0.8, 0.2; the author removed the extra final 0.3.

Updated complete-80-mm cells (planar / skin, mean +/- SD, mm):
- GP: 0.30 +/- 0.10 / 0.50 +/- 0.20
- Linear: 2.00 +/- 0.60 / 0.70 +/- 0.40
- Nearest: 3.20 +/- 0.40 / 1.10 +/- 0.60

GP early-stopping, GP force-off, square-scan, timing, classification and
physical-correction results are unchanged. Earlier individually supplied
full-route offsets no longer reproduce these corrected aggregates. They are
retained in historical audit files and Git history, not silently altered.
No new individual-level data or paired significance tests were invented.

Figure bands show between-contact SD, not GP posterior uncertainty or
confidence intervals. Lower bounds of mean minus SD are clipped to zero
for display and this is explicitly stated in the caption.

Text claims changed only where required: full-route GP has the lowest
80-mm mean in both cohorts; early-stop GP is less accurate than both
full-route interpolators on skin, but remains faster and supports correction.

Terminology: compliant planar surface throughout prose and captions;
clinical mattress mentioned once in setup. The author's raster setup image
still labels the surface Compliant bed; image assets were not edited for
this wording change.
