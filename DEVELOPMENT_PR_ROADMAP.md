# Remaining development: deliverable PR roadmap

Status: 2026-12-20. This roadmap covers development still needed for the original NovelStudio AI request and supplements `REMAINING_PR_PLAN.md`. Our recent conversation numbered the timeline, editor, sound and mixing work PRs 3–6; the numbering below continues at PR 7 and does not imply any GitHub pull requests were opened. Earlier numbered plans in `PHASE_2_PR_PLAN.md` use a different numbering scheme.

Each PR should be independently reviewable, keep the application runnable, preserve saved novels, historical revisions, jobs and exports, and include migrations for persistent schema changes. Automated tests must block paid and external calls, use synthetic fixtures, and identify mocks honestly. Credentials stay on the backend. The user's instruction to skip live tests remains in force: offline tests and simulated media/provider calls are in scope; browser, provider, FFmpeg render/decode and paid-account acceptance are recorded as deferred, not reported as passed. Never enable a paid integration until an enforceable approved budget is demonstrated. A provider whose billing cannot be capped remains unavailable.

## PR 7 — Continuity alias resolution and review

**Progress:** Chapter-scoped alias migration, ranked chapter-valid entity suggestions, explicit proposal linking and chronology tests are implemented. Existing undated aliases require a known-from chapter before plan resolution. Live semantic quality and browser interaction remain unverified.

**Deliverable:** Suggest candidate character and story-entity links for extracted subjects using normalized names and aliases, with deterministic ranking, ambiguity and conflict indicators, source evidence and chapter ranges. Users must explicitly select or reject candidates; do not merge entities automatically. Preserve reviewed decisions and reopen them when relevant evidence changes. Never expose future facts or aliases as historical knowledge.

**Offline acceptance:** Tests cover Unicode/case variants, conflicting aliases, same-name entities, novel boundaries, chapter boundaries, repeat extraction, changed evidence and immutable prior decisions. UI tests exercise suggestions and manual selection using mocked data.

**Dependencies:** Existing continuity facts, entities, profiles and proposal review. Live semantic extraction quality is a separate deferred check.

## PR 8 — Timeline and mixing hardening

**Progress:** Preflight checks now reject known impossible incoming transitions before a job starts; media-duration probing rejects nonfinite/invalid values and timeouts. Offline tests cover timing, snapshots and recovery; FFmpeg decode and levels remain unverified.

**Deliverable:** Harden the recently added v3 visual cuts, overlapping music, scene overlaps, ducking and gain paths. Resolve compatibility, timing, audio normalization, subtitle, cancellation and recovery defects found by offline graph and worker tests. Preserve v2 behavior and historical job snapshots; surface impossible timing before generating assets where possible, then enforce measured-speech safety in the worker. Clearly mark actual results as measured and estimates as estimates.

**Offline acceptance:** Tests cover old documents, concurrent revision saves, mixed cut/crossfade boundaries, silence and short scenes, missing assets, gains, clipping guard configuration, music clips across boundaries, cancellation and retries. Test commands/filter graphs with simulated FFmpeg; no simulated result is represented as decoded media.

**Dependencies:** Existing PRs 3–6. Real FFmpeg decode, output-level and synchronization acceptance remains deferred.

## PR 9 — Multitrack editing and previews

**Progress:** A keyboard-selectable graphical timeline with durable-ID selection, within-track dragging and editable starts complements form controls. An approximate browser draft preview schedules uploaded cuts, sound and music clips alongside local browser speech. Server-render and state tests pass; browser interaction, playback and production-equivalent timing remain unverified.

**Deliverable:** Complete an accessible episode editor for supported tracks, including a keyboard-operable graphical timeline alongside form controls, scene ordering, asset selection, item placement, gain/fades, revision conflict recovery and clear validation. Provide an inexpensive scene preview of the saved or clearly identified draft that does not call generative video. Preserve advanced JSON and existing exports.

**Offline acceptance:** Component and mocked-API tests cover adding, moving and removing track items, keyboard controls, save/reload, stale revisions, invalid timing, preview states and immutable queued snapshots. Empty, unavailable and loading states have no dummy controls.

**Dependencies:** PR 8. Browser interaction and playable preview verification remain deferred.

## PR 10 — Mocked end-to-end production and recovery

**Progress:** A simulated two-chapter API/worker test covers chapter-valid references, v3 edits, revision conflicts and snapshots, selective regeneration, interruption/retry and export paths. All media bytes are simulated and are not playable artifacts; browser and decode acceptance remain deferred.

**Deliverable:** Extend the original two-chapter workflow to exercise reviewed continuity, chapter-valid references, timeline edits, selected sound/speech/image regeneration, a simulated interruption and retry, and export metadata. Use one isolated database and storage root; record fixture/provider provenance. Test the entire request-to-job path without paid services or real media execution.

