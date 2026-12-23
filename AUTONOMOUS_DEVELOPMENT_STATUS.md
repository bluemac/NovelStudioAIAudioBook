# Autonomous development status

Updated: 2026-12-22. This is working state, not a claim of release acceptance.
The user authorizes offline development and tests only. Live AI, paid requests,
actual FFmpeg rendering, browser acceptance and deployment are prohibited.
Preserve existing work and keep paid generation fail-closed.
Earlier progress entries are historical and may be superseded by later entries.

## Active tasks

- PR 23: review remaining frontend interaction and accessibility coverage;
  delegated work completed before the subagent execution limit.
- PR 30: audit recurring scheduling failure and recovery edge cases.
- PR 32: continue offline security and release audit, including dependencies.
- Integration: migration head 0066; targeted regression passed;
  repeat targeted checks after any further changes.

## Requirement backlog

- [ ] PR 23: accessible editing, drag-and-drop, audiovisual draft preview,
  revision conflicts, immutable snapshots and offline tests.
- [ ] PR 24: long chapters, bounded context, speaker/thought attribution,
  preservation, injection resistance, malformed responses and chronology.
- [ ] PR 25: optional reproducible Piper setup, model configuration, persistent
  voices, diagnostics, validation, cache, cancellation and license guidance.
  Verify that the packaged console entry point matches the pinned Piper
  distribution when its package metadata is available; the optional package is
  absent from the offline environment and the image has not been built.
- [ ] PR 26: identity/alias/relationship/appearance continuity, chapter-valid
  references, review, revocation, conflicts and ownership isolation.
- [ ] PR 27: reusable sound/music, cue regeneration, licensing/provenance,
  cache/recovery and accurate provider status.
- [ ] PR 28: timing and media graph validation, subtitles, transitions, ducking,
  normalization, clipping guard, measured duration, exports and recovery.
  CPU H.264 remains the default; experimental native macOS VideoToolbox can be
  selected and is snapshotted per job with simulated command tests. Hardware
  detection of actual encoder support, other accelerators and VideoToolbox operation remain open. Provider status now reports the backend platform and explicitly labels VideoToolbox unverified; worker capabilities may differ.
- [ ] PR 29: local animation/lip-sync capability, output validation, selection,
  cancellation, per-scene recovery, fallback and budget gate.
- [ ] PR 30: scheduling/batch, recurring scheduling, worker recovery, duplicate
  prevention, rate limits, partial failure, expiry and production history.
- [ ] PR 31: estimates/reservations, concurrent and unknown charge accounting,
  hard budget gate; provider activation blocked absent enforceable controls.
- [ ] PR 32: installation, migrations, backup, documentation, security and
  final offline audit and regression checks.
- [x] PR 33 preparation: comprehensive acceptance procedure written; live
  acceptance remains deferred and has not passed.
- [ ] Audit original requirements and earlier plans for additional actionable gaps.

## Existing foundations and architectural decisions

See IMPLEMENTATION_PLAN.md and DEVELOPMENT_PR_ROADMAP.md for detailed scope.
Existing work includes revisioned timelines, reviewed continuity, local provider
interfaces, a worker supervisor, persistent job snapshots and conservative
provider attempt ledger. One local worker supervisor and storage volume are
the supported configuration. Paid generation remains disabled; estimates alone
do not guarantee invoice caps. Named PRs are organizational, not evidence that
GitHub pull requests were created or merged.

## Completed work in this assignment

- Inspected Git status, repository guidance and planning-document structure.
- Established this persistent backlog and initiated independent development.
- Added sound-library creator, source, license and attribution fields, a
  novel-scoped edit endpoint, job snapshots, timeline-manifest metadata and
  migration 0040. Novel background music now has equivalent metadata, stale-track
  update protection and snapshots; replacing the track clears its notes. Notes
  are user-supplied, not proof of a license.
- PR 23: added within-track drag-to-time and an explicitly approximate browser
  draft preview of speech, images, cuts and available sound/music clips. Browser
  behavior and production-equivalent voices, timing, transitions, effects,
  ducking and camera movement remain unverified/incomplete.
- PR 24: added bounded indexed analysis batches and conflict-safe speaker
  attribution; oversized scenes are sampled for annotation without rewriting
  source text. Follow-up audit capped batches at the response schema's 100-scene
  limit and accounted for 12-byte escaped astral Unicode. Full-plan mode and
  real model quality remain unverified.
- PR 25: added optional Piper Docker build, diagnostics, hashing improvements
  and a user-managed engine revision. Docker build and real synthesis unverified.
  Local system speech subprocesses now have a 600-second bound, cancellation
  checks and cleanup of partial outputs; external HTTP calls can still block
  until their configured timeout.
  Settings accepts a validated Piper voice map and engine revision; executable
  and model directory remain backend-controlled.
- PR 26: validate and atomically repair reused reference snapshots whose content
  changed or was replaced by a symlink. Reviewed entity links now prioritize
  chapter-valid name/alias context with bounded database batches.
- PR 28: reject non-finite timing values before constructing render graphs.
  Added opt-in VideoToolbox encoding, per-job and recurring-series snapshots,
  migration 0042 and simulated render-command coverage. Native hardware encoding
  has not been tested and is generally unavailable in macOS Docker containers.
  Added opt-in experimental animated brightness for still scenes, including
  visual cuts and particles. FFmpeg appearance and filter support are unverified;
  A manual mask-based parallax approximation is now implemented; automatic
  depth estimation and visual verification remain open.
- PR 29: reject oversized/invalid inputs and output aliases, validate ComfyUI
  output locations and remove partial failed conversions. Failed/uncertain
  animation submissions now fall back to stills without automatic resubmission;
  offline tests cover a subsequent render failure and retry. Offline only.
- PR 30: expire paused/blocked schedules and synchronize chapter failure state
  for invalid configuration and disabled paid providers. Bounded UTC-hour
  recurring series now use saved snapshots, finite approval, skipped backlog,
  serialized promotion and pause/resume/cancel; a Settings control was added.
  Individual occurrences cannot bypass a paused series. Live restart and
  browser verification remain deferred.
  Archived job WebSocket streams now close as terminal states; an offline
  WebSocket test verifies the close without starting a server.
- PR 31: outstanding reservations now carry across calendar months; invalid
  image reservations and mismatched Runpod resume pricing are rejected. The UI
  counts unresolved attempts from all months, while paid generation stays off.
  The studio now displays a category breakdown using user-entered planning
  rates, saved-plan counts and optional user-supplied quantities. Missing rates
  or quantities remain unknown, infrastructure is excluded, and those rates do
  not authorize paid calls or set a cap. Confirmed provider billing remains open.
  The dashboard and usage view show an all-time known-confirmed subtotal and
  explicitly count unknown charges, without presenting it as a complete invoice.
  Local-provider estimates also retain outstanding prior paid exposure instead
  of reporting zero; the estimate view labels that amount separately.
- PR 32: bounded PDF/EPUB extracted text and iterative XHTML traversal. The
  parser libraries themselves have not undergone an exhaustive security audit.
  Local Director and image URL configuration now rejects invalid ports before
  requests. Docker build context now excludes local `.env` variants and Piper
  models; Git ignores `.env` variants while retaining `.env.example`. A static
  exclusion test and Git ignore checks passed. Broader review remains open.
- PR 33: prepared `LIVE_ACCEPTANCE_PROCEDURE.md`; no live step has been run.

## Verified offline components and outstanding details

- [x] Timeline markers support within-track pointer dragging and a keyboard
  input; stable IDs are used. Browser behavior remains unverified.
- [x] Draft preview schedules available uploaded cuts and sound/music clips
  with local browser speech. Exact timing, voices and effects remain unverified.
- [x] Indexed Director source batches respect text and response-count bounds;
  original scene text is retained. Model quality remains unverified.
- [x] Optional Piper packaging, job-level model snapshots and simulated
  cancellation checks exist. Binary/model interoperability and transitive
  dependency locking remain open.
- [x] Sound and novel music user-entered rights notes are saved and snapshotted;
  they are not proof of authorization and no licensed catalog is bundled.
- [x] Local animation failures fall back to stills without resubmitting unknown
  requests. Actual video, lip-sync quality and automatic depth estimation remain open.
- [x] One-time and bounded recurring local scheduling have offline tests;
  restart and real browser testing remain deferred.
- [x] User-entered planning rates can estimate each category when the needed
  quantities are supplied; verified provider prices, infrastructure charges
  and invoice reconciliation remain open.
- [x] Phase 1/2 acceptance procedure has been prepared. Execution is deferred.

## Known defects and external blockers

- Project directory was untracked in its parent repository at inspection;
  preserve it and do not publish or run destructive Git commands.
- Docker executable was unavailable in the preceding verification environment.
- Real provider compatibility, media playback and browser behavior remain
  unverified; no provider model is assumed bundled unless documented.
- Enforceable provider-side hard billing limits have not been established.
- Settings now persists non-secret Director, voice, image, animation and lip-sync
  choices plus local URLs/model names for Ollama, local chat/voice/sound/video,
  lip sync and ComfyUI. Piper executable/model directory and credentials remain
  backend environment configuration. Planning rates are user-entered estimates;
  actual provider pricing, usage and invoice reconciliation remain unverified.
- Delegated security and documentation audits were interrupted by an execution
  usage limit; review their work and continue the remaining backlog.

## Offline verification

- Migration 0051 adds hashes for sound and music files actually used by new
  jobs. Regenerated cues do not require their old audio unless another track
  uses it; a simulated API test confirms a missing procedural sound can still
  be queued for regeneration. Recurring jobs copy hashes and older jobs remain
  path-only. Changed audio stops work before synthesis or rendering. Three tests initially used
  nonexistent audio fixtures; they were corrected. Focused tests passed 31 and
  the full offline suite passed 280, with 31 media tests skipped and 5
  dependency warnings. Files are checked at startup, not locked during render.

- Migration 0050 adds illustration hash snapshots for new jobs. The API
  validates local asset paths and hashes them; the worker checks content before
  production, and recurring jobs preserve the hashes. Legacy path-only jobs
  remain compatible. This detects changes at startup, not mid-render. Full
  offline backend regression: 277 passed, 31 skipped, 5 dependency warnings;
  focused integrity/migration/parallax/recurrence tests: 15 passed. Frontend
  build and 23 offline tests passed.

- Experimental manual mask parallax covers novel ownership, matching pixel
  dimensions, Economy-only restrictions, timeline round-trips, simulated graph
  construction and failure paths. A focused test also confirms dimensions are
  checked again if the mask file changes after queueing. It does not infer depth and may ghost. The
  full offline backend suite passed 276 tests, with 31 skipped and 5 dependency
  warnings; frontend build and 23 offline tests passed. Actual FFmpeg rendering
  and visual quality are explicitly unverified.

