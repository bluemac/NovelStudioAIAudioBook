# Phase 2: deliverable pull request plan

## Scope and ground rules

Phase 2 adds continuity and editing to the existing local production pipeline. Each PR should keep the application runnable, include an Alembic migration for persistent schema changes, update documentation, and add meaningful unit or integration tests. Keep provider calls behind interfaces and use mock providers in automated tests. Do not enable paid calls until a hard provider-side spending limit can be enforced. User-authored fiction and model output are untrusted data; validate proposals before saving them.

The current application already has chapter-scoped manual story facts, a bounded context query, overlap warnings, one manually approved reference image per character, a basic scene editor, individual image regeneration, local sound cues, music ducking, and scene previews. These are foundations, not the finished features described below.

## PR 1 — Structured character profiles and aliases

**Depends on:** existing character and story-fact records.

- Add structured, optional character profile fields for appearance, apparent age, personality, hair, eyes, clothing, abilities, and voice description, with bounded input validation.
- Add per-novel aliases and a reviewable management UI. Resolve exact normalized names and aliases deterministically; surface collisions rather than merging characters automatically.
- Preserve existing names, voice IDs, speaking rates, and descriptions through migration. Treat profile fields as current editorial information, not automatically as facts valid in every chapter.
- Support explicit chapter ranges for profile information used in Director context by linking it to chapter-indexed facts. Do not automatically inject an unversioned current profile into earlier chapters.

**Acceptance:** existing libraries migrate without losing voice assignments; aliases resolve only within their novel; collisions are rejected or presented for review; editing current details cannot introduce them into an earlier chapter's context. Test migration, normalization, collisions, and temporal boundaries.

## PR 2 — Reviewable continuity extraction

**Depends on:** PR 1.

- Define Pydantic schemas and a provider interface for extraction proposals, including category, subject, content, source chapter, and supporting excerpt or location.
- Implement deterministic mock extraction and an opt-in Ollama adapter. Send only the chapter and bounded relevant context; treat both as untrusted content.
- Persist proposals separately from approved story facts. Add accept, edit-and-accept, and reject actions in the timeline; applying an accepted proposal creates a chapter-indexed fact.
- Validate source references and enforce payload limits. Duplicate submission or retry must not silently create duplicate accepted facts.

**Acceptance:** a mock analysis produces proposals that do not affect Director context until approved; accepted facts appear only in their valid chapter range; rejected and malformed proposals do not become facts. Integration tests cover retry, source validation, prompt-injection-shaped text, and cross-novel isolation. A live Ollama quality check remains separately documented until a suitable model is available.

## PR 3 — Entity resolution and continuity review

**Depends on:** PRs 1–2.

- Suggest existing characters or other entities for extracted subjects using deterministic normalized names and aliases, with uncertain matches queued for human review.
- Extend overlap review with evidence, chapter ranges, and explicit resolution actions: edit a range, retain both, or dismiss a warning. Do not call a textual difference a proven contradiction.
- Record resolution decisions and provenance so repeated extraction does not recreate already reviewed warnings unnecessarily. Keep potentially distinct entities separate unless the user explicitly links them.
- Include tests for case, aliases, ambiguous names, duplicate suggestions, overlapping ranges, and historical decisions.

**Acceptance:** a user can resolve an ambiguous proposal without losing either entity, review an overlap and retain both facts, and rerun extraction without duplicating the same decision. Future-dated facts remain excluded from earlier chapter context.

## PR 4 — Reference library and approval workflow

**Depends on:** existing uploaded-image library and current single approved reference.

- Replace the single reference association with a per-character collection of uploaded or generated reference candidates, with labels for angle, expression, and pose, and explicit approval or revocation.
- Migrate the existing approved image to an approved reference entry; keep the underlying illustration available to scene editing.
- Build a character-studio gallery with candidate previews and approval controls. Enforce same-novel ownership and safe deletion semantics.
- Add chapter applicability where references depict time-dependent changes; references without a valid range must not silently condition historical scenes.

**Acceptance:** existing references survive migration; candidates can be approved and revoked independently; foreign-novel assets are rejected; removing a reference association does not delete a shared image or alter existing job snapshots. Test migration and ownership rules.

## PR 5 — Generate and condition character references

**Depends on:** PRs 1 and 4; provider capability and live model verification.

- Extend the image-provider contract with explicit capability reporting and validated reference inputs. Implement one local reference-conditioned workflow only where its model and nodes support it; retain existing text-to-image functionality.
- Generate candidate sheets or coordinated angles as reviewable assets. Never automatically approve generated candidates. Record model, workflow version, seed, prompt, and reference provenance where supported.
- Apply only approved, chapter-valid references for characters in the scene; snapshot selected reference inputs for each job and include their identities in cache keys.
- Clearly mark reference conditioning unavailable for unsupported providers. Keep image-attempt limits and existing paid-call safeguards in force.

**Acceptance:** mock-provider integration tests verify that correct references reach supported providers, are excluded for unsupported providers and earlier chapters, and invalidate the cache when changed. A separate live smoke test must demonstrate the configured local workflow and produce reviewable output; until that runs, do not claim verified visual consistency.

