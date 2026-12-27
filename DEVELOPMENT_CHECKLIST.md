# Active development checklist

Scope: single-user Mac application. Do not run live providers, paid jobs, real
media rendering, or extended browser acceptance until authorized. Offline
provider simulation and focused tests are permitted. Paid work must be opt-in;
application budgets are estimates, not guaranteed external invoice ceilings.

- [ ] A: Improve Director attribution and preservation; novel import and reviewed,
  chapter-indexed continuity. Context ranking now avoids promoting entity-linked facts based solely on a name shared by multiple chapter-known entities; recent fallback facts still require review. Imported chapter titles and source can be corrected in Episode Studio before analysis or production history exists; optimistic revisions prevent stale analysis from overwriting corrections. Reviewed whole-novel sections can now be imported in sequential, individually recoverable batches; confirmed batches persist and unprocessed sections remain in the preview on failure. The preview remains in memory unless the user downloads a local JSON draft; restoration leaves every section unselected and warns that an older draft can contain already imported chapters. Draft files contain the source text and must be kept private. Current drafts retain PDF skipped-page warnings; earlier drafts may not. Novel workspace can analyze up to 500 unplanned chapters sequentially with offline or configured local Directors; existing plans are protected by backend checks, paid Directors require individual approval, and closing the view stops after the current request; this is not a persistent background job. Local chat continuity extraction and its Settings
  selection are implemented with synthetic tests. Indexed Directors can now save up to 25 source-linked suggestions per analysis for review in Story timeline, without a separate provider request; ambiguous excerpts and ungrounded subjects are discarded. Indexed Director batching now covers every segment and every excerpt of long segments. Disagreeing speaker suggestions and omitted segment annotations carry editable review markers, and paid estimates include each request. Real model quality is unverified. Model-inferred speakers now
  carry an editable review marker through timeline saves; malformed quote delimiters remain in narration and are flagged for review, while complex or ambiguous punctuation still needs human review; old plans are not
  retroactively marked. All preserve-mode Director results now pass a final source-fidelity check before a plan is saved, including paid analysis; a rejected paid result remains an uncertain billable attempt. Full-plan source checks allow omitted speech quote
  delimiters while retaining quoted narration; the editor comparison follows
  the same rule. Indexed models can propose silent characters named in
  each scene; users can edit scene cast, location and continuity notes before
  saving. Suggestions
  can still be wrong and model quality remains unverified. Character profiles
  also retain editable relationship notes; chapter-specific relationship facts
  remain separately indexed in the Story timeline. Indexed Directors can flag
  model-identified leading-dash dialogue for review and propose an attributed internal thought when a name is grounded, flag the
  inferred segment for review, and preserve ambiguous conflicting thought tags.
  Offline analysis splits long narration and quoted speech at word boundaries
  while preserving text, attribution, and quotation-aware fidelity checks;
  full-plan local Director results also split ordinary long speech unless it
  has explicit timing or subtitle overrides. Exceptionally long unbroken words
  and overridden segments still need manual correction. The scene editor can
  review and apply chapter-valid visual facts for directly named characters;
  chapter-known reviewed aliases are resolved without using future aliases or entities, and future facts are excluded.