- Per-character local voice provider overrides, immutable job and recurring
  snapshots, previews, cache keys and timeline provenance are implemented with
  migration 0049. Unconfigured speaking-character providers fail before queueing;
  unused overrides do not block a job. A simulated episode verifies that
  narrator and character can use different saved providers in one episode.
  Provider configuration is computed once per distinct provider per job,
  avoiding repeated Piper model hashing. Voice and recurring focused tests
  passed 13. Old jobs keep their saved default. The
  latest full offline backend suite passed 274 tests, 31 skipped, 5 dependency warnings;
  frontend build and 22 offline tests passed. Actual voice providers, browser
  behavior and rendered media remain unverified.

- Migration 0048 adds reference revision tracking. Studio saves and removals
  supply the revision; stale writes return 409 and concurrent edits cannot
  both succeed. Legacy API clients remain compatible and increment revisions.
  Populated migration, concurrent-save, stale-delete and legacy-approval tests
  passed. Full offline backend regression: 269 passed, 31 skipped, 5 dependency
  warnings; frontend build and 22 offline tests passed. Browser testing is
  deferred.

- Migration 0047 extends reference-job uniqueness to finalizing jobs and
  refuses conflicting preexisting active records without deleting them. The UI
  also treats finalizing as active. Migration and reference tests: 9 passed;
  frontend build and 21 offline tests passed. Full backend regression after
  this migration: 267 passed, 31 skipped, 5 dependency warnings. A later full
  regression after worker logging changes passed 268, with 31 skipped and 5
  dependency warnings. The latest frontend build and 21 offline tests passed.

- Full backend offline regression after recurring changes: 265 passed,
  31 skipped, 5 dependency warnings.
- Recurring schedules now mark the series failed when a due occurrence cannot
  be promoted because its saved image configuration is invalid or paid provider
  use is disabled; 15 scheduling/recurrence tests passed offline.
- Sound license-note fields are locked while saving, preventing edits from
  being incorrectly marked saved. Frontend build and 22 offline tests passed.
- Provider settings prevent edits during save and allow retrying an initial
  load failure; the frontend build and 22 offline tests passed.
- Spending ledger now refreshes periodically with a bounded request timeout,
  aborts sibling requests on failure and warns when displayed values may be
  stale. Reference gallery reports loading and failed refreshes separately
  from action errors; reference and recurring reads now time out, including
  while parsing response bodies, but mutation requests are not retried or
  timed out automatically. Frontend build and 22 offline tests passed. Worker heartbeat and
  supervisor exception logs omit raw exception text; provider/concurrency
  focused tests passed 20.
- Recurring schedule status now refreshes without overlapping polls or stale
  responses, reports failed refreshes, and does not claim an empty list while
  still loading. The frontend build and 21 offline tests passed.
- Reference gallery requests reject out-of-order responses and polling no longer
  overlaps itself. Saves disable editing until complete, preserve ordinary
  unsaved drafts during polling, and apply the saved response. Card input labels
  are programmatically associated. Frontend build and 21 offline tests passed;
  actual browser interaction remains deferred.

- Prior run: 182 backend tests passed, 31 skipped; frontend production build
  passed. Two further Piper tests passed in a focused run. These are historical
  results, not verification of future changes.
- Full offline backend regression after the cancellation fix: 234 passed,
  31 skipped, 5 dependency warnings. No live provider or media generation ran.
- Sound metadata, migration and local sound focused tests: 6 passed. PR 23
  development reports 7 focused Node tests and frontend build passed; rerun
  build after integration.
- Further delegated focused runs reported: Director 53 passed/10 skipped; voice
  17 passed; reference 10 passed; timing 20 passed/1 skipped; scheduling 21 passed.
  These were offline and no actual media/provider execution was performed.
- A full run found a newly added reference test left a job queued; that test now
  cleans up its job. The migration-head assertion and an EPUB test fixture were
  corrected before the successful full regression.
- Frontend tests: 16 passed; frontend build passed after integration. Migration
  tests including a populated pre-0040 sound/music upgrade passed separately.
- An early write lock introduced in recurring cancellation caused a worker-claim
  race test failure; it was removed and 15 targeted race/scheduling tests passed.
- Animation provider and simulated fallback/retry tests: 19 passed. A subsequent
  full backend offline suite passed: 234 passed, 31 skipped, 5 dependency warnings.
- Encoder, pipeline and scheduling focused run: 36 passed, 10 skipped; a later
  simulated hardware worker test and encoder validation passed (3 tests total).
  After migration 0042 and encoder integration, the full offline backend suite
  passed 237 tests with 31 skipped; frontend tests passed 16 and the build passed.
  A later full run with skip reasons also passed 237 tests; skipped cases require
  FFmpeg/FFprobe and/or a local speech engine and remain deferred. Encoder
  manifest provenance, recurring snapshots and sound provenance passed 12
  targeted tests after their latest edits.
- Cost breakdown contract: 7 passed, 3 skipped; frontend static tests: 17 passed.
  Run the full offline suite again after the latest cost changes.
- System voice cancellation, Piper, simulated end-to-end and worker concurrency
  tests: 23 passed after adding cancellation support.
- Installed Python environment passes `pip check`. Frontend static tests after
  the cost view change: 17 passed. Latest full backend offline regression after
  provider/usage fixes: 247 passed, 31 skipped, 5 dependency warnings.
  Latest frontend production build passed. No real media/provider calls were made.
- Indexed Director boundary tests: 16 passed after Unicode and batch-count fixes.
- Provider attempt/usage tests: 16 passed after adding the all-time confirmed
  subtotal; frontend build and 17 static tests passed after its dashboard update.
- Local Director, image and provider contract tests: 30 passed, 1 skipped after
  invalid-port validation. No configured provider was contacted.
- Provider accounting and cost tests: 23 passed, 3 skipped after the local
  estimate exposure fix. Frontend production build and 17 static tests passed
  after the latest UI text.
- Provider preference, status and pipeline focused tests: 34 passed, 10 skipped;
  the frontend build and 18 static tests passed. Provider choices were exercised
  offline only, and queued job snapshots were checked. Full backend regression
  after migration 0043: 249 passed, 31 skipped, 5 dependency warnings.
- Local provider URL/model settings and secret-redaction focused tests: 18
  passed, including migration tests; frontend build and 18 static tests passed.
  Video/lip-sync/sound settings and migrations 0044/0045 have been integrated;
  the subsequent full offline regression after Piper UI mapping passed 253
  tests, with 31 media tests skipped and 5 dependency warnings. No service was
  contacted.
- Piper Settings mapping and model snapshot tests: 17 passed; frontend build and
  18 static tests passed. Full backend regression after this change: 253 passed,
  31 skipped, 5 dependency warnings.
- Job and reference-job histories redact HTTP and Pydantic validation
  exceptions. Voice, image, reference image and local sound provider failures
  are sanitized at their boundaries, while cancellation and budget diagnostics
  remain actionable; logs record exception types. Focused provider, reference,
  pipeline, accounting and sound tests: 50 passed, 13 skipped. Other worker
  exception paths still need review.
- Full backend regression after media/configuration sanitization: 263 passed, 31 skipped,
  5 dependency warnings. Reference generation now cleans partial image files
  on failure or cancellation; 12 focused reference/provider tests passed after
  this change. Episode image generation now also removes partial output after
  provider failure; four focused reference/episode cleanup tests passed. Media
  process failures now expose an exit code rather than raw process output;
  focused provider, reference and pipeline tests: 42 passed, 10 skipped. OS
  errors in job history now omit file paths; cancellation remains distinct.
  The subsequent focused provider/pipeline run passed 39 with 10 skipped.
- Image, video, lip-sync and sound configuration validation responses no
  longer echo raw values; focused provider, cost, video and sound tests passed
  40 with 3 skipped.
- Director, continuity, local sound and voice-preview failures no longer echo
  raw provider error content; focused provider, sound and Director tests passed
  30 tests. Failure diagnostics log exception types without provider payloads.
- Voice preview and job configuration responses no longer expose raw provider
  errors; failed previews remove partial files. Focused offline provider and
  pipeline tests: 34 passed, 10 skipped. One initial test run was interrupted
  as a precaution because explicit FFmpeg-disable environment variables had
  been omitted; it was rerun with both executables set to nonexistent paths.
- Planning-rate inputs are disabled while saving or estimating to avoid stale
  results and overwritten edits; failed initial rate loading can be retried.
  Failed estimate refreshes clear old results rather than showing stale totals.
  Frontend build and 19 offline tests passed after these changes.
- Hardware status and encoder focused checks: 8 passed, one dependency warning;
  platform detection does not execute FFmpeg or claim hardware support.
- Planning rate and usage tests: 27 passed, 3 skipped. Full offline backend
  regression after migration 0046: 255 passed, 31 media-dependent tests skipped,
  5 dependency warnings. Frontend production build and 19 offline tests passed.
  No provider calls or media rendering were performed.

## Deferred live acceptance

The import audit added bounds on cumulative EPUB archive reads and read count,
including repeated manifest references. This is not process-level resource
isolation for untrusted PDF or EPUB parsing. Provider-choice and storage reads
now time out with useful errors; scene-preview reads report failures and ignore
responses after job selection changes. Offline verification after these changes:
283 backend tests passed, 31 media-dependent tests skipped; frontend build and
23 Node tests passed. No browser, provider or FFmpeg acceptance was performed.

Subsequent frontend recovery work added a deadline and explicit cancellation to
read-only requests even when fetch or response parsing ignores abort. Provider
choices, sound status and scene previews use it; previews offer a retry. The
animation planner freezes inputs during estimates and hides approvals for dirty
plans. The frontend production build and 24 Node tests pass, including an
in-memory planner interaction test. Production cost estimation now also uses
the read deadline. Browser behavior remains unverified.

The main workspace now bounds read requests and publishes complete snapshots
only for the latest selection; polling waits for each refresh, reports failures,
and in-flight snapshots are invalidated by WebSocket updates. Chapter switches
clear prior approvals and scheduling values. Plan saves and reloads preserve
newer edits and avoid applying results to a different chapter. An offline
snapshot race test was added; the frontend build and 25 Node tests pass. These
changes have not been exercised in a browser.

Plan save/reload request guards now have direct offline tests for edits, chapter
switches, reselecting the same chapter and successful saves. The guard retains
the new server revision when an earlier save completes after further edits.
Frontend build and 26 Node tests passed; no browser flow was run.
The side-effect-free animation estimate POST also has a bounded deadline;
mutating requests are not automatically retried or timed out.

Workspace actions and sound creation distinguish acknowledged success followed
by a refresh failure from an action failure; connection-loss errors warn that
the outcome may be uncertain. A synchronous guard prevents repeated workspace
actions or sound generation clicks while one is pending. Synchronous chapter parsing now runs in the
threadpool so it does not occupy the ASGI event loop; this is not process or
memory isolation. Offline frontend build and 27 tests passed; full backend
regression passed 284 tests with 31 media-dependent tests skipped, using the
actual FFMPEG and FFPROBE environment variables to disable media executables.
Browser tests remain deferred.