## PR 6 — Versioned episode timeline model

**Depends on:** existing scene plan and job snapshots; PRs 1–5 can proceed independently.

- Define a validated timeline document with ordered scenes and typed visual, dialogue, narration, sound, and music items. Specify units, timing constraints, source IDs, and relationships to generated assets.
- Persist editable timeline revisions separately from immutable job snapshots. Convert existing plans to a compatible timeline without changing old episodes.
- Define how measured speech duration, explicit scene duration, silence, and transitions interact. Reject impossible overlaps or define them explicitly; never truncate dialogue silently.
- Provide API endpoints to load, validate, save, and create a new revision, with concurrency protection against overwriting another edit.

**Acceptance:** old plans render as before; invalid edits return actionable validation errors; an active or completed job keeps its original snapshot after timeline edits. Test migration, compatibility, concurrency, and timing invariants.

## PR 7 — Editable multitrack episode studio

**Depends on:** PR 6.

- Replace the current scene-only editing experience with an accessible timeline showing visual, dialogue, narration, music, and effects tracks.
- Add scene reordering, duration edits, segment placement, per-item start offsets, and explicit validation feedback. Provide keyboard-accessible controls and persist revisions via the timeline API.
- Show actual measured durations where assets exist and clearly label estimates before generation. Preview the selected rendered scene or a low-cost local preview without triggering generative video.
- Keep advanced JSON as an escape hatch until visual controls cover the supported model.

**Acceptance:** users can edit and reload a timeline, see conflicts before render, preview a scene, and queue a job from the saved revision. Browser-level tests cover edits, error recovery, reload, and snapshot behavior; no placeholder controls or invented progress.

## PR 8 — Selective audio and sound regeneration

**Depends on:** PR 6; PR 7 for complete UI.

- Add asset-level regeneration requests for selected speech segments and supported sound assets, with stable asset IDs and versioned cache keys.
- Preserve unaffected assets and previous episode exports. Persist generation checkpoints so a failed segment can be retried without regenerating the rest.
- Snapshot provider, voice, delivery settings, source text, and attempt limits; expose which assets changed and whether a result came from cache.
- Regenerate dependent timing and subtitles from measured audio and surface timeline conflicts when durations change.

**Acceptance:** changing one line regenerates only that line and dependent assembly, while other media is reused; failure and retry retain completed assets; old exports remain playable. Automated tests use fake providers and simulate partial failure, cancellation, and retry.

## PR 9 — Mixing, transitions, and subtitles

**Depends on:** PR 6; PR 8 for regenerated timing.

- Add validated per-track and per-cue gain, music ducking controls, configurable fades/crossfades where timing permits, stereo mixing, loudness normalization, and a final limiter.
- Define transition behavior against the master audio clock; account for overlaps without dropping speech or shifting subtitles unexpectedly. Retain current fade-to-black behavior for migrated plans.
- Generate subtitle cues from measured segment timing, with safe SRT escaping and optional selectable MP4 subtitle track if supported by the selected output. Keep standalone SRT export.
- Provide controls and preview feedback through the timeline UI; document supported effects and quality limits.

**Acceptance:** real FFmpeg integration tests probe output duration, tracks, timing, levels, and subtitle timestamps, including overlapping transitions and silence. Confirm speech remains audible and no samples exceed the configured output ceiling within measurement tolerance.

## PR 10 — End-to-end continuity and editing acceptance

**Depends on:** PRs 1–9; environment-dependent checks below may be recorded as deferred.

- Exercise a two-chapter original story: review extracted facts and aliases, approve chapter-valid references, create and edit timeline revisions, regenerate one asset, and render/export both episodes.
- Verify future facts and references are not supplied to the earlier chapter, queued jobs stay immutable, and recovery works after an interrupted asset generation.
- Run backend, frontend, migration, and media integration suites; add a browser smoke test using the same local mocked providers. Inspect generated MP4, MP3, and SRT artifacts.
- Document exact setup, provider capabilities, validation results, known limits, and how to reproduce the workflow. Record unverified live-provider behavior as such.

**Acceptance:** the offline workflow passes end to end and artifacts are playable; live reference conditioning is marked complete only after the PR 5 smoke test succeeds on a compatible host. Do not mark Phase 2 fully complete while a required acceptance check remains unverified.

## Parallelism and deferred external checks

- PRs 1–3 form the continuity sequence; PRs 4–5 form the reference sequence; PRs 6–9 form the timeline/audio sequence. PR 5 uses profile information from PR 1; PR 10 integrates all three.
- Docker Compose and the live in-app image generation acceptance checks are still Phase 1 requirements. Run the existing isolated smoke scripts when Docker and a compatible ComfyUI model are available; do not block unrelated PRs.
- Paid-provider testing requires a demonstrable hard spending cap and reliable billing evidence. Until then, leave paid generation disabled. A local estimate or reservation alone is not a strict invoice cap.
- Generative animation, lip sync, scheduling, and scalable distributed workers belong to later phases and are not prerequisites for the Phase 2 offline acceptance run.
