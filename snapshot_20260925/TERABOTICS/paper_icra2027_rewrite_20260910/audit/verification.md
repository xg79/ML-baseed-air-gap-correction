# Delivery verification — 2026-09-10

- Compiled `manuscript/root.tex` with Tectonic 0.16.8: 7 letter-size pages.
- Rendered and inspected all pages across the final layout passes, including the new data figures.
- No overfull boxes, undefined citations, undefined cross-references, or font-substitution warnings in the final LaTeX log.
- Two underfull vertical-box notices remain; no blank page was produced.
- The compiler warns that the reused setup-panel PDF is version 1.7 while output defaults to 1.5. The included panel rendered correctly in both builds.
- Independently extracted the ZIP into a fresh temporary directory and compiled it successfully without the surrounding workspace or audit data.
- ZIP contains exactly 18 manuscript dependency files; archive integrity test passed.
- Paper text contains no hospital-data validation, markerless contribution, CoTracker, internal v3 label, or unresolved TODO.
- Quantitative bed correction figure includes all four executed contacts from the bounded-controller cohort, not the three earlier proportional-controller contacts.
- Original Overleaf checkout remains clean at `a5fdeffe35c92da49e175dad62cd09b8fd863ec3`; no push or comment action performed.

This verifies the draft artifacts and copied-record analysis, not clinical effectiveness or readiness for unsupervised use.
