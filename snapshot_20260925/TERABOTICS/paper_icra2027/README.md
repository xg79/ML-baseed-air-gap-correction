# ICRA 2027 paper workspace

This manuscript uses the official PaperCept `ieeeconf` LaTeX class linked by
the ICRA 2027 Call for Papers.

## Template provenance

- PaperCept support page: <https://ras.papercept.net/conferences/support/tex.php>
- ICRA 2027 Call for Papers:
  <https://2027.ieee-icra.org/contribute/call-for-icra-2027-papers-now-accepting-submissions/>
- Official archive: <https://ras.papercept.net/conferences/support/files/ieeeconf.zip>
- `ieeeconf.cls` SHA-256:
  `4befef671c2a996889d325f5170d3387bf42aac9a37dcaa93724ad49816e4ec2`
- Bibliography style archive:
  <https://ras.papercept.net/conferences/support/files/IEEEtranBST.zip>
- `IEEEtran.bst` SHA-256:
  `b11af8e5096681f1eccdce6c72c047dc056ddeef52dff340213104019bcf3409`

ICRA 2027 uses double-anonymous review and permits at most eight pages for the
complete paper, including text, figures, tables, acknowledgments, and
references. The long-form drafting pass may exceed the original six-page
working target; compression is deferred until the evidence and narrative are
frozen.
The official policy also requires disclosure when generative AI materially
assists with manuscript content, figures, or code; the draft therefore includes
a non-identifying AI-use disclosure.

## Build

PaperCept recommends `root.tex` as the main source file:

```bash
pdflatex root.tex
bibtex root
pdflatex root.tex
pdflatex root.tex
```

The current machine does not have a permanent TeX Live installation. The draft
was nevertheless compiled with a temporary Tectonic 0.15.0 binary on
2026-08-23. The build completed successfully and produced a six-page US-letter
`root.pdf`; the remaining font warnings are specific to compiling the legacy
PaperCept class through XeTeX rather than its usual pdfLaTeX workflow.

## Drafting rules

- Treat the PicoBot platform, RGB-D pose pipeline, force controller, and axial
  force contact detection as prior work and cite the original platform paper.
- Distinguish reliable axial-force contact detection from the separately tested
  and unreliable transverse-force air-gap-direction cue.
- Describe the bed as a `compliant bed surrogate`, not a tissue phantom, unless
  material equivalence is independently established.
- The GP regressors learn continuous amplitude and phase features. The `-1.5`
  threshold is an empirical operational decision threshold, not the GP target.
- Keep every unresolved fact as a visible `\todo{...}` until evidence is found.
- Report failed, aborted, held, and repeated validation trials transparently.
- Keep the AI-use disclosure consistent with the final manuscript and the
  current ICRA policy.