Recurring schedule creation and promotion now require validated plan, voice,
image and audio snapshot fields with matching asset-hash mappings. Older
scheduled jobs remain usable individually but must be replaced with a fresh
template to create a series; existing invalid series fail rather than create
further occurrences. Twenty-four focused scheduling/recurrence tests pass
offline with media executables disabled. Hashes are still checked at job start,
not locked throughout rendering.
Further hardening rejects recurring occurrences whose immutable fields differ
from their template and checks the plan's music source. Twenty-seven focused
scheduling/recurrence tests passed. Recurring controls now await both refreshes
and report completed mutations separately from refresh failures. Continuity
proposal and entity-suggestion responses are guarded against stale chapter or
input selection, and reference actions have the same recovery distinction.
The frontend build and 28 offline tests pass, including a chapter-switch race
test. Full backend regression passed 295 tests with 31 media-dependent tests
skipped; browser behavior remains unverified.
Recurring retries now also verify that the occurrence matches its original
template and retain the approved image-attempt limit; changing that limit
requires a new approved job. Twenty-eight focused recurrence and scheduling
tests passed offline.
Retry also refuses to queue a cancelled future-scheduled job before its start;
a new job is required to start immediately. Twenty-eight focused scheduling
tests pass. The full backend suite passed 305 tests with 31 media skips before
this last scheduling change; after the change it again passed 305 tests with 31
media skips. The frontend suite now passes 29 offline tests.
Character profile fields are disabled until their initial data arrives; failed
loads can be retried, and refreshing aliases no longer overwrites unsaved
profile edits. An offline in-memory interaction test covers both conditions.
Migration 0052 adds optimistic character-profile revisions; the studio keeps
drafts on conflicts and offers an explicit discard/reload. Concurrent API
writes and populated 0051-to-0052 upgrades passed offline tests. Legacy API
callers may omit the revision and do not receive conflict protection.
The full offline backend regression after 0052 passed 307 tests with 31 media
skips; the frontend build and 29 Node tests also pass.
Migration 0053 adds optimistic alias revisions for chapter updates and removal;
the UI preserves conflicting drafts and explicitly reloads on request. Alias
creation no longer reloads and overwrites other alias drafts. Legacy API calls
without a revision remain unprotected. Thirteen focused backend tests covering
profiles, migration and continuity passed, as did the targeted frontend test.
The full backend suite passed 308 tests with 31 media skips after migration
0053; the frontend build and all 29 offline tests passed.
Migration 0054 adds optimistic story-fact revisions to updates and deletion.
The timeline sends revisions, retains drafts when a conflict is observed and
includes revisions in overlap records. Legacy API calls remain compatible but
can overwrite edits. Twenty-two focused continuity, migration and concurrency
tests passed; the frontend build passed. Browser interaction remains unverified.
The full offline backend suite after 0054 passed 309 tests with 31 media skips;
the frontend build and 30 Node tests passed.

Ollama Director and continuity responses now use bounded streaming reads,
without proxy environment variables or redirects. Mock-transport tests cover
early termination and compressed JSON; 50 focused tests passed, 10 media tests
skipped. This bounds accepted response size, not every intermediate allocation
inside HTTP decompression. No model or network request was made.
Full-plan source comparison now preserves word boundaries and quotation marks
while normalizing whitespace; conservative segmentation rejections are
documented. Focused Director/continuity/pipeline checks passed 52 tests, with
10 media-dependent skips. Indexed output remains subject to speaker and scene
review.

Fixed Piper's Settings/environment revision mismatch: synthesis and previews
compare the job snapshot against the current effective Settings value, falling
back to the environment. A simulated preview and worker-provider test verifies
the Settings override and rejects a later change. Twenty-three focused voice
and preference tests passed offline; real Piper synthesis remains unverified.
Piper integrity hashing also checks cancellation during file reads and
preserves interruption status. Twenty-four focused voice/preference tests pass;
the full backend regression passed 300 tests with 31 media skips before the
last cancellation-check change.
New-job image and audio preflight hashing now observes worker cancellation or
lease loss during long file reads, with throttled checkpoint writes. Focused
integrity and Piper tests passed 21 tests offline; this does not lock assets
against changes after the preflight. The full backend suite passed 303 tests
with 31 media skips; a subsequent simulated worker test also confirmed
cancellation during preflight marks the job cancelled before voice generation.

See RELEASE_CHECKLIST.md. Compose startup on the target Mac, real model
generation, browser flows, audio/video decoding and playback, media quality,
timing, audio levels and paid-provider checks are prohibited in this assignment.

## Exact next action

Continue the remaining provider, editor and release audit, including other
frontend state/error handling, provider error redaction and asset provenance.
The current schema head is 0060. Continue by reviewing remaining continuity
editors and asset-consumption races; verify the Piper package's actual console
entry point when offline package metadata becomes available.
Review PDF/EPUB process containment on Windows and Linux when those platforms
are available, and continue auditing editor request and recovery paths.
Add browser interaction coverage for chapter changes and edits during plan
save/reload when live acceptance is authorized; workspace batch reads are not
a transactional database snapshot.
Continue the release and security audit. Image and audio inputs are copied and
hash-checked for new jobs; legacy jobs remain path-only. Audit generated caches
separately. Experimental manual mask parallax passed simulated tests;
actual output and automatic depth estimation remain unverified or unimplemented.
Keep paid providers disabled. Actual
provider costs and invoice reconciliation remain unverified; Piper transitive
dependency locking and frontend state/error paths also remain open. Paid calls
remain disabled; do not treat deferred live acceptance as passed.

The local API rejects non-local browser Origin headers for HTTP and job
WebSockets. Focused origin and pipeline checks passed 43 tests with 10 media
skips. This is a browser mitigation, not authentication: requests without an
Origin are still accepted, so the API must remain on a trusted loopback host.
The full backend suite after the origin change passed 322 tests with 31 media
skips. Chapter search in the API now matches chapter text as well as titles,
consistent with the existing workspace filter, and treats SQL wildcard
characters literally. Fourteen focused search and origin tests passed offline.
Planning-rate reads now time out safely and can be retried; both settings
editors retain drafts and explain when a save response leaves the outcome
uncertain. A simulated planning-rate interaction covers connection loss and
an unreadable success response. The frontend build and 30 existing offline
tests passed, as did the additional focused interaction test. This does not
replace browser testing. Migration 0055 adds optimistic revisions to provider
choices and planning rates; the settings UI retains drafts on conflict and
offers an explicit discard and reload. Fourteen focused backend concurrency,
migration, and settings tests passed, as did the frontend build and simulated
settings conflict test. Legacy API clients can omit the revision and remain
unprotected from overwriting another edit.
The full backend regression passed 326 tests with 31 media skips, and all 31
frontend tests passed. Settings now refuse to save if the server response lacks
a valid revision. Animation and lip-sync provider calls also use the existing
redaction boundary; 32 focused provider/video tests passed, including a
simulated unexpected animation failure and an uncertain-submission retry.
Rendered-scene preview responses are now validated before use: damaged timing
or scene data shows a retryable error while independently valid data remains
visible. The frontend build and focused simulated preview/settings interactions
passed; older manifests that lack required timing fields are reported as
unavailable. Browser playback and actual rendering remain unverified.
PDF and EPUB imports now use disposable subprocesses, a 30-second wall-time
limit, two concurrent parser slots per API process, and CPU limits where
supported. Linux additionally applies an address-space cap; macOS and Windows
do not. Common credential environment variables are removed from the child.
This is not an OS security sandbox. Offline tests cover timeout, a crashed
parser, credential exclusion, actual EPUB import and parser size limits;
platform-specific resource enforcement remains unverified.
The subsequent full backend regression passed 328 tests with 31 media skips;
an additional real, locally constructed PDF fixture imported successfully in a
focused run. The full frontend suite passed 32 tests; a newly added simulated
provider-settings conflict test also passed separately.
The optional Piper launcher now invokes the installed `piper` console script,
and the optional image build checks that the script exists. A fake executable
test checks stdin/argument forwarding; the package is not installed in this
workspace, so the image build and actual synthesis are still unverified.
The latest full offline backend regression passed 332 tests with 31 media
skips. The full frontend suite passed 33 tests before the latest settings
response validation; the production build and focused settings interactions
passed after it. Settings responses now require the expected fields as well as
a revision before replacing a draft.
The API and job WebSockets now also require a loopback Host header, blocking
non-loopback DNS-rebinding names even when an Origin header is absent. The
origin, WebSocket and pipeline focused suite passed 56 tests with 10 media
skips; duplicate Host validation received an additional unit check. This is
not authentication, and actual Compose/Vite interoperability remains deferred.
The plan editor now detects malformed save and reload responses, retaining the
draft and warning that an invalid save response may follow a successful save.
An empty saved plan remains valid for an unanalyzed chapter. The frontend build
and focused plan-race test passed; 27 origin/WebSocket tests also passed.
New jobs now make bounded temporary copies of selected illustration and audio
inputs, verify the copies against the queued hashes, and use the copies for the
entire render attempt. Simulated tests changed the originals after preflight
and confirmed that rendering consumed the approved copied bytes; 29 related
integrity/workflow tests and two copy-specific tests passed. Copies are removed
on normal return or failure. The next worker startup removes marked abandoned
copy directories after obtaining its exclusive lock; unrelated and symlinked
directories are left untouched.
Legacy jobs without hashes and generated caches do not get this protection.
Character reference snapshots are also copied and hash-checked before use.
Fourteen focused reference, copy and recovery tests passed after this change,
including a simulated reference mutation during generation. The broader
regression immediately before the reference-copy change passed 347 backend
tests with 31 media skips and 33 frontend tests. Actual FFmpeg rendering remains
unverified.
Subsequent full offline regression passed 348 backend tests with 31 media skips
and 33 frontend tests, including crash-cleanup coverage. Character-profile and
alias responses now require valid revisions; unreadable or incomplete mutation
responses preserve drafts and prevent unguarded retries. The frontend build
and focused simulated profile interaction passed.
Marked abandoned input copies are now removed during worker startup only after
the exclusive worker lock is held. Nineteen focused snapshot, recovery and
worker-exclusion tests passed; generated caches remain a separate audit item.
Profile and alias reads and saves additionally reject malformed revision or
profile data instead of silently disabling conflict checks; the draft remains
visible when a save response is uncertain.
The latest full backend regression passed 348 tests with 31 media skips and the
full frontend suite passed 33 tests before the latest profile data validation.
The frontend build and targeted profile interaction passed afterward. The Piper
launcher forwarding test is POSIX-only and skips on Windows.
The studio also blocks fact edits and deletions when an incoming fact lacks a
valid revision, and reports unreadable mutation responses as potentially
completed actions. The frontend build and focused fact, plan and profile race
tests passed; browser interaction remains deferred.
Reference cards and gallery refreshes now validate reference fields and
revisions; malformed save responses keep the draft and block further writes
until review. The frontend build, existing render tests and a simulated
reference-recovery interaction passed. The complete frontend suite subsequently
passed 34 tests, and 39 focused backend copy, exclusion, reference and local
boundary tests passed.
Reference job listings are validated before publishing a gallery refresh as
well. The latest frontend production build and all 34 offline tests passed.
The plan-response guard also checks for a scene list; the subsequent frontend
build and focused plan/reference tests passed.
Chapter creation and file imports now reject episode numbers above 2,147,483,647;
batch imports reject an overflowing final number before parsing or saving any
file. Twelve focused import and chapter-search tests passed offline.
Chapter-scoped alias, reference, entity and fact bounds now use the same
maximum. Twenty-five focused import, story-memory and reference tests passed;
the immediately preceding full backend run passed 349 tests with 31 skips.
Chapter-specific entity and proposal queries now apply the same bound; 20
focused import/entity tests passed after that change.
The full backend regression after the schema-bound changes passed 350 tests
with 31 media skips; the query-bound follow-up passed the focused suite above.
Ollama and local-chat responses now share a bounded raw-stream decoder that
caps compressed as well as decoded bytes; gzip and zlib-wrapped deflate are
supported and other encodings fail closed. A compressed expansion fixture and
61 focused Director/continuity/pipeline tests passed with 10 media skips.
Already-buffered mock transports cannot test allocations made before the
application receives their response.
Follow-up coverage verifies gzip, deflate, oversized expansion, malformed gzip
and unsupported encodings; 34 focused Director/continuity tests passed offline.
The latest full offline regression passed 354 backend tests with 31 media skips
and all 34 frontend tests. The frontend production build passed as well.
Generated image cache entries now get a checksum baseline on first use and
subsequent changes fail with a request to select regeneration; they are not
silently regenerated. This does not establish the correctness of a legacy
entry before its first baseline or lock generated assets during rendering.
Fifty-three focused cache, workflow and pipeline tests passed with 10 media skips.
A simulated worker test also corrupted a baselined image, verified that it was
not regenerated implicitly, and successfully generated a new image only after
the scene was explicitly selected for regeneration.
Generated speech and normalized speech caches now have the same baseline and
fail-closed behavior. A simulated worker test verified explicit segment
regeneration after corruption; 23 focused cache, workflow and voice tests passed.
Previously recorded cache entries whose media file is missing also require an
explicit regeneration selection. Seven focused cache and recovery tests passed
with one media skip after this follow-up. The immediately preceding full
backend regression passed 358 tests with 31 media skips.
The subsequent complete offline backend regression passed 359 tests with 31
media skips.
Local sound caching now serializes identical requests across processes, bounds
reads of existing cache files, and retains a marker when a submission outcome
is unknown. Retrying the same key cannot silently resubmit; a different seed or
new job is required after review. Threaded, subprocess, cancellation and
uncertain-response tests use simulated sound providers; 21 focused tests passed
after the lock-path and error-redaction refinements.
The sound UI accepts a replacement seed and displays the safe uncertainty
message; there is no in-app mechanism to reconcile or clear a pending marker.
Persistent sound-lock directories are included in cache storage accounting.
The full offline backend regression after the sound changes passed 364 tests
with 31 media skips.
Local voice, sound, animation, lip-sync and ComfyUI media responses now request
identity encoding and reject compressed transfer bodies before reading them,
so HTTP decompression cannot bypass their byte limits. The change is a local
service compatibility constraint; live interoperability is still unverified.
Fifty-one focused provider tests passed with one media skip; the added voice
compressed-response test also passed in the follow-up suite below.
ComfyUI upload, prompt-submission and history JSON reads now also require
identity encoding and stop at 2 MB. Twenty-five focused HTTP safety, provider
and reference tests passed, including oversized, compressed and cancelled
control responses. Only status reads receive automatic retry; submissions do not.
Ollama and ComfyUI availability checks also use bounded identity-encoded JSON
reads and report oversized responses as unavailable. Fifty-eight focused
provider, status, HTTP-safety and reference tests passed offline after this change.
The next full regression found one outdated buffered-client test double. It was
replaced with a streaming mock transport while retaining the same retry and
backoff assertions; 10 focused tests passed with one media skip. Full regression
subsequently passed 369 tests with 31 media skips. The status-read hardening
was tested separately afterward.

