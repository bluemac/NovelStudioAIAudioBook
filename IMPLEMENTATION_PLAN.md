# Implementation plan

## Implemented foundation

- FastAPI, React/TypeScript, SQLite/Alembic, a single durable worker, WebSocket job updates, and Docker Compose configuration.
- Novel creation, atomic multi-file import, chapter search, validated and editable scene plans, persistent character voices, speaking speeds, and previews. Characters can inherit the default voice provider or select a configured local provider; job and recurring snapshots preserve those choices. Real provider compatibility remains unverified.
- Mock media, optional Ollama and local ComfyUI adapters, content-addressed assets, job input snapshots, retry and image-attempt reservations.
- FFprobe timing, configurable H.264 output dimensions, MP3/SRT exports, user-supplied music with ducking, and timed local sound-effect cues.
- Experimental user-masked still-image parallax and hash-verified temporary input copies for newly queued jobs. Parallax is an unverified two-layer approximation, not automatic depth estimation; legacy jobs without input hashes remain path-only. Generated asset caches use checksum baselines to detect later changes, but pre-baseline integrity cannot be verified.
- Completed-scene previews and per-scene image regeneration with job-specific seeds and attempt limits.
- Atomic batch queueing of up to 20 previously analyzed chapters for local providers.
- Project, chapter, reference-job and recurring-series creation, plus reference-job and episode-job retries, support optional durable operation receipts, record identity markers and atomic cancellation of unresolved keyed requests; the studio persists operation IDs for recovery. Pre-marker receipts fail closed and need manual review. Browser and real deployment behavior remain unverified, and the guarantee excludes lost browser storage, concurrent tabs, legacy unkeyed clients and receipt or marker downgrades.
- Original sample and local renders, including a 64.8-second 720p preview using pre-generated AI illustrations, system speech, and a synthesized score.

## Phase 1 acceptance status

- Compose startup, persistence, exports and a mock rendering smoke test passed in an isolated Linux VM on the user's Mac. Native Windows and Linux hosts were not tested and are not required for the user's Mac deployment.
- Local ComfyUI generated an image through the application and the original sample rendered a decodable 64.8-second MP4 with local speech and synthesized placeholder music. The low-resolution image was reused across scenes; visual quality and full browser acceptance remain unverified.
- Runpod submission intents and reservations are persisted before remote calls. A known remote ID can be resumed; an uncertain submission cannot be automatically repeated. Paid generation remains disabled because configured estimates do not guarantee an external invoice cap.
- A small local Ollama model passed schema validation but misattributed a speaker and invented details; a suitable Director model still needs verification. The rule-based fallback is not a substitute for reliable AI analysis.

Remaining before claiming Phase 1 complete:

1. Demonstrate the complete workflow through the browser with suitable AI-generated scene artwork, distinct voices, user-supplied or appropriately licensed music, recovery, preview and export.
2. Establish a provider-side mechanism that guarantees the approved episode and monthly invoice limits, including startup, idle, failures and uncertain requests. Only then enable and verify paid image generation; implement any required paid voice provider with the same protection.
3. Verify a suitable local Director model preserves narration, accurately assigns speakers, and maintains continuity on representative chapters. Improve image quality and scene variety on hardware capable of the workload.
4. Rerun the final acceptance suite on the configured Mac and document actual outcomes. Do not mark Phase 1 complete while any required criterion remains unproven.

## Later-phase development and remaining verification

- Chapter-indexed continuity extraction, manual entity and alias review, overlap decisions, reference-sheet candidates and approved chapter-scoped conditioning are implemented. Their semantic quality, visual consistency and actual provider interoperability still require separate live evaluation.
- Versioned multitrack plans, scene cuts and transitions, music and sound cues, selective local speech/image/sound regeneration, preview controls and offline timing validation are implemented. Real browser interaction, media playback, mixing levels and synchronization for the newer paths remain unverified.
- Local animation and optional lip-sync contracts, budget allocation, bounded worker concurrency and recurring schedules are implemented with simulated-provider tests. Provider compatibility and long-running restart behavior remain unverified; distributed workers are not implemented.
- Paid provider activation and invoice reconciliation remain blocked until a provider and account can enforce the approved hard ceiling, including uncertain requests and infrastructure charges. Optional named providers without a working integration remain unavailable.
- Required timeline numeric fields support incomplete drafts that block saving, generation, preview and structural changes until corrected or discarded; this is covered by offline tests but still needs browser acceptance and broader recovery and accessibility testing. Simulated tests cannot close the browser or media acceptance gates.


## Current PR 20–22 implementation

The single local worker supervisor supports bounded concurrent jobs, persisted
owner/heartbeat fields, owner-fenced publication, shared cache locks and local
provider operation limits. One-time individual and batch schedules support
pause/resume/cancel and optional approval expiration; storage reporting and
finished-output removal are available. See `DEVELOPMENT_PR_ROADMAP.md` and
`RELEASE_CHECKLIST.md` for scope and deferred live acceptance. No test result
should be treated as proof of a multi-host lease, a paid spending cap, a live
model's behavior or media quality.

## Follow-up offline development

The project now also has bounded recurring schedules, optional Piper packaging,
within-track timeline dragging and an approximate audiovisual draft preview,
audio rights notes in immutable snapshots, safer Director batches, animated
lighting and opt-in experimental native macOS VideoToolbox encoding. Local
animation failure retains still-image fallback and blocks uncertain automatic
resubmission. These additions have simulated or offline tests; actual browser,
model, encoder and media behavior remains unverified. The detailed ongoing
backlog and test results are in `AUTONOMOUS_DEVELOPMENT_STATUS.md`; the live
acceptance procedure is in `LIVE_ACCEPTANCE_PROCEDURE.md` and must not be run
without the user's authorization.
