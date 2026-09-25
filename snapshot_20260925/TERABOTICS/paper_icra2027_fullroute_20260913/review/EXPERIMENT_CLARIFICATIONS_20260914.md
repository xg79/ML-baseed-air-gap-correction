# Experimental description revision

Base: Overleaf 6fd2b51. Only sections/05_experiments.tex edited.

- Added level, compliant surface rationale and deliberate tilt in planar trials.
- Volunteer initial poses come from the RGB-D camera, with no added manual tilt;
  deliberately challenging anatomical sites retained.
- GP stopping comparison varies stopping only; separate force-off comparison retains early stopping.
- Square scan uses measured samples only, no GP or interpolation; centroid is the arithmetic mean of the largest measured gap group.
- GP prediction uncertainty supports stopping alongside stability.
- Moved compliance explanation next to the empirical 5% acceptance criterion.
- Timing provenance: on 2026-09-14 the author explicitly confirmed that the reported times are measured values. This revision describes them accordingly; no new timings were invented and raw timing logs were not independently reprocessed. Earlier working calculations used 33 s / 52 mm.

Outside requested scope, left unchanged:
- root.tex currently contains author names, affiliations and emails; not anonymous.
- Introduction final paragraph has unescaped percentages, which comment out part of the sentence in TeX.

Length suggestions only, not implemented:
- Combine the training-surface photo with setup imagery if readable; two setup presentations consume substantial space.
- Consider single-column equal-travel examples and reduce whitespace in existing figures, keeping plot text readable.
- Avoid restating table numbers in results and conclusion; preserve actual metrics in the table.
- Setup caption repeats computer roles and Flask already covered in the prose.
- Protect GP training, stopping and correction definitions, and retain the newly clarified comparison protocol.
