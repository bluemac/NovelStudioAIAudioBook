# Autopilot upgrade status

Autopilot is implemented as a persistent backend workflow using the existing Director, character, provider, budgeting, episode-worker and media services. **Provider interoperability, generated media quality and playback remain unverified:** no live AI requests or actual rendering were performed during development.

## Workflow

Create a run from pasted text or TXT, EPUB or PDF; choose a style, mode, output and estimated spending limit. Autopilot imports ordered sections, creates editable source-preserving plans and a cast, prepares references and sound cues, plans animation, and queues episode jobs. A simulated run reports planned counts and produces no media. After completed real jobs, the packaging stage prepares a combined video or chapter series with SRT, thumbnails, basic story-derived metadata, measured chapter timestamps and a provenance/coverage manifest.

Paid Director analysis may require a bounded planning approval. For RunPod reference generation, one grouped approval covers the reference estimate, episode speech and image estimate, and animation within the remaining production limit. Configured request reservations and the total approved scope are enforced through the existing attempt ledgers. If plans, voices, providers, reference records or rates change, Autopilot requests renewed approval. Estimates are not guaranteed external invoice ceilings; infrastructure and provider charges can differ.

Automatic reference selections are recorded separately from manual approval. One reference can condition a scene where supported. Unreviewed, source-validated continuity suggestions are limited to earlier chapters and marked as unreviewed; reference appearance suggestions are limited to the character's first known chapter. The user may edit plans, characters and continuity through the existing studios.

Animation that is unavailable, unaffordable or fails can fall back to moving still artwork. The manifest and warnings report fallback and measured coverage; an uncertain paid submission is not repeated. Sound cues can be anchored to measured speech starts; unsupported effects are skipped. An authorized soundtrack is used if present, otherwise the output is silent behind the narration and effects.

## Acceptance and limitations

- AC-01/02: simulated entry, import and source-preserving chapter planning are offline checked; document extraction preserves extracted text, not original formatting.
- AC-03/04: cast/voice assignment and automatic reference selection are implemented; real voice quality and visual identity consistency need live review.
- AC-05/06/07: scene imagery, sound cues, animation allocation and fallback are connected to runtime services; visual quality, sound placement, RunPod interoperability and actual charges remain unverified.
- AC-08/09: checkpointing, worker yielding, cancellation, bounded scope approval, retry and uncertain-request safeguards have focused offline checks. A paid request without a recoverable remote ID requires review.
- AC-10: packaging and subtitle timestamp calculation have synthetic offline checks; the resulting MP4, thumbnail and subtitle playback must be tested with real rendered media.
- AC-11/12: existing manual studios remain available; migrations 0084 and 0085 passed on an isolated empty database and the frontend production build passed. Existing user data has not been migrated or modified during this assignment.

Metadata is deliberately basic and should be reviewed before publishing. Speaker attribution, appearance descriptions, sound matching and animation quality are best efforts, not guarantees. Per-asset editing and regeneration remain available in Episode Studio. The progress display uses actual reference/job state rather than invented per-asset percentages.

## Offline verification

The focused Autopilot, continuity, paid Director, reference conditioning, animation planning and paid-video suites passed: **64 tests**. The frontend production build passed. The Autopilot and reference migrations were applied to a temporary empty database. No paid requests, local inference, or actual media rendering were performed.

## Deferred live acceptance

After explicit authorization, configure providers and limits, then run an original 60–90 second story with two characters. Verify source fidelity, dialogue attribution, voices, image consistency, reference conditioning, RunPod animation and continuity, sound and subtitle synchronization, MP4 playback, thumbnail and metadata. Compare actual provider charges with the estimates. Test a longer multi-chapter export only after the short run succeeds.

The running app was not restarted or migrated during development. Back up existing data, run the normal migrations and restart the backend and worker before using the upgrade.

## Corrective pass

The paid-animation snapshot now defaults to failure for manual productions and explicitly opts Autopilot into still-image fallback. Simulation and reused animated episodes share the production-wide animation limit. Estimate refresh resumes unfinished import, analysis, reference, or preparation work rather than jumping to costing. EPUB sections retain the importer's titles, order and text. Autopilot can use an existing novel, retain its manually selected content, fill missing components, and reuse compatible completed episodes. Sound suggestions use matching library assets, supported procedural effects, or an explicitly configured local sound service; unsupported cues are reported.

The 0083 migration-head assertions were updated to 0085 without removing the legacy-data checks. The original GitHub Actions run for commit `32990eb` failed. The [corrective run for commit `9fecf41`](https://github.com/bluemac/NovelStudioAIAudioBook/actions/runs/52329968354) passed: 881 backend tests passed, 31 skipped; 132 frontend tests passed; and the frontend production build passed. A documentation-only follow-up records this result. No live providers, AI inference, media rendering, or active-production database migration was performed during this corrective pass.

Corrective verification: the offline backend suite passed **880 tests**, with **31 skipped**; after subsequent reuse refinements, the focused Autopilot suite passed **26 tests**. The frontend suite passed **132 tests**, and the production build passed. Media executables were disabled for backend tests.
