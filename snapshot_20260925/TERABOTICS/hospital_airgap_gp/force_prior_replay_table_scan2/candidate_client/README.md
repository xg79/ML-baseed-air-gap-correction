# Candidate live adapter

This folder is deliberately separate from the current `air_gap_client.py`.
`force_prior_adapter.py` accepts an already-recorded contact window as
`time_s` and `force_xyz`, detects the Fz contact transient, converts the XY
force direction into image coordinates, and returns one mean function for the
amplitude GP and one for the phase GP.

The force magnitude is **not** mapped to gap severity. It is used only for a
signal-to-noise quality gate. If the XY jump is weak or its direction is
unstable, the adapter returns the constant THz-only means.

This is not yet a drop-in robot client. Live integration still needs:

- confirmation of the intended live force topic (`original` or `biased`);
- the static force-frame to image/stage transform beyond the observed Y flip;
- timestamps or buffering that retain at least 0.25 s before contact and 0.35 s
  after the Fz overshoot;
- integration with an online **two-GP amplitude/phase client**. The current
  deployed client still uses a severity GP and should not be overwritten by
  this experiment;
- validation on a new scan session that was not used to tune the shared
  kernel or the prior trust weight.