The complete offline backend regression after local status-response hardening
passed 369 tests with 31 skips. The dormant OpenAI and Runpod image adapters
now request identity encoding and reject compressed responses before reading
them; this limits decompression exposure but may affect provider compatibility.
Nineteen focused mocked tests passed with three media skips after that change.
Paid generation remains disabled and neither adapter was contacted live.

Local-service sound caches now gain a checksum baseline under the existing
cross-process lock. A later changed or missing entry returns a safe conflict
and requires a different seed instead of silently resubmitting. Legacy entries
are baselined on first access, which cannot establish their earlier integrity;
this does not lock the file throughout rendering. Offline tests cover mutation,
deletion, API recovery and explicit new-seed generation. The complete backend
regression passed 374 tests with 31 skips; no actual media rendering or live
provider calls were made. Frontend code did not change in this follow-up.

Next: continue the offline release audit, including unverified cache types and
recovery paths. Actual browser, provider, media and target-host acceptance and
the external hard billing cap remain explicitly deferred; paid adapters stay
disabled.

Character-reference cache entries now receive an integrity baseline, and the
worker verifies the copied bytes before publishing them. Damaged or missing
recorded entries require a new reference job rather than implicit regeneration.
The first baseline cannot verify a legacy entry's earlier integrity.
Schedule cancellation now atomically distinguishes future and queued jobs
using conditional updates; promotion also refuses stray occurrences belonging to a
paused, cancelled or otherwise inactive recurring series. Thirty-seven focused
offline scheduling and reference tests passed. Next: audit remaining recurrence
transitions and error recovery, then run the full offline regression. Live
provider, rendering and browser checks remain deferred.

The first full regression after the cancellation change revealed a test that
simulates a claim between reading and writing; cancellation was changed to
separate conditional updates and that race test passed without weakening it.
A subsequent full run exposed a newly added test leaving a recurring successor
scheduled in the shared test database. The test now cancels its series during
cleanup. A clean full regression is in progress; do not treat that earlier run
as passing.

The subsequent clean full offline backend regression passed 381 tests with 31
skips. Recurring resume now rejects damaged templates and missing approvals
without changing the paused state. After that regression, local animation and
lip-sync caches gained integrity baselines; altered or missing recorded clips
fall back without resubmitting. Twenty-nine focused simulated video and cache
tests passed, and another full regression is running. Legacy caches cannot be
verified before their first baseline, and media playback is not verified.
Next: finish the regression and continue the offline review of episode editor
and production recovery; preserve the deferred live-acceptance boundaries.

The full backend regression after animation-cache changes passed 385 tests with
31 skips. Draft scene preview now returns to an existing scene when the selected
scene is deleted; a simulated component interaction covers the selection and
updated image. The frontend production build and all 35 offline frontend tests
passed. Next: continue auditing editor mutations and cancellation/recovery paths;
real browser behavior remains deferred.

Switching completed jobs now remounts the rendered-scene preview so stale
scene state cannot appear under the newly selected job before its reads finish.
The frontend build and all 35 offline tests passed afterward. Next: audit
remaining action/recovery paths and stored output provenance; do not treat
simulated interactions as browser acceptance.

Episode export, timeline and scene-preview reads now reject symlinked output
files and output directories. Timeline JSON reads are capped at 10 MB and
invalid encodings return a controlled error. The checks do not prevent a local
process from changing files between validation and use; trusted local storage
remains required. The complete offline backend regression passed 388 tests with
31 skips. Next: continue reviewing episode output recovery and publishing
semantics, then address any actionable defects without running live media.

Workers now mark their own render-attempt directories and remove them on exit.
At startup, while holding the exclusive supervisor lock, they also remove
marked abandoned attempts. Unmarked directories, unexpected names and
symlinks are preserved; older unmarked attempts need manual review. Forty-four
focused worker/pipeline tests passed with ten media skips before a follow-up
failure-cleanup test was added. The full offline backend regression is running.
Next: finish the regression and continue auditing interruption recovery and
editor state without live media or provider calls.

The full offline backend regression after render-attempt cleanup passed 390
tests with 31 skips. Draft preview selection now follows a scene's timeline ID
across reordering and resets safely after deletion; unsaved legacy scenes with
no ID fall back to positional selection. The frontend production build and
all 35 offline frontend tests passed. Next: review error handling and recovery
for scheduled and edited work; live behavior remains unverified.

Recurring-schedule responses are now validated before replacing displayed
state. A failed or malformed refresh retains the previous list, reports it as
potentially stale, and disables its pause/resume/cancel controls until a valid
refresh. The frontend production build and all 36 offline tests passed.
Next: continue review of failed/uncertain mutations and cancellation paths.

Procedural silence and particle overlays are now generated and reused within
each render attempt instead of trusting shared cached copies. A simulated render
test checks that stale shared files are ignored; the focused test passes after
correcting its simulated measured duration. Sixty-seven earlier focused worker,
animation and pipeline tests passed with ten media skips. Full regression is
running. Next: finish regression and continue offline recovery review; no actual
FFmpeg generation or playback has been performed in this assignment.

The subsequent full offline backend regression passed 390 tests with 31 skips.
The latest frontend build and all 36 offline tests also passed. Next: audit
remaining restart and cache-management behavior and resolve actionable defects;
retain the live-testing and paid-provider restrictions.

Restart recovery now takes a SQLite write transaction before examining running
jobs, so API cancellation cannot be lost during requeue. Reference-job cancel
and retry use conditional status updates to avoid overwriting a claimed or
finalizing job; episode retry serializes its state and budget changes. Forty-six
focused offline recovery, recurring and reference tests passed, including
concurrent retries and cancellation. A full backend regression is running.
Next: finish the regression and continue auditing publication and user-facing
recovery; live tests remain prohibited.

The full backend regression after cancellation/retry fixes passed 395 tests
with 31 skips. Reference job responses now expose a pending cancellation flag;
the gallery labels it and disables repeat cancellation while the worker stops.
Ten focused backend reference tests, the frontend build and all 36 offline
frontend tests passed afterward. Next: continue auditing user-facing recovery
for long-running reference and episode operations.

Piper output and ComfyUI reference-image files now use bounded reads rather
than a separate size check followed by an unbounded read. Twenty-two focused
mock-provider tests passed. The immediately preceding full offline backend
regression passed 396 tests with 31 skips; it started before the ComfyUI read
follow-up, which was covered by the focused tests. No real provider was used.
Next: review provider and media recovery paths and rerun the full regression
after the next backend changes; Piper packaging remains unverified offline.

The subsequent complete offline backend run passed 397 tests with 31 skips.
Generated character-reference publication now verifies an existing
content-addressed illustration before recording provenance and refuses
symlinked or changed files. Eighteen focused reference tests passed after that
follow-up; the complete run preceded it. Next: audit preview-cache concurrency
and rerun the full regression. Provider and playback acceptance remain deferred.

Identical voice-preview requests now share a cross-process cache lock, avoiding
duplicate synthesis. Symlinked preview files are rejected and failed attempts
leave no temporary WAV. The lock files persist for safe cross-process use.
Forty-five focused offline voice, provider and reference tests passed after the
redaction test was updated to account for the lock directory. Full backend
regression is running. Preview-cache corruption detection and explicit
regeneration remain to be reviewed; real voice playback is deferred.

