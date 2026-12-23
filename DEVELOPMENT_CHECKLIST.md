# Active development checklist

Scope: single-user Mac application. Do not run live providers, paid jobs, real
media rendering, or extended browser acceptance until authorized. Offline
provider simulation and focused tests are permitted. Paid work must be opt-in;
application budgets are estimates, not guaranteed external invoice ceilings.

- [ ] A: Improve Director attribution and preservation; novel import and reviewed,
  chapter-indexed continuity. Local chat continuity extraction and its Settings
  selection are implemented with synthetic tests. Indexed Director batching now
  covers every segment in dialogue-dense scenes; long individual segments remain
  sampled and real model quality is unverified. Model-inferred speakers now
  carry an editable review marker through timeline saves; old plans are not
  retroactively marked.
- [ ] B: Complete character voices, artwork, animation, optional lip sync, sound,
  music and useful asset regeneration; keep unavailable options honest.
- [ ] C: Complete configurable RunPod and other required remote provider workflows
  using documented contracts, offline simulations and explicit paid opt-in.
- [ ] D: Complete media pipeline and usable scene/timeline and export controls.
  Per-segment subtitle overrides are saved independently of speech and used by
  the SRT pipeline in offline tests. Real rendering and playback are deferred.
- [ ] E: Complete pragmatic budgets, paid confirmation, recovery and persistence.
  Paid image jobs now require a default-off backend opt-in, current estimate and
  per-job confirmation. Keyed episode creation and browser recovery prevent
  resubmission of an uncertain paid request in the same browser. Reservation
  limits do not guarantee invoices; paid image adapters remain live-unverified.
  Paid image regeneration now binds the selected scenes to its estimate; other
  paid categories, cross-tab recovery, and broader recovery remain incomplete.
- [ ] F: Complete Mac installation, usability, local security, documentation and
  remaining offline regression checks. Clean-host acceptance remains deferred.

Next: extend Phase A beyond the six-case offline attribution corpus and address
observed Director defects; then implement remote provider and practical budget
controls without calling live endpoints. Existing historical roadmap estimates
and strict-cap requirements are superseded by the user's latest directive.

Latest integration checks: 56 focused backend tests passed with 3 skipped;
60 additional recovery, recurring, planning and corpus tests passed; two legacy
upgrade/restore tests passed; six focused frontend tests and the frontend build
passed. Docker Compose configuration could not be checked because the `docker`
command is not installed in this shell. No live provider or media render was run.