**Offline acceptance:** Automated integration tests prove future facts/references are excluded, saved job snapshots remain immutable, selected assets alone are regenerated, checkpoints survive failure, errors are recoverable and MP4/MP3/SRT output paths and metadata are correct under a simulated renderer. Do not call simulated files playable.

**Dependencies:** PRs 7–9 and existing reference conditioning. Browser-driven acceptance and actual decoded artifacts remain deferred.

## PR 11 — Durable provider-attempt and usage foundations

**Progress:** Durable multi-category attempts, immutable approval identities, conservative atomic reservations, known/unknown charge accounting, Runpod migration/bridging, non-resumable OpenAI image intent, and simulated concurrency/recovery tests are implemented. Future provider adapters must integrate the generic ledger; confirmed invoice retrieval is not implemented.

**Deliverable:** Generalize provider attempt records, idempotency and job checkpoints across provider categories. Track estimated, reserved, confirmed and unknown costs separately, including cancellation, concurrent requests, failed submissions and uncertain outcomes. Add migrations and a per-episode/monthly budget policy; never silently retry an uncertain billable request. Keep paid calls disabled.

**Offline acceptance:** Fake-provider tests cover concurrent reservations, stale approvals, crash/restart, duplicate callbacks, partial responses, uncertain charges, cancellation and no-budget configurations. No paid credentials or network calls in tests.

**Dependencies:** Existing budget ledger and job system. This PR alone does not claim a provider-side spending guarantee.

## PR 12 — Enforceable paid-provider integration

**Progress:** Capability reporting and fail-closed paid gates are implemented. OpenAI documents delayed enforcement and Runpod documents account-wide hourly/worker-based billing; neither establishes the strict per-episode ceiling here. Provider activation and live acceptance remain blocked until a qualifying provider and account demonstrate enforceable controls.

**Deliverable:** Select and implement at most one paid provider only if its documented controls and account configuration demonstrably enforce the user's episode and monthly hard ceilings, including concurrency, idle costs and uncertain failures. Add conservative pricing configuration, cost estimate/approval UI, reconciliation and fail-closed capability checks. If no provider can enforce those requirements, deliver the capability/status changes with paid calls disabled and mark provider activation blocked.

**Offline acceptance:** Simulated provider and billing tests prove fail-closed behavior and correct reservation/reconciliation for accepted, failed, delayed and uncertain operations. Confirmed charges are shown only when sourced from trustworthy provider usage or billing evidence.

**Dependencies:** PR 11 and a qualifying provider/account. Actual provider acceptance and approved spend are separately deferred; absence of enforceable controls is a blocker, not permission to weaken the ceiling.

## PR 13 — Director provider and production-plan fidelity

**Deliverable:** Finish provider-independent Director interfaces and one additional authorized LLM integration where budget controls permit. Validate structured responses, source-text preservation and optional abridgement, attribution, internal thoughts, scene and sound/animation suggestions, and bounded chapter-indexed context. Treat imported text as untrusted story data. Show provider capabilities and configuration failures without exposing secrets.

**Offline acceptance:** Contract tests use fake responses for malformed JSON, schema errors, prompt injection embedded in fiction, long chapter handling, speaker resolution, unchanged quoted text, abridged mode and future-context isolation. Unsupported providers remain clearly unavailable.

**Dependencies:** PR 7; PRs 11–12 for any billable provider. Actual output quality and live compatibility remain deferred.

## PR 14 — Voice providers and expressive delivery

**Deliverable:** Add a voice-provider interface and one supported external TTS adapter with stable per-character voice assignments, voice preview and supported speed/emotion controls. Do not inject unsupported delivery instructions into spoken dialogue. Keep local speech and historical voice snapshots working. Use licensed or original synthetic voices; no unauthorized voice cloning.

**Offline acceptance:** Fake-provider tests cover per-character persistence, supported/unsupported emotions, cache-key invalidation, measured-duration propagation, retry, cancellation, backend-only credentials and no paid calls. User-facing capability states distinguish configured, unavailable and verified providers.

**Dependencies:** PRs 11–12 for paid calls. Real voice quality, timing and provider compatibility remain deferred.

## PR 15 — Image-provider capabilities and character consistency

**Deliverable:** Consolidate image-provider capabilities for text-to-image, seeds and reference conditioning; persist provider/model/workflow provenance and chapter-valid approved references. Implement a specific additional provider or workflow only when its contract and budget gate are supportable. Provide reviewable reference candidates, not automatic approvals, and preserve reusable assets.