Voice preview caches now receive an integrity baseline and reject subsequent
changes or disappearance. A character-studio reset button clears only the
current preview under the same lock; pressing play creates it again. Legacy
previews are trusted only as a first baseline, and the actual voice service and
browser playback remain unverified. Thirty-two focused offline backend tests,
the frontend build and all 36 frontend tests passed. A full backend run before
the last error-handling refinement passed 402 tests with 31 skips; a fresh full
run is in progress. Next: complete that regression and continue checking
recovery and publication paths within the offline-only scope.

The fresh complete offline backend regression passed 403 tests with 31 skips.
The latest frontend production build and all 36 offline frontend tests passed.
Next: continue offline audit of user-visible mutation recovery and release
documentation; do not interpret mock results as live acceptance.

Character voice, provider, speed and description edits now use an optional
optimistic revision (migration 0056). The character studio submits revisions,
retains conflicting or uncertain drafts and offers explicit reload; legacy API
clients without a revision remain supported and do not receive conflict
protection. Targeted migration/backend tests passed 13 tests, and the frontend
build plus a simulated conflict/reload test passed. Full regressions remain to
run. Next: verify editor behavior and migration compatibility across the full
offline suites, then continue the remaining development audit.

The full offline backend regression after character revisions passed 405 tests
with 31 skips; the frontend production build and all 37 frontend tests passed.
The expanded populated-row migration assertion also passed. Next: continue checking character mutation and conflict
recovery, including legacy API behavior and saved-preview clarity.

Plan persistence now serializes character identity resolution with concurrent
plan saves and alias creation after Director work finishes. Offline concurrent
tests cover two chapter analyses naming the same speaker and alias creation
racing analysis; fifteen focused continuity tests passed. Character editor
coverage also verifies that malformed save responses retain and block a draft.
A complete backend regression is running. Next: finish regression and review
the remaining plan-edit and identity-recovery paths without live services.

The complete offline backend regression after identity serialization passed
407 tests with 31 skips. The character editor also handles malformed error
bodies without losing the draft; its focused test, frontend build and all 37
frontend tests passed. Next: review identity chronology and editor recovery;
live model, browser and media acceptance remain deferred.

Character Studio now identifies saved voice assignments shared with another
character or the narrator, using the effective configured provider. It does
not claim that different voice IDs sound distinct; actual speech remains
unverified. The frontend production build and all 38 offline tests passed.
Next: review remaining user-facing continuity and voice workflow gaps, then
continue offline acceptance preparation.

Archive now rejects a symlinked episodes root even when it points elsewhere
inside storage; the worker also refuses symlinked episode or attempt paths
before rendering. Eighteen focused storage, output and concurrency tests
passed. These checks do not protect against a local actor changing paths after
validation, so trusted local storage is still required. The full backend
regression is running. Next: finish regression and continue auditing safe
storage recovery and user-facing failure handling.

The full backend regression after storage-path changes passed 409 tests with
31 skips. The offline Director now recognizes explicitly tagged quoted thoughts
and preserves their named speaker; mixed thought/speech tags remain unassigned.
Indexed-provider tests confirm the model cannot overwrite these cases. Focused
Director tests passed; another complete regression is running. Next: verify
the regression and continue Director-fidelity review. Untagged or ambiguous
thoughts and real-model accuracy still require human review and live acceptance.

The full backend run after the initial thought-attribution change passed 416
tests with 31 skips. A follow-up handles tags introducing the next quotation
without incorrectly treating them as conflicts; 31 focused offline Director
tests passed afterward. Explicit thought speakers are also persisted as
characters with assigned voices in a simulated API test. Next: rerun the full
backend suite after this follow-up and continue the fidelity audit.

Explicit offline dialogue/thought attribution now accepts uppercase-initial
Unicode fantasy names, apostrophes and hyphens, and avoids treating lowercase
pronouns as character names. Forty-two focused Director/identity tests passed;
the complete backend regression is running. The rule still does not resolve
pronouns or untagged speakers, and model accuracy remains unverified. Next:
finish regression and continue reviewing source fidelity and ambiguity.

A follow-up also covers common decomposed accent marks without changing the
source spelling; 39 focused Director tests passed. The running full suite began
before this final Unicode follow-up, so rerun it afterward if no newer backend
changes supersede it.

The full offline backend suite before the final Unicode refinements passed 425
tests with 31 skips. Equivalent Unicode spellings now compare as the same
speaker, and both offline and indexed annotation paths avoid inventing
pronoun-named characters. Forty-eight focused Director/identity tests passed;
another full regression is running. Next: finish that regression and continue
the offline fidelity and recovery audit. No live services or media were used.

The full offline backend regression passed 431 tests with 31 skips. A final
pronoun-normalization follow-up was covered by 45 focused Director tests after
that run started. Next: continue source-fidelity and recovery review, then run
the full suite after subsequent backend changes.

Clearly tagged thoughts with pronoun or conflicting-name attribution are now
marked as thoughts without inventing a speaker; the Narrator remains assigned
until a user resolves the identity. Forty-eight focused Director tests passed,
and a full offline backend regression is running. Next: finish regression and
continue fidelity/recovery review. No real model or media tests were performed.

Continuity matching now uses NFKC normalization as well as case folding, so
canonically equivalent accented names match the same chapter-valid facts. A
focused test covers ranking among competing facts and exclusion of future
facts. Sixty-one focused offline continuity and Director tests passed before
the ranking fixture was expanded. A full backend regression is running. Next:
finish regression and continue reviewing chapter-scoped context behavior.

Story-fact entity linking and unlinking now serialize with fact edits and
deletion. A controlled concurrent test verifies that moving a fact earlier
cannot race a link into violating the entity's known-from chapter. Twenty
focused offline continuity tests passed. The full backend regression is
running. Next: finish regression and continue reviewing chronology and
interrupted-edit handling without live providers or media.

The full offline backend regression after the fact-link race fix passed 441
tests with 31 skips. The concurrency test was then refined to confirm the
competing request had started and passed again. The latest frontend build and
all 38 offline frontend tests passed. Next: continue reviewing chronology and
user-visible recovery; live acceptance remains deferred.

Rejected continuity proposals and proposals whose accepted fact was deleted can
now be explicitly reopened; an existing accepted fact prevents reopening.
Migration 0057 makes SQLite allocate future story-fact IDs without reuse, so a
reopened proposal cannot recreate a deleted fact with the same ID and revision.
The migration preserves existing fact/entity links and indexes in isolated
tests. IDs deleted before the migration cannot be reconstructed from existing
rows, and other revisioned record types still need the same identity audit.
Twelve focused backend tests and the frontend build/reopen component test passed;
an expanded migration assertion and full regression remain to run. Next:
complete those checks and review other deleted-record identity paths.

The subsequent identity audit found the same stale-editor risk for deleted
aliases, character reference items and overlap decisions. Migration 0058
extends future non-reused SQLite IDs to those records; existing rows and
references are covered by isolated migration tests. Previously deleted IDs
cannot be reconstructed during migration, and downgrading loses this new
guarantee. Focused checks are running, followed by full backend regression.

The full backend regression at migration head 0058 passed 446 tests with 31
skips. The proposal review UI now validates proposal and entity-suggestion
responses and reports unreadable mutation responses as potentially completed.
The frontend build and focused tests passed before the final validation
follow-up; full frontend checks are running. Next: finish those checks and
continue reviewing proposal recovery and chronology without live services.

The subsequent frontend production build and all 42 offline frontend tests
passed. Next: continue auditing review-state mutations and recovery; real
browser interaction and provider acceptance remain deferred.

Continuity proposals now have revision-checked accept, reject and reopen
actions (migration 0059), preventing delayed actions from a previous review
cycle from changing a reopened proposal. Deleting an accepted fact advances
the proposal revision. Legacy clients may omit the revision and do not receive
this protection. Thirteen focused backend/migration tests and the frontend
build plus all 42 tests passed before a final duplicate-click guard; full
regressions are pending. Next: run both suites and continue review recovery.

The complete backend suite at migration head 0059 passed 448 tests with 31
skips. Proposal cards now retain drafts and block stale actions if a refreshed
proposal has a newer revision; users can refresh proposals and explicitly
discard the old draft. The frontend production build and all 43 offline tests
passed. Next: continue reviewing recovery paths and status documentation; live
browser, provider and media acceptance remain deferred.

Entity recovery now searches for the just-created or possibly created name
when a link or creation response is uncertain, even if an unrelated search was
active. A simulated UI test covers that filtered-recovery case. The frontend
production build and all 45 offline tests passed. Next: continue reviewing
partial mutations and chronology; backend remains at migration 0060 and its
latest full offline run passed 450 tests with 31 skips.

The identity migrations were also exercised through an isolated downgrade to
0056 and upgrade back to head with linked data preserved. Continuity and
character editors now treat server errors on mutations as uncertain outcomes,
retain drafts and direct the user to refresh before retrying. Frontend checks
are running. Next: finish those checks and continue recovery review; do not
interpret simulated responses as live acceptance.

Mutation failure handling now preserves actionable server details while
warning that a server error can leave an uncertain outcome. Character and
continuity drafts remain protected until checked or reloaded. The frontend
production build and all 43 offline tests passed after this follow-up. Next:
continue reviewing recovery behavior and release readiness within the offline
scope; the latest complete backend run remains 448 passed with 31 skips.

Entity review now bounds and validates reads, distinguishes a successful entity
creation from an unconfirmed link, and blocks repeat creation after an unknown
outcome until an explicit refresh. Migration 0060 gives fact links non-reused
IDs; revision-aware unlink requests include the observed link ID and reject a
recreated link. Legacy unlink calls remain supported without that protection.
Focused API/migration and simulated UI recovery tests passed. The frontend
build and all 45 offline tests passed before the latest targeted UI follow-up;
the full backend regression is running. Next: finish the regression and rerun
the frontend suite, then continue review and recovery auditing.

The full offline backend regression at migration 0060 passed 450 tests with 31
skips. The latest frontend production build and all 45 offline tests passed;
the entity-review test also covers a failed link after creation, an unreadable
creation response, safe refresh, and unlinking with the observed link ID.
Inputs are disabled while the create/link action is pending to preserve drafts.
Next: continue reviewing review-state recovery and remaining offline gaps; real
browser, provider and media acceptance remain deferred.

Proposal cards now remain visible with selectable, read-only draft text when a
refresh reveals that another session reviewed them. Users can explicitly discard
the draft; a successful local review clears its own draft. The frontend build
and all 43 offline tests passed, including these state transitions. Next:
continue checking stale review state and recovery without live browser tests.

The full backend regression after the initial continuity-normalization change
passed 437 tests with 31 skips. A follow-up normalizes whitespace and avoids
reprocessing the chapter for every entity; 18 focused memory/entity tests
passed after it. Next: rerun the full suite after the next backend changes and
continue reviewing Director context and identity chronology.

