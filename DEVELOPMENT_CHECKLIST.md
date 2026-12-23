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
  retroactively marked. Full-plan source checks allow omitted speech quote
  delimiters while retaining quoted narration; the editor comparison follows
  the same rule. Indexed models can propose silent characters named in
  each scene; users can edit scene cast, location and continuity notes before
  saving. Suggestions
  can still be wrong and model quality remains unverified. Character profiles
  also retain editable relationship notes; chapter-specific relationship facts
  remain separately indexed in the Story timeline.
- [ ] B: Complete character voices, artwork, animation, optional lip sync, sound,
  music and useful asset regeneration; keep unavailable options honest.
  OpenAI documents shutdown of the legacy Speech API models on 2027-01-06;
  new OpenAI speech work needs the supported Realtime API or another provider
  (https://developers.openai.com/api/docs/guides/text-to-speech).
  ElevenLabs now has an internal, offline-tested transport and cost quote, but
  remains unavailable until paid-job accounting and explicit preview approval
  are connected; no real provider interoperability has been verified. The
  estimate binds saved speaker voices and rates, and the worker has a guarded
  per-segment reservation path. The worker and API still reject paid voice jobs;
  wire job consent, UI and end-to-end simulated recovery before enabling them. Local voice
  previews now allow delivery selection with separate caches; actual provider
  delivery and playback have not been verified.
- [ ] C: Complete configurable RunPod and other required remote provider workflows
  using documented contracts, offline simulations and explicit paid opt-in.
  RunPod image jobs now accept approved reference snapshots up to 6 MiB through
  the documented worker image input. Visual consistency and live compatibility
  remain unverified.
- [ ] D: Complete media pipeline and usable scene/timeline and export controls.
  Per-segment subtitle overrides are saved independently of speech and used by
  the SRT pipeline in offline tests. New jobs also prepare an M4A audio export;
  the interface checks whether each export exists. Real rendering and playback
  are deferred.
- [ ] E: Complete pragmatic budgets, paid confirmation, recovery and persistence.
  Paid image jobs now require a default-off backend opt-in, current estimate and
  per-job confirmation. Keyed episode creation and browser recovery prevent
  resubmission of an uncertain paid request in the same browser. Reservation
  limits do not guarantee invoices; paid image adapters remain live-unverified.
  Paid image regeneration now binds the selected scenes to its estimate; other
  paid categories, cross-tab recovery, and broader recovery remain incomplete.
- [ ] F: Complete Mac installation, usability, local security, documentation and
  remaining offline regression checks. Clean-host acceptance remains deferred.

Next: finish connecting paid voice job consent and configuration, test worker
reservation and uncertain-response recovery with simulated transport, and add
an explicit approval flow for previews. Keep paid voice unavailable until those
paths are verified. Continue other unfinished phases without live calls or media
rendering. Historical strict-cap requirements are superseded by the user's latest directive.

Latest integration checks: 613 backend tests passed, 31 skipped; 75 frontend
tests and the frontend production build passed. Docker Compose configuration
could not be checked because the `docker` command is not installed in this
shell. No live provider or media render was run.
