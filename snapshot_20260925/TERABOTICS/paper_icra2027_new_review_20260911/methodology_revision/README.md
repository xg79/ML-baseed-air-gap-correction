# Methods and validation revision, 11 September 2026

## Source and scope

- Pulled author upload `fa7393d` from the new Overleaf project.
- Previous uncommitted draft was preserved on local branch `local/good-contact-draft-20260911` (`c410940`), not pushed.
- Root/abstract, Introduction, Related Work and Conclusion are unchanged.
- Setup prose is unchanged; only its duplicated figure label and reference were renamed to `fig:hardware`, with the author's explicit approval. The opening overview retains `fig:setup`.
- Updated Methods, validation explanations, human figure caption and Discussion. The workflow is now Figure 3 because the author inserted the hardware setup as Figure 2.
- The author-uploaded setup, human PNG and result assets remain unchanged. The removed Overleaf `analysis/` directory was not restored. Its sources remain recoverable in Git history. The extra `sections/validation_travel.png` is not referenced by the manuscript.

## Figure generation

`build_methodology.py` produces a native vector PDF in the manuscript and an editable SVG / preview PNG here. It does not modify any experimental photographs or generate experimental data. The diagram separates training inputs from targets, force prior selection from THz fallback, the scan loop from correction, and validation from deployment.

## Evidence and interpretation

- The sparse-input/dense-target distinction is supported by `hospital_airgap_gp/scripts/train_predictive_loss_gp.py`. Dense off-route values are training targets, not GP conditioning observations.
- Live stage position, force status, interval maps and stop readiness are implemented in `xg/Videos/air_gap_client_force_prior.py`. The interface displays model state; no display-refresh latency guarantee was added.
- The new forehead explanation (43% to 13%, opposite-side location, hold) is supplied by the author in this conversation. The copied controller code was not found to contain an explicit cross-round reversal-angle guard, so no such general algorithm or threshold was invented in Methods.
- The new human PNG was described by the author as a before/after pair. The caption follows that description without claiming independently verified image registration or timing. Its colours show categorical contact/gap/uncertain states, not a continuous uncertainty magnitude.
- Initially good contacts are excluded from the gap-centroid comparison because it is defined for gap contacts, not because every good contact necessarily has exactly zero gap.

## Unchanged issue to settle before submission

The author requested that timing wording and values remain untouched in this revision. The current abstract/table omit the estimation qualifier, while the results and conclusion still describe estimated times. The available 42.5 / 39.1 / 50.8 / 47.6 s values originated from the author's distance-to-time calibration (52 mm = 33 s); their exact values have not been independently verified from raw timing logs. The dense-scan 252.9 s mean was separately reported as measured. This revision does not certify the derived values as measured means; consistent reporting still needs measured logs or an explicit estimate description before submission.

## Build

Built with Tectonic; 9 pages at the current draft length. There are no undefined references, duplicate labels or overfull boxes. Underfull vertical-box warnings remain due to the large floats. The last page contains the end of the bibliography, not a blank page. No text/font compression was applied, since the author plans to restructure the first three sections next.