Plan persistence now canonicalizes case and Unicode variants of the reserved
Narrator label and excludes it from scene character lists, avoiding spurious
character records. Thirty-nine focused identity, memory and Director tests
passed. The full backend regression is running. Next: finish regression and
continue reviewing chapter-scoped identity and plan-edit recovery.

The full offline backend regression passed 439 tests with 31 skips. Indexed
Director speaker grounding now uses the same normalized whole-name matching as
continuity, and Unicode variants of Narrator cannot be proposed as a character.
Forty focused Director, memory and identity tests passed after that follow-up;
another full regression is running. Next: finish regression and continue
reviewing source attribution and recoverable workflows without live tests.


Unicode overlap review now stores indexed normalized comparison keys through
migration 0061 while preserving original text; the migration backfills existing
facts and supports downgrade and re-upgrade. Studio overlap decisions submit a
pair signature under a serialized database write, rejecting a stale review after
facts or links change. Legacy API calls without a signature remain compatible
and unprotected. Focused tests passed, and the frontend production build passed;
a full backend regression and the existing Node suite are running. Next: finish
those checks and continue reviewing offline recovery and remaining backlog. Live
provider, browser, FFmpeg and deployment acceptance remain deferred.

Overlap decision reads now use a consistent SQLite snapshot. Reopening from
the studio compares both the displayed signature and decision under a write
lock; legacy requests without these fields remain unprotected, and matching
values cannot distinguish a change that was later reverted. The focused
continuity tests passed and the frontend built. The prior full backend run
passed 453 tests with 31 skips; complete suites are being repeated after this
follow-up. Next: finish those checks, then audit remaining recovery and editor
concurrency gaps. No live tests or paid requests were made.

The completed full backend regression after the review changes passed 453
tests with 31 skips; the frontend build and all 45 Node tests passed. A later
controlled concurrency test also passed, showing an edit waits for a review
write and the changed pair returns for review afterward. Next: audit stale
reopen decisions for change-then-revert (a persisted review revision would be
needed), then continue scheduler and editor recovery work. The concurrency test
was added after the full run and was run separately.


Migration 0062 adds monotonic overlap-review revisions. Reopening preserves an
internal review record and increments its revision, so stale actions cannot
overwrite a later review even after a decision changes back or is reopened.
The studio checks both fact signature and review version; legacy API requests
remain compatible without those guards. The focused backend checks and frontend
build passed, along with 45 Node tests; the full backend suite is running.
Next: finish regression and continue auditing offline recovery and editor
concurrency. Paid calls, live media, browser acceptance and deployment remain
deferred.

Recurring occurrence retries now reject paused, cancelled, failed, or expired
series; active and naturally exhausted series remain eligible. Snapshot errors
retain their more specific message. The 27 recurring tests and the 0062
migration round-trip test passed. A complete regression is running after this
change; the prior full run passed 456 tests with 31 skips before the scheduler
follow-up. Next: finish regression and continue scheduler recovery auditing.

The natural exhaustion retry case passed separately. A subsequent full run
reported 13 worker-related failures while another pytest process ran; an
affected test passed in isolation, but the cause is not yet established. A
full regression is being rerun without concurrent pytest processes. Do not
claim that run passed until its result is checked.

The standalone full run revealed that new recurring tests left retried jobs
queued in the session-wide test database; later worker tests consequently
claimed those jobs. The tests now cancel their retried jobs and active series.
Another full offline regression is running to verify the cleanup.

The isolated full regression passed 459 tests with 31 skips after fixing test
cleanup. A queued recurring occurrence whose approval expires now also marks
its active, paused or naturally exhausted series expired; cancelled series
are left cancelled. All 37 focused scheduling tests passed. A new full suite
is running after this follow-up. Next: finish regression and keep auditing
recurring recovery and worker state transitions.

The full offline backend regression after the queued-expiration change passed
460 tests with 31 skips. The frontend production build and all 45 Node tests
passed after the review-version UI changes. The earlier failing full run was
caused by the new tests leaving retry jobs queued; their cleanup was fixed and
the full suite now passes. Next: continue reviewing recurring recovery, stale
editor actions, and other unchecked PR backlog items; no live acceptance has
been performed.


Workspace refreshes now verify project, chapter and view before starting and
publishing, so a late action from an old view cannot invalidate or replace a
current refresh. Late style and project-creation responses cannot switch away
from a newly selected project; submitted chapter fields clear only if still
unchanged in the same project. Switching projects clears prior overlap cards.
The frontend build and 45 Node tests passed before the last small card reset;
a fresh frontend suite is running. Offline Director attribution now treats an
oversized apparent speaker name as Narrator while retaining the source text;
26 focused Director tests passed. A complete backend regression is running.
Next: finish regressions and continue auditing review and recovery paths; live
provider, media, browser and deployment checks remain deferred.

The full offline backend regression passed 461 tests with 31 skips after the
Director fix. A separate boundary test added afterward passed for a 200-character
speaker, and the 201-character fallback test passed. The latest frontend build
and all 45 Node tests passed after the navigation guards. Next: continue
reviewing stale navigation and the remaining offline backlog. No live tests or
paid requests were made.

Plan persistence now rejects scene character names longer than 200 characters
before saving. A focused test confirms earlier character creation in the same
failed transaction is rolled back and the plan revision is unchanged. Six
Director and plan-revision tests passed. Another full offline backend regression
is running after this follow-up. Next: finish the regression and continue the
remaining offline review and recovery backlog.

The full backend regression after scene-name validation passed 463 tests with
31 skips. Chapter-import completion now clears the submitted title and text
only when both still match, preserving an in-progress replacement draft. The
frontend build and all 45 Node tests passed. Next: continue auditing unresolved
offline development items and record live acceptance as deferred.

Late project creation and chapter-import completion now also compare the
selection generation, so navigating away and back to the same project does
not let an old response switch the workspace or clear a replacement draft.
The frontend production build and focused workspace snapshot test passed.
The latest full frontend run passed 45 tests before this last follow-up.
Next: continue auditing uncertain mutations and review/recovery behavior;
real browser and provider acceptance remain deferred.

Chapter-import draft clearing is now exercised with a delayed simulated
response: navigating away and back preserves the replacement draft, an
unchanged draft clears, and a failed import does not clear it. The latest
frontend production build and all 45 Node tests passed. The latest complete
backend regression remains 463 passed, 31 skipped. Next: investigate
uncertain creation outcomes and remaining offline recovery tasks.

Project creation now treats network errors, server errors and malformed
success responses as uncertain, retaining the draft and blocking another
creation until an explicit, valid library refresh. Definite client errors
do not trigger the guard. Simulated creation/reconciliation tests cover
response loss, malformed data and refresh failures. The frontend build and
all 46 Node tests passed; the latest full backend regression remains 463
passed, 31 skipped. Next: apply the same recovery audit to chapter import
and other duplicate-prone mutations without live tests.

Pasted chapter and multi-file imports now block duplicate-prone retries after
network errors, server errors or malformed successful responses until an
explicit validated chapter-list refresh. The guard is scoped per project,
preserves pasted drafts, and clears file selection so a user can reselect
after recovery. Definite client errors do not block retry. Simulated tests
cover the guard and reconciliation; the frontend build and 47 Node tests
passed. These guards exist only in frontend memory: browser restart or a crash
can lose the uncertainty state. Next: design durable idempotency/recovery for
project and chapter creation, preserving backward compatibility and without
introducing automatic retries; live browser acceptance remains deferred. The
latest full backend regression passed 463 tests with 31 skips.

Migration 0063 adds transactionally committed operation receipts for keyed
project creation and single/batch chapter imports. Same-key, same-content
requests replay the original records; mismatched use returns 409, and a 404
receipt never proves an operation has failed because it may still be running.
Concurrency, rollback, scoped reuse, batch and migration tests passed in
isolated simulated requests. Legacy clients remain supported without keys.
The studio does not yet send or persist keys; its existing in-memory guards
remain vulnerable to restart. A full backend regression is running. Next:
finish that regression, then connect persisted operation identities and safe
receipt reconciliation in the UI, including incomplete operations and reloads.
Downgrading 0063 removes receipt history and must not be presented as safe
idempotency across downgrade.

The complete offline backend regression at migration 0063 passed 469 tests
with 31 skips; the receipt endpoint now marks both committed and missing
responses `no-store`, covered by focused tests. Studio creation and import
requests now persist only operation UUIDs and scopes in browser local storage
before dispatch and send them as idempotency keys. On reload, pending creation
is blocked until the receipt and refreshed records are checked. A missing
receipt is not treated as failure; an explicit forget control warns that the
original operation may still complete and a retry may duplicate it. Storage
errors before dispatch prevent the request; lost browser storage, concurrent
tabs, manual forget and downgrade cannot guarantee recovery. The frontend
build and all 48 Node tests passed using fake storage and requests. Browser
behavior and real deployment remain unverified. Next: audit receipt lifecycle,
repeat backend regression after the no-store follow-up, and test frontend
reconciliation through simulated delayed-response scenarios.

The latest frontend regression passed 49 Node tests, including a simulated
lost response, app reload, receipt check and reconciliation without a second
submission; operation storage contains no project title or chapter text.
A focused single-file replay test passed. A complete backend regression is
running after the receipt cache-control and single-file follow-ups. Next:
finish regression and continue auditing receipt rollback, pending recovery
and other incomplete offline tasks.

The latest complete backend regression passed 470 tests with 31 skips after
the receipt cache-control and single-file replay changes. All 49 frontend
Node tests passed, including simulated lost-response/reload reconciliation;
the most recent production frontend build passed. Next: continue auditing
creation receipt lifecycle, particularly storage loss, concurrent tabs and
non-replayable or failed operations, then return to remaining offline PR
backlog. Browser, provider, media and deployment acceptance remain deferred.

Receipt failure injection confirms that failure to record a receipt rolls back
the associated project creation. Missing receipts now carry an explicit code
and `no-store`; the frontend refuses to treat an unrelated 404 as a missing
receipt. Timed API reads use `no-store` so reconciliation does not rely on
a cached list. Seven focused backend receipt tests, the frontend build, and
all 49 Node tests passed. A backend regression started before the last small
receipt response change is running; repeat it afterward for the final state.
Next: finish that regression and continue reviewing receipt recovery and
remaining offline development.

Pending creation cancellation now writes a tombstone under the same SQLite
write lock used by creation. A delayed keyed request cannot create records
after cancellation; if creation already committed, cancellation returns a
conflict and the UI requires receipt reconciliation. An abandoned receipt can
be recovered after another lost response or reload. Focused tests cover both
race orders and a delayed batch import; 13 backend tests, the frontend build
and all 49 Node tests passed. This supersedes the earlier unsafe-forget note;
browser storage loss, simultaneous tabs, unkeyed legacy clients, proxy header
stripping and downgrade remain outside the guarantee. Next: rerun the full
backend regression and continue auditing recovery and the offline backlog.