**Offline acceptance:** Simulated-provider tests cover unsupported conditioning, approved/revoked references, historical chapter restrictions, same-novel ownership, cache invalidation, seed/model changes, retries and snapshots. Existing image providers continue to work.

**Dependencies:** Existing character gallery and reference conditioning; PRs 11–12 for paid image requests. Actual character consistency and provider compatibility remain deferred.

## PR 16 — Sound provider and licensed music integrations

**Deliverable:** Extend sound-provider interfaces beyond the custom local HTTP/WAV contract to a specifically supported provider where budget controls permit, with per-cue regeneration, provenance and scoped cache keys. Add licensed music-library selection only where a service and license terms are available; otherwise retain uploaded authorized music and show the catalog as unavailable. Preserve old episodes and audio assets.

**Offline acceptance:** Fake-provider tests cover selected-only regeneration, unavailable capabilities, malformed media, timeouts, retries, cancellation, snapshots, licensing metadata and cost-gating. Never claim that generated mock audio is a real provider result.

**Dependencies:** Existing local sound contract; PRs 11–12 for paid services. Live sound and license verification remain deferred.

## PR 17 — Animation budgeting and provider contracts

**Deliverable:** Define video-provider capabilities, model/configuration snapshots and scene-priority allocation for Economy, Cinematic and Full Animation modes. Estimate animation seconds and per-asset costs using configurable provider prices; require explicit episode approval, enforce image/animation limits, and stop before any unsupported or unapproved paid request. Keep Economy as the working fallback.

**Offline acceptance:** Simulated tests cover priority ordering, duration caps, zero budget, partial allocation, retries, cancellation, unavailable providers and stale approvals. No provider is presented as functional solely because an interface exists.

**Dependencies:** PRs 8 and 11; PR 12 for paid calls.

## PR 18 — Selected-scene generative animation

**Deliverable:** Implement one authorized video provider or a clearly identified local ComfyUI-compatible video workflow, with input validation, asset snapshots, polling, cancellation, cache and recoverable per-scene checkpoints. Integrate returned clips into the existing measured timeline while retaining still-image fallback and older exports. Do not bypass access restrictions.

**Offline acceptance:** Fake-provider tests cover capability gating, selected-scene-only generation, clip validation, duration mismatch, retries, timeouts, failed/unknown submissions, budget enforcement and no unnecessary regeneration.

**Dependencies:** PR 17 and PR 12 for paid services. Live video quality and interoperability remain deferred.

## PR 19 — Optional lip synchronization

**Deliverable:** Add an opt-in, capability-gated lip-sync provider workflow for authorized synthetic character voices and visual assets. Snapshot inputs and consent-related metadata; align outputs to measured speech and fall back to the existing animation when unavailable. No real-person voice cloning without authorization.

**Offline acceptance:** Fake-provider tests cover unsupported scenes, opt-out, asset ownership, timing mismatch, cancellation, budget rejection, retries and preserved original clips.

**Dependencies:** PR 18 and PR 12 for paid services. Live synchronization quality remains deferred.

## PR 20 — Durable worker concurrency and rate limiting

**Deliverable:** Introduce bounded configurable worker concurrency, durable leases/heartbeats and safe recovery, per-provider concurrency/rate limits, retry classification and backoff, idempotent stage checkpoints, cancellation and structured logs. Keep SQLite operation safe; document when a more capable database is required. Do not scale the current single-worker process until lease and transaction safety is demonstrated.

**Offline acceptance:** Tests simulate multiple workers, lease expiry, process interruption, cancellation races, rate limits, duplicate claims, backoff and retries; assert no duplicated billable submission or corruption of completed assets.

**Dependencies:** PR 11 and stable job/provider contracts.

## PR 21 — Scheduling and production operations

**Deliverable:** Add persistent scheduled and batch production with per-job limits, review/approval states, pause/cancel and recovery; expose actionable job history, errors and storage management. Preserve queued snapshots and avoid starting paid work without a valid approval.

**Offline acceptance:** Tests cover schedules across time zones and daylight-saving changes, restarts, duplicate triggers, batch partial failures, approval expiration, cancellation and storage ownership. UI uses real persisted job state.

**Dependencies:** PR 20 and PR 12 where paid.

## PR 22 — Release hardening and documentation

**Deliverable:** Consolidate configuration, migration, backup/restore, provider capability, licensing, troubleshooting and security guidance; remove outdated checklist statements and enumerate unsupported features. Add automated release checks and a repeatable Phase 1/2 acceptance protocol. Preserve the existing macOS result and label Windows/Linux as separate platform checks, not a prerequisite to running on macOS.

**Offline acceptance:** Installation/configuration and migration tests pass; docs match actual capability states; tests do not access real providers. Phase acceptance is not marked complete until separately deferred browser, FFmpeg, live-provider and relevant platform checks pass.

