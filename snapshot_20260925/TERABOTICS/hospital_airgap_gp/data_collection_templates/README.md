# Data Collection Templates

Copy the template headers into each acquisition session and replace placeholder
values at collection time. Keep one stable `setup_id` for all routes acquired
without changing contact. Use a new `setup_id` after any probe reset, spacer
change, deliberate tilt, or robot correction.

The templates intentionally separate:

- physical contact and gap location;
- whether rotation can correct the condition;
- the intended action;
- the measured outcome after an action.

Do not store direct patient identifiers in the research export. Use a managed
subject-code mapping outside the analysis repository.