The full backend regression after atomic pending cancellation passed 474 tests
with 31 skips. The latest frontend build and 49 Node tests passed; a later
focused test also confirms that failure to clear browser storage after either
a successful creation or definite rejection leaves the recovery key pending.
The studio validates that all receipt IDs appear in refreshed records before
clearing a committed operation. Next: continue offline review of durable
creation and remaining production backlog; live browser/provider/media and
deployment acceptance remain deferred.

A local dependency consistency check passed (`pip check` and offline
`npm ls --depth=0`); this is not a vulnerability audit or proof of image
reproducibility. The latest backend regression passed 474 tests with 31 skips.
The latest frontend build and all 49 Node tests passed after atomic operation
cancellation and receipt reconciliation. Next: continue offline security and
recovery auditing, including limitations on concurrent browser tabs; no
provider, media, browser or deployment acceptance was performed.

Migration 0064 adds an internal operation marker to newly keyed projects and
chapters. Receipts now reject a deleted record or a reused numeric ID rather
than returning unrelated data. Markers are omitted from API responses. Receipts
created before 0064 lack verifiable markers and fail closed with 410; they need
manual review. Twenty-five receipt/migration tests and a subsequent 12-test
receipt run passed, including reused project and chapter IDs. Downgrading 0064
removes bindings and does not preserve recovery guarantees. Next: run the full
backend regression at 0064 and continue offline recovery auditing.

The complete offline backend regression at migration 0064 passed 477 tests
with 31 skips. The latest frontend production build and all 49 Node tests
passed; focused tests also cover storage cleanup failures and receipt-list
validation. Pre-0064 committed receipts remain unverified and require manual
review; the current UI intentionally does not clear them automatically. Next:
provide a safe explicit recovery path for such legacy receipts, then continue
the remaining offline production backlog. No live acceptance was performed.

Unverifiable pre-marker or missing-record receipts now have an explicit manual
review path: the studio first refreshes the relevant list and warns that
releasing can permit duplicates. The backend accepts the acknowledgement only
when the receipt is actually unverifiable, then leaves a tombstone preventing
a delayed request with that key. Verifiable committed receipts cannot use this
path. Sixteen focused backend tests, the frontend build and all 49 Node tests
passed. Next: run the complete backend regression and continue auditing
remaining offline requirements; real browser, provider, media and deployment
acceptance remain deferred.

The complete offline backend regression after explicit legacy-receipt review
passed 478 tests with 31 skips. The frontend build and 49 Node tests passed;
a later focused test also covered a lost response to manual resolution. The
manual release is deliberately user-driven and can permit a duplicate if the
original record already exists; the old operation key remains tombstoned.
Next: continue reviewing browser-tab coordination and the remaining offline
production backlog. Live browser/provider/media and deployment acceptance
remain deferred.

Reference-card edits now treat server conflicts and uncertain responses as
blocked until an explicit successful reload; a stale or failed reload cannot
discard the draft. Reference-sheet starts with an uncertain response are
blocked until the job list is refreshed. Simulated tests cover failed and
successful refreshes; the frontend build and all 49 Node tests passed. This
start guard is still in-memory and a refresh can race an in-flight start, so
it does not yet provide durable idempotency. Next: extend operation receipts
to reference-sheet jobs and connect persisted recovery before claiming that
gap closed. The latest backend regression remains 478 passed, 31 skipped.

Migration 0065 extends keyed creation receipts and internal identity markers to
reference-sheet jobs. The studio persists the operation ID, reconciles a
confirmed job even if it has fallen outside the recent-job list, and can
atomically cancel an unresolved start before retry. Legacy unkeyed job starts
retain their previous behavior. Forty-two focused backend tests (before the
latest reused-ID test), the frontend build, and focused simulated UI recovery
tests passed. Next: finish reused-ID checks, run full offline regressions, and
audit reference-job retry recovery. No live provider or browser test was run.

Reference-job history now supports bounded, character-scoped pagination. The
studio displays loaded older jobs for review and keeps them view-only; it
preserves prior recent pages when polling shifts the list. API pagination,
concurrent keyed reference starts, simulated delayed-response recovery and a
simulated older-history interaction passed. The preceding complete backend
regression at 0065 passed 482 tests with 31 skips before the latest pagination
follow-up; 14 focused backend tests passed afterward. The frontend build and
49 Node tests passed, followed by a focused history UI simulation. Next: run
full regressions on the final state, then audit reference-job retry recovery
and the remaining offline backlog. No browser or provider acceptance was run.

Reference-job responses and historical pages are now validated against the
selected character, and pagination cursors are bounded to SQLite's integer
range. Simulated UI tests cover delayed start recovery, page loading, and
wrong-character responses. A full backend regression is running after these
changes; the prior complete run at 0065 passed 484 tests with 31 skips.
Next: finish the regression and continue auditing uncertain retries and other
offline backlog items.

ComfyUI reference-sheet generation now records a pending marker immediately
before provider invocation. An uncertain submission cannot be resubmitted by
retrying the same job; a validated cached result clears the marker. Cancellation
before a provider slot leaves retry available. The marker is conservative and
a failure after it is written may need a user to check the local service and
start a new job. Thirty-two focused backend tests passed with simulated
providers. Next: run complete backend regression after this change, then audit
other uncertain image submissions and retry paths. No live tests were run.

ComfyUI scene-image submissions now use the same conservative pending-marker
rule as reference sheets. An uncertain submission is not repeated by retrying
the same cache key; the user can check the local service and select the scene
for regeneration in a new job. Successfully cached images remain reusable.
Cancellation before the provider slot does not leave a marker. Twenty-three
focused backend tests passed with simulated media and providers. The earlier
full regression passed 486 tests with 31 skips before this scene follow-up.
Next: run the full backend suite, then continue auditing other uncertain
provider submissions. No real ComfyUI or FFmpeg request was made.

Local HTTP voice segment and preview requests now retain pending markers on
uncertain outcomes. Repeating the same segment or preview does not resubmit;
users must check the service and explicitly regenerate the segment in a new
job or reset the preview. A preview reset can permit another request while the
service still runs, so the UI explains that risk. Thirty-six focused voice and
image recovery tests and the frontend build passed using simulated providers.
The prior full backend regression passed 488 tests with 31 skips before the
latest scene and voice marker follow-ups. Next: run full regressions and audit
remaining provider retry paths. No live services or FFmpeg were used.

Animation and lip-sync markers are now created after acquiring provider slots,
so cancellation while waiting does not falsely mark a submission uncertain.
A validated cached clip clears a leftover marker from a prior interrupted
publication. Simulated tests cover both slot-cancellation paths, cached-clip
recovery, uncertain submissions and audio/image reuse; 57 focused tests passed.
The previous full regression passed 490 tests with 31 skips before these
follow-ups. Next: repeat the full backend regression and continue the offline
provider recovery audit. No real provider or media operation was performed.

The latest complete offline backend run passed 493 tests with 31 skips. Forty
subsequent focused tests passed, including validated cached image, voice,
animation and lip-sync assets with leftover pending markers, plus cancellation
before a provider slot. The most recent frontend production build passed.
Next: continue the offline provider and long-running recovery audit; browser,
provider, actual media and deployment acceptance remain deferred.

A focused local-voice test also confirms cancellation before the provider slot
leaves no pending submission and permits a later retry. Nine simulated voice
provider tests passed. The last full backend run remains 493 passed with 31
skips before the latest test-only follow-up. Next: audit retry behavior for
reference job control and other remaining offline provider paths.

Migration 0066 adds keyed reference-job retries with a latest-retry marker.
A repeated key returns the same job instead of requeueing a later failure; a
later retry makes the earlier receipt unverifiable rather than silently
misattributing it. Pending retry keys survive studio reloads and can be
reconciled or atomically cancelled; old unkeyed clients remain compatible.
Fifty-two focused backend tests, the frontend production build, and simulated
pending-retry recovery tests passed. The prior complete backend regression
was 493 passed, 31 skipped before the retry changes. Next: run full backend
and frontend regressions and continue the remaining offline backlog. Browser,
provider, actual media and deployment acceptance remain deferred.

The complete offline backend regression after migration 0066 passed 497 tests
with 31 skips. Timeline form and graphical editors now reject incomplete or
non-finite numeric edits instead of serializing them as null; intentional
blank optional values still clear their fields. The same protection covers
character reference chapter boundaries, continuity review and manual fact
boundaries, aliases, character speaking rate, and image-count limits. Offline
component tests verify both rejection and deliberate clearing. The complete
frontend suite passed 51 tests; subsequent targeted tests passed after the
manual fact and image-count follow-up. Frontend production build was rerun.
Next: audit the remaining numeric generation and scheduling inputs and add
regression coverage, then continue offline backlog. Live providers, real media,
browser and deployment acceptance remain deferred under the current instruction.

Animation allocation now requires non-empty finite values within configured
ranges; clearing a budget or assumed price cannot silently turn it into zero,
and edits revoke prior approval. Recurring schedule and sound controls reject
non-finite numeric edits, and malformed edits cannot clear saved planning rates.
The frontend build and all 51 offline component tests passed, including new
coverage for animation approval invalidation and rate-draft preservation.
Next: audit uncertain recurring-series creation and numeric input editing
usability, then continue the offline backlog. No live tests were run.

Migration 0067 binds recurring-series creation to durable keyed receipts.
Creation replay returns the same series, conflicting content is rejected,
and a pending request can be atomically abandoned. The studio persists only
recovery IDs and scopes, blocks another creation while uncertain, and verifies
the exact series after reload; missing or unverifiable receipts need explicit
resolution. Forty-nine focused backend migration/recurrence tests and all 52
frontend tests passed, including simulated lost-response and cancellation
recovery. A complete backend regression is running. Next: inspect recurring
control actions for uncertain outcomes and continue numeric editing usability.
No provider, browser, real rendering, or deployment test was performed.

The complete offline backend regression after migration 0067 passed 501 tests
with 31 skips. The complete frontend suite passed 52 tests and the production
build passed. Animation estimate responses now require a matching plan revision
and valid allocation fields before an approval can be offered; malformed data
is reported rather than rendered. Next: audit uncertain recurring control
requests and improve required numeric-field editing without allowing accidental
null or zero values. Live acceptance remains deferred.

Migration 0068 adds revision-fenced recurring-series controls. Worker and API
state changes advance the revision; the studio sends its displayed revision and
refreshes after a failed or uncertain control response. Legacy control clients
without expected_revision remain supported but are not fenced. Required interval,
count, sound duration and seed fields accept editable blank drafts while blocking
submission until valid. The offline regression passed 503 backend tests with 31
skips, 53 frontend tests, and the frontend production build. Migration upgrades
and downgrades preserve existing series and occurrences. Next: continue improving
required numeric draft usability in timeline editors, and audit other recurring
control races. Live acceptance remains deferred.

Character speaking speed now supports a blank editing draft while preventing
invalid saves; reload restores the saved rate. Planning estimates validate the
category set, revision, amounts, completeness and subtotal before display.
Animation allocations validate mode, identity, unique scenes, totals and
configured limits before approval. The frontend production build and all 54
frontend tests passed. The prior complete backend regression remains 503 passed
and 31 skipped; no backend code changed in this increment. Next: continue timeline
numeric editing and the remaining offline roadmap. Live acceptance is deferred.

