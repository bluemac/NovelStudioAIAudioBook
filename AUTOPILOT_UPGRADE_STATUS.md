# Autopilot upgrade status

Autopilot is under development. The runtime paths below have offline tests; **no live provider requests, AI inference, actual media rendering, or playback were performed** during this upgrade. A simulated run creates editable plans and never claims to produce video.

## Implemented

- Persistent production runs, source import and lossless splitting of extracted text, editable Director plans, character/voice assignment, and worker checkpoints. The coordinator yields while episode or reference child jobs execute and can recover after restart.
- Budget-bound paid Director planning approval, grouped character-reference approval, and a subsequent production approval using existing per-episode estimates, RunPod Hailuo allocations, job snapshots, reservations, and uncertain-submission protections. Planning and reference reservations are deducted from the configured production limit. Actual invoices can exceed estimates.
- Automatic character-reference generation through existing ComfyUI or RunPod jobs. A separately recorded Autopilot selection is **not** manual approval. Existing chapter-valid references are reused. Only one reference per scene is conditioned.
- Scene artwork planning, basic camera and motion prompts, sound-library reuse and local rain/wind effects, optional cue anchors resolved against measured speech timing, silence when no authorized music is present, and automatic episode-job creation.
- Existing rendering jobs, single-video or per-chapter export packaging, timestamp-adjusted SRT, thumbnail extraction, basic title/description/tags, chapter timestamps, and a provenance manifest. New episode timelines record measured animation coverage and still-image fallbacks.
- Autopilot creation, approvals, progress, cancellation, and output links in the frontend. Migrations `0084` and `0085` add run records and distinguish automatic reference selection from manual approval without resetting the database.

## Remaining implementation

- Paid Director, grouped paid reference generation and episode production currently require up to three scope approvals; they are not yet a single consolidated authorization. The stages preserve the overall limit and never approve individual assets automatically without the relevant scope approval.
- Director context can include source-validated, explicitly unreviewed suggestions from earlier chapters; first-appearance artwork prompts can use source-supported appearance suggestions available by that chapter. Suggestions are not promoted into reviewed facts. A reference can still be generic or inaccurate, so manual correction remains important.
- Sound matching and placement remain approximate even when anchored to measured speech; unsupported effects are skipped, and YouTube metadata is basic. Full animation can fall back to still images, and actual coverage must be checked in the output manifest.
- A failed child job requires review in Episode Studio; per-asset automatic recovery and comprehensive retry controls are incomplete. Paid failures with uncertain outcomes are not automatically resubmitted.
- Production-stage progress and quality are not fully represented at the requested per-scene/per-asset granularity. Preserve and improve the existing manual editing workflow.

## Acceptance summary

AC-01/02/03/04/05/06/07/08/09/10/11 are implemented in part and require the limitations above to be resolved or verified. AC-12 is partial: the frontend build and focused offline checks pass, but live provider interoperability and playable outputs are not verified. Do not treat simulation or mocked responses as proof of a working real video.

## Next development steps

1. Consolidate paid reference and episode authorization while preserving budget binding, provider snapshots, and unknown-submission recovery.
2. Improve character identity resolution and appearance consistency beyond the bounded, source-validated earlier-chapter suggestions currently used.
3. Improve asset-level recovery, sound cue timing, animation fallback reporting, and production progress.
4. Perform the separately authorized 60–90 second live acceptance test: provider connectivity and charges, voice/visual consistency, RunPod continuity, sound and subtitle timing, final MP4 playback, thumbnail and metadata.

The running app has not been restarted or migrated as part of this work. Back up existing data and use the normal migration/startup procedure before trying the new interface.