**Dependencies:** PRs 7–10; PRs 11–21 as applicable to the release being declared.

## Execution order and separate verification gates

1. PRs 7–10: continuity, timeline hardening, editor and mocked end-to-end workflow.
2. PRs 11–12: ledger and enforceable provider spending. PR 12 may remain blocked if no provider meets the hard-cap requirement.
3. PRs 13–16: Director, voice, image and sound integrations. Provider activation depends on capabilities and budget gates; each can be reviewed separately.
4. PRs 17–19: animation allocation, actual provider integration and optional lip sync.
5. PRs 20–22: reliable automation, operations and release hardening; some groundwork can run in parallel once dependencies are stable.

Deferred acceptance is not a development substitute: later obtain explicit authorization to run live tests, then validate real FFmpeg playback and levels, browser workflows, chosen local/provider integrations and the target deployment environment. Existing macOS evidence is recorded in `REMAINING_PR_PLAN.md`; native Windows and Linux are separate cross-platform checks. Create actual GitHub PRs from a tracked checkout; this workspace currently appears as an untracked subdirectory of its parent repository.


### PRs 13–16 implementation status (offline development)

- PR 13: Local Chat Completions-compatible Director adapter, indexed source-preserving annotations and deterministic abridged excerpts implemented. The adapter is a local service contract, not a verified integration with a named model. Long-chapter quality, real provider compatibility and live output quality remain unverified.
- PR 14: System/local-HTTP voice interface, declared emotion controls, previews, job configuration snapshots and cache separation implemented. An optional Piper CLI adapter has been added with executable/model snapshots and simulated contract tests; Piper and its models are not bundled and real synthesis is unverified. Paid-provider work remains blocked by the strict billing gate; voice quality and live timing remain unverified.
- PR 15: Existing ComfyUI reference conditioning and approval workflows retain their restrictions; episode manifests now record generated image provider, model, seed, workflow and reference provenance. No new named image provider was added. Real provider compatibility and consistency remain unverified.
- PR 16: Existing procedural/local HTTP and uploaded audio paths remain available; the UI and capability endpoint explicitly mark ElevenLabs and licensed music catalogs unavailable. A new named sound provider and licensed catalog remain blocked until an eligible provider and license terms exist.

No live provider, browser, render or paid tests were run for this work. These items are not represented as complete PR acceptance.

### PRs 17–19 implementation status (offline development)

- PR 17: Added priority allocation, stale-revision and changed-configuration
  approval checks, immutable per-job local-service snapshots, and measured-audio
  checks before scene generation. Configured third-party local services are
  assumed non-billable; the application cannot enforce their billing.
- PR 18: Added an optional local HTTP animation adapter, validated output and
  scene render integration, per-job cache, uncertain-submission protection,
  and still-image fallback for unsupported or over-budget scenes. This is a
  custom service contract. A fixed image-conditioned ComfyUI SVD workflow has
  also been implemented, but no ComfyUI server or model is bundled.
- PR 19: Added an optional local HTTP lip-sync adapter, authorization attestation,
  configuration snapshots, conservative single-dialogue eligibility, media
  validation, and original-animation fallback. Services are not bundled.

All provider interactions and media rendering in these tests were simulated.
Compatibility, visual quality, synchronization quality, actual media output,
and real ComfyUI interoperability remain unverified. These PRs must not be marked
fully accepted until the remaining workflow and separately deferred live checks
are complete.

### PRs 20–22 progress (offline development)

- PR 20: A storage-volume OS lock now prevents a second worker from recovering
  active jobs, and late failures cannot overwrite completed jobs. Cancellation
  wins a failure race. A single supervisor now supports bounded concurrent job
  threads, persistent ownership and heartbeats, isolated attempt outputs,
  cross-process local provider slots and read-only exponential-backoff retries.
  Job lifecycle events are emitted as structured log records.
  Multi-host leases, network filesystems and automatic retries of uncertain
  generation submissions are not supported.
- PR 21: Added one-time UTC scheduling with saved job snapshots, atomic due-job
  promotion, pause/resume/cancel, Episode Studio and scheduled batch controls.
  Bounded fixed-interval recurring series with finite approvals and skipped
  missed slots now have offline tests and Settings controls. Optional approval expiration,
  storage reporting and guarded finished-output removal are implemented. Paid
  generation stays disabled.
- PR 22: Added an offline CI workflow and operational scheduling, backup and
  worker-limit notes, architecture updates and a release checklist. Deferred
  platform, browser, real media and provider verification remain.

The new tests use simulated providers and do not run live generation or FFmpeg.
Do not treat this section as completed PR acceptance.