Timeline pre-save validation now checks editable speech, sound, music,
transition and animation numeric bounds, explicitly invalid nulls, and malformed
scene/track structures while preserving schema defaults for missing legacy
fields. The implementation plan now distinguishes delivered later-phase
features from remaining verification and unavailable providers. All 57 offline
frontend tests and the production build passed. The last full backend run was
503 passed, 31 skipped; this increment changed no backend code. Next: continue
required numeric draft usability and recovery audit; live acceptance remains
outside the current authorized test scope.

After the application audit, the scene editor now highlights dialogue assigned
to Narrator and offers an explicit previous-dialogue-speaker suggestion within
the same scene. The user must choose it; the Director still leaves ambiguous
speech unassigned, so this is review assistance, not an automatic attribution
quality claim. An offline regression uses the original sample and tests the
review action without changing its spoken text. The frontend production build
and all 58 frontend tests passed; 29 focused Director tests passed, plus the
sample regression. Prior full backend regression: 507 passed, 31 skipped.
Next: continue the offline implementation roadmap in docs/REMAINING_DEVELOPMENT_PLAN.md;
real provider, rendering and full acceptance remain deferred.

Added an isolated, bounded EPUB reading-order preview for up to 100 candidate
sections and 2,000,000 characters. The studio permits reviewing/editing and
selecting up to 20 candidates per atomic, keyed chapter import; section
boundaries are explicitly not claimed to be chapter boundaries. Existing single
file and multi-file imports remain unchanged. Preview text is not persisted
until import, and recovery stores only operation identity. Offline tests cover
reading order, non-linear sections, scripts, encrypted archives, bounds, atomic
conflicts, duplicate keys, malformed/wrong-novel responses and lost responses.
The full offline backend regression passed 511 tests with 31 skips; all 59
frontend tests and the frontend production build passed. The documentation and
illustrated manual identify the new control as added after the audit screenshots;
no live model, browser acceptance or actual media rendering was performed.
Next: improve chapter candidate review for books with more than 100 EPUB spine
sections and continue the remaining development roadmap.

The EPUB review path now handles up to 500 bounded reading-order sections and
4,000,000 characters, with a paged interface, selection across pages, retained
unselected candidates, explicit split/merge/reorder controls, safe refresh
handling, and prevention of episode-number reuse between successive batches.
Split/merge tests cover exact restoration, Unicode surrogate boundaries,
reordering, stale clicks and paragraph separation. Narrator-assigned dialogue
is now flagged near the top of Episode Studio as well as in the scene editor;
the user explicitly reviews any suggested speaker. The complete offline backend
regression passed 512 tests with 31 skips, and all 60 frontend tests plus the
production build passed. No live-provider, browser-acceptance or media test was
run. Next: continue editor numeric draft usability and the remaining product
roadmap; external provider caps and real end-to-end acceptance remain open.

Required timeline numeric inputs now keep incomplete local drafts and report them
synchronously: saving, generation, draft preview, structural rearrangement and
navigation are blocked until correction or an explicit plan reload. Stable item
keys prevent drafts following a different scene or segment. This is covered by
offline component tests, not browser acceptance. The image-attempt approval and
manual continuity chapter range now accept editable blank drafts but reject
missing, non-integral or out-of-range values before submission. EPUB review also
supports reordering and text-preserving split/merge, retaining unselected
sections between batches. The most recent full backend regression passed 512
with 31 skipped; frontend regression was 62 passed before the latest range test.
Next: run frontend regressions, keep documentation synchronized, and continue
remaining offline roadmap work. Paid provider, real model and media acceptance
remain open.

Optional timeline numbers now use the same guarded draft mechanism as required
numbers: a deliberate blank clears an optional value, while a browser bad-input
state blocks save and generation instead of silently retaining or clearing the
previous value. The image-attempt limit and manual fact chapter range also
validate editable drafts before action. Narrator-assigned dialogue is highlighted
both above the plan and in its scene. The latest frontend build and all 63
frontend tests pass; the latest full backend run passed 512 with 31 skips.
No live browser acceptance, AI provider call or media render was performed.
Next: continue remaining roadmap work, including chapter organization after
import without breaking chapter-indexed continuity and historical snapshots.

EPUB candidate review now permits an optional starting episode number at or
above the next available number; invalid browser numeric drafts block import
rather than silently using a prior value. Documentation and the illustrated HTML
and PDF manual reflect the control; the audit screenshots predate it. All 63
offline frontend tests and the production build passed. A new offline continuity
regression exercises reviewed injury corrections across chapters 1–200 and
novel isolation; all 15 story-memory tests passed. The regenerated 20-page PDF
was rendered and visually inspected, and its 16 embedded screenshots loaded.
The previous full backend regression passed 512 tests with 31 skipped. No paid
provider, live integration, application browser acceptance or media rendering
was performed. Next: continue the roadmap, especially source fidelity, safe
chapter chronology changes, recovery and independent real-world acceptance.

Character alias chapter inputs now block adding or saving when a browser reports
an incomplete numeric draft, or when the chapter is fractional, out of range or
nonpositive. The optional blank remains supported. Offline component regression
covers both new and existing aliases; all 63 frontend tests and the production
build passed. No live providers, app browser acceptance or media rendering were
used. Next: continue auditing other chapter-indexed editors for the same class of
invalid-draft and chronology errors, then address remaining roadmap work.

The project now resides at /Users/cesarBlue/NovelStudioAI, separate from AEON,
and uses the existing NovelStudio GitHub main history. Local virtual-environment
launchers, generated episode manifests and setup guides were updated for the new
path; the local database and assets remain ignored by Git. This development pass
added reviewable UTF-8 TXT heading and PDF page previews, source-preserving TXT
splits, bounded isolated PDF parsing, Unicode-aware preview limits, and guards
for invalid chapter dates and cost drafts. Unsaved plans now block navigation and
reanalysis; analysis checks the saved revision and preserves newer local edits.
The last full offline backend suite passed 522 with 31 skipped before the move;
65 frontend tests and the production build passed. After the move, focused
backend and frontend tests and the frontend build passed again. No paid provider,
application browser acceptance or actual audiovisual rendering was performed.
The original product roadmap and real acceptance work remain incomplete.

Continued development in /Users/cesarBlue/NovelStudioAI: Episode Studio now
compares preservation-mode plan text with its source, normalizing whitespace and
removing quotation marks. It warns on differences and does not claim to validate
speakers or meaning. PDF preview groups pages after clear headings, reports pages
with no extractable text, and never groups across such gaps. Chapter previews now
require import or explicit discard before leaving the workspace or replacing a
file. A native offline backup/restore command snapshots the SQLite database and
storage, verifies archive contents and checksums, refuses overwrite, and holds
the worker lock. The API and other writers must still be stopped; archives are
unencrypted, external databases/models are excluded, and Docker-volume recovery
is not verified. The full offline backend suite passed 541 with 31 skipped;
12 archive tests passed separately, including tests added after that suite was
collected. All 67 frontend tests and the production build passed. The illustrated
manual was regenerated and its 20 pages inspected. No live provider, browser
acceptance, or actual audiovisual rendering was performed. The broader product
roadmap and independent real-world acceptance remain incomplete.

The storage archive now rejects runtime SQLite sidecars, unsupported compressed
entries, malformed manifests, symlinked inputs, and existing output destinations;
18 focused synthetic archive tests pass. The latest full offline backend run
passed 547 tests with 31 skipped, and the latest frontend regression passed 69
with the production build. Settings now validates storage measurements, keeps the
last valid result after an invalid response, and prevents overlapping requests.
The tool still requires all non-worker writers to be stopped and does not verify
database-to-asset references or Docker volume restoration. No live provider,
application browser acceptance, or audiovisual rendering was performed.

The offline archive was hardened further: it verifies core SQLite tables,
rejects portable-path collisions, device names and runtime sidecars, and marks
an incomplete restore so the application refuses to open that storage. Marker
creation and publication failure paths preserve existing user data. The latest
stable full offline backend run passed 567 tests with 31 skipped; 37 focused
archive tests passed after the final marker-creation change. The latest full
frontend run passed 69 tests and its production build passed. These do not
verify provider interoperability, actual media rendering, browser acceptance,
or a Docker-volume backup/restore. Remaining work is tracked in
`docs/REMAINING_DEVELOPMENT_PLAN.md`; the product is not complete.

The offline Director now recognizes a limited set of explicit delivery adverbs
and additional speech verbs, without adding spoken emotion instructions. A tag
introducing the next quotation no longer assigns the preceding untagged quote;
conflicting tags remain unassigned. Focused Director tests passed 69 cases. The
latest full offline backend suite passed 583 tests with 31 skipped; the latest
archive-only run passed 39 tests after one additional restore check was added.
The latest frontend suite passed 69 tests and its production build passed. The
manual was regenerated and visually inspected. No live provider, application
browser acceptance, or audiovisual rendering was performed. Real-world quality,
provider support, enforced paid budgets and remaining roadmap work are open.

The offline Director now handles unmatched opening quotation marks without
quadratic rescanning, preserves their text, and rejects chapters requiring more
than 5,000 speech and narration segments with a clear split-chapter error and no
partial saved plan. Explicit speech and thought tags remain conservative around
ambiguous neighboring quotations. The full offline backend suite passed 587 tests
with 31 skipped; the boundary and no-partial-character checks passed separately.
The latest full frontend suite passed 69 tests and the frontend build succeeded.
The 20-page manual was regenerated and inspected. No live provider, application
browser acceptance, or audiovisual rendering was performed. The broader roadmap
and real-world acceptance remain incomplete.

New plan saves and new job preparation now enforce the same 5,000-segment
limit as offline analysis, while historical plans remain readable. A batch with
an oversized historical plan rolls back without creating partial jobs. The
frontend checks the same limit before saving. The full offline backend suite
passed 589 tests with 31 skipped; the additional batch rollback test passed in a
focused run. All 70 frontend tests and the production build passed. The manual
was updated and inspected. Existing queued jobs are unchanged. No live provider,
application browser acceptance, or audiovisual rendering was performed.

Offline backup verification now includes a populated synthetic project read back
through the application models and a restored 0001 database upgraded to the
current migration without changing its source. All 41 archive tests pass. This
is not a real-library, clean-host, or Docker-volume restore verification.

Settings now offers a bounded, read-only check of database references to image,
sound, novel music and completed-job primary output files. Missing, unsafe and
inaccessible paths are reported; media content and other job artifacts are not
verified. The full offline backend suite passed 595 tests with 31 skipped, all
72 frontend tests passed, and the production frontend build succeeded. The
manual was regenerated and its 20 pages visually inspected. No live provider,
application browser acceptance, or audiovisual rendering was performed. Real
media, provider interoperability, paid-budget guarantees, clean-host recovery
and the other roadmap acceptance criteria remain open.