- [ ] B: Complete character voices, artwork, animation, optional lip sync, sound,
  music and useful asset regeneration; keep unavailable options honest.
  ElevenLabs sound effects now have a quoted standalone library flow and
  durable uncertain-request handling. The episode editor can prepare an ElevenLabs variation from a cue, review its cost, and explicitly apply the result to that cue while retaining its timing and volume. The paid request uses the existing recovery record; offline tests cover cue targeting. Live provider and playback verification remain outstanding. Director sound notes
  are editable in the scene editor, and users can add exact, unambiguous
  library matches at scene start for timing and volume review. Music mood is
  exposed as a planning note; users still assign an authorized track.
  OpenAI Realtime speech is connected to settings, episode estimates and reservations, character assignments, paid previews, and worker generation. Automatic assignment now uses up to nine distinct OpenAI voices in addition to the narrator, respecting customized shared-slot maps and preserving existing character assignments across chapters; additional characters may share voices. Synthetic socket, approval, multi-chapter voice assignment, successful worker and uncertain-submission tests pass; provider compatibility, spoken fidelity and playback remain unverified.
  OpenAI documents shutdown of the legacy Speech API models on 2027-01-06;
  new OpenAI speech work needs the supported Realtime API or another provider
  (https://developers.openai.com/api/docs/guides/text-to-speech).
  ElevenLabs episode speech now has backend configuration, UI selection,
  persistent per-character licensed voice IDs beyond the shared slots,
  combined cost review and per-segment durable reservations. Simulated worker
  tests cover successful responses and uncertain submissions without a repeat
  request. Character Studio can find a matching previously rendered voice clip
  without a new provider call. Fresh paid previews require a separate quote,
  confirmation and durable reservation; uncertain requests are recoverable and
  never automatically resubmitted. No real provider
  interoperability has been verified. RunPod MiniMax episode speech now has
  configurable voices and prices, supported emotion mapping, durable request
  recovery and synthetic worker tests. Fresh RunPod previews support provider delivery controls and use a separate quote, confirmation, and durable remote ID. An uncertain or stale preview with a saved snapshot can retrieve the existing job under a recovery lease without a new submission; older previews without snapshots remain manual. Provider-reported preview costs are recorded separately from estimates when available. Live retrieval and playback are unverified.
  Local voice previews allow delivery selection with separate caches; actual provider
  delivery and playback have not been verified.
- [ ] C: Complete configurable RunPod and other required remote provider workflows
  using documented contracts, offline simulations and explicit paid opt-in.
  Non-secret RunPod image and Director endpoint/model selections can be saved in Settings; credentials and budgets remain backend-only. RunPod image jobs now accept approved reference snapshots up to 6 MiB through
  the documented worker image input. Visual consistency and live compatibility
  remain unverified. A reviewable timeline shortcut applies references only to
  unambiguous single-character scenes, including chapter-known aliases, without changing existing selections.
  OpenAI and Anthropic indexed Director analysis now use the same explicit approval and recovery path with synthetic transport tests; live compatibility is unverified. RunPod indexed Director analysis has configurable cost
  estimates, explicit approval, durable request recovery, and simulated tests
  including partial-batch failure. After explicit approval of a new attempt, validated completed batches from the same revision and endpoint are reused; uncertain calls are never replayed under the old key. Estimates conservatively reserve the full analysis. Live compatibility and output quality remain
  unverified. Runway Kling 3 Pro image-to-video is wired into paid allocation, episode approval, durable task recovery, worker execution and Settings; simulated transport and worker tests pass. It requests no audio and rejects returned audio streams. Its documented example output host is configurable; recovery of an existing task can use a corrected host without submitting a second task. Real provider compatibility, output host and playback remain unverified. A RunPod Hailuo image-to-video transport has offline request,
  polling and download tests. Its fixed-duration clip allocator now enforces
  configured estimated cost and animated-second limits in offline tests. The
  episode UI and backend now require allocation and combined-cost approval. The
  worker reserves before submission, resumes known remote IDs without a second
  POST, and records exact provider costs where returned. A paid request failure
  fails the job for recovery rather than silently completing with a still.
  Full mode can now allocate up to 20 budgeted clips per scene; each later clip uses a frame near the end of the preceding clip, though continuity is not guaranteed. Longer measured scenes hold the last frame. Lip sync is skipped for partial or multi-clip scenes, and completed scene previews report partial animation. Worker tests are synthetic; live provider compatibility and playback are not verified.
  Character Studio now supports RunPod reference-sheet candidates with quote confirmation, monthly reservations and durable remote-ID recovery. Offline tests cover uncertain submissions; live compatibility and resulting character consistency remain unverified.
- [ ] D: Complete media pipeline and usable scene/timeline and export controls.
  Per-segment subtitle overrides are saved independently of speech and used by
  the SRT pipeline in offline tests. Scene editing can split a segment at a word
  boundary without losing source text, speaker, delivery, the original start offset
  or trailing pause. Generated speech durations may change. A custom subtitle
  must be reviewed and cleared before splitting. New jobs also prepare an M4A audio export;
  the interface checks whether each export exists. Real rendering and playback
  are deferred.
- [ ] E: Complete pragmatic budgets, paid confirmation, recovery and persistence.
  Progress sockets now send only status fields; the studio rejects malformed, unrelated, and late updates rather than showing incorrect job progress.
  Paid image jobs now require a default-off backend opt-in, current estimate and
  per-job confirmation. Keyed episode creation and browser recovery prevent
  resubmission of an uncertain paid request in the same browser. Reservation
  limits do not guarantee invoices; paid image adapters remain live-unverified.
  Paid image regeneration and voice choices bind to the episode estimate;
  paid voice and image batches can now be reviewed and queued sequentially in
  Economy or RunPod animation modes using per-episode recovery and allocation
  review; the batch is not atomic. A configured local lip-sync service can be
  explicitly authorized for eligible scenes. Users can now
  acknowledge reviewed prior-month exposure without claiming confirmed cost;
  new provider activity clears that review. Paid voice previews, sound generation and Director analysis now notice current recovery records created by other controls in the same tab or in another tab and avoid intentionally dismissing a different record; this does not make storage operations atomic. Episode Studio, project and chapter creation, retry controls, recurring schedules and character-reference jobs now track shared pending-creation changes across tabs and use the existing browser lock for their recovery actions. Release actions in those controls bind to the exact reviewed token; storage operations are still not atomic in browsers without Web Locks, and cross-tab recovery for other flows and broader
  recovery remain incomplete. The backend rejects simultaneous paid Director analyses of the same chapter and paid sound requests in the same novel, and paid previews for the same character; stale in-progress exposure can be reviewed after 24 hours. Where supported, Web Locks also reject simultaneous
  creation submissions and standalone paid analyses, previews, or sounds from another
  tab. Recovery actions and browsers without Web Locks still require care.
- [ ] F: Complete Mac installation, usability, local security, documentation and
  remaining offline regression checks. Settings now reports animation provider configuration without contacting it, and identifies OpenAI Realtime speech as available for configuration rather than unavailable. Historical audit and manual documents still need a final reconciliation. Clean-host acceptance remains deferred.

Next: continue unfinished continuity, editing, provider coverage, recovery and
local usability work without live calls or media rendering. Historical
strict-cap requirements are superseded by the user's latest directive.

Latest full backend regression: 801 passed and 31 skipped with FFmpeg and FFprobe disabled. The latest animation and provider regression passed 94 tests; the complete frontend suite passed 116 tests and the production build passed. Subsequent Director suggestion and endpoint-isolation tests passed in focused suites. Docker Compose configuration
could not be checked because the `docker` command is not installed in this
shell. No live provider or media render was run.
