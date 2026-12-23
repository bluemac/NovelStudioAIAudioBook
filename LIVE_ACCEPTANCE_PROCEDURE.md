# Deferred live acceptance procedure

This document is a procedure, not a record of passing results. Do not run it
until the user explicitly authorizes live provider requests, media rendering and
browser testing. Obtain separate approval for any billable operation. Paid
integrations remain disabled until a provider and account demonstrably enforce
both episode and monthly invoice caps, including retries, startup and idle time.
Local services must not forward requests to paid services. Do not record API keys,
full novel text, personal voice samples, or private account information in results.

## Environment and evidence

Record the Git revision, date, macOS version, installation method, Docker and
Compose versions if used, FFmpeg/FFprobe versions, model/provider versions,
configured budgets, and exact commands. Keep the database and storage volume
isolated from production. Use the original sample story in `sample/`, licensed
or original voices, and visual/audio assets whose use is authorized. Note model
and voice licenses. Record whether a result is local, generated, uploaded, or a
mock. Capture failures and their underlying errors without exposing secrets.

## Installation and persistence

1. Back up the current application and storage. Start the chosen configuration
   on loopback, follow README installation steps, and inspect migration output.
2. Check `/api/health`, `/docs`, and the provider capabilities/status screens.
   Mark configured local services as unverified until they actually succeed.
3. Restart the application and verify the database, library and generated assets
   persist. Test a backup and restore in a separate storage location.

## Chapter, Director and continuity

1. Create a novel and import the original sample chapter. Verify ordering,
   content, search and display. Exercise authorized TXT, EPUB and PDF samples.
2. Analyze using the chosen local model; check every narration/dialogue segment,
   speaker, thought, emotion and scene against the source. Record attribution
   and omission errors. Review and save the plan; exercise conflict handling.
3. Create/review characters, aliases, relationships and chapter-indexed facts.
   Add a later fact and verify it does not appear in an earlier chapter context.
   Upload or generate and approve an authorized character reference; verify
   chapter bounds, revocation and novel ownership.

## Voices, image and scene review

1. Assign distinct licensed/original synthetic voices to recurring characters,
   preview them, and verify the assignments persist after restart and across
   episodes. Check any enabled speed/emotion controls with real audio.
2. Generate distinct in-app scene artwork with the configured local model.
   Inspect composition, continuity and approved reference conditioning. Record
   model and workflow; do not count placeholder or reused artwork as success.
3. Review the edited timeline, visual cuts, audio cues, approximate draft
   preview, keyboard controls, drag controls, saved revisions and stale edits.

## Rendering and quality

1. Choose Economy mode, authorized music and sound effects, review estimated
   costs and limits, then render the sample episode. Inspect actual job progress,
   checkpoints, resulting timeline manifest and per-asset provenance.
2. Use FFprobe and a media player to verify a playable H.264 MP4 and audio
   export, expected aspect ratio/resolution, duration around 60 seconds for the
   sample fixture, scene transitions, sound/music mixing and SRT alignment.
   Measure peak and loudness; listen for clipping and unintelligible speech.
3. Exercise MP4, audio and SRT download plus individual scene preview. Verify
   exports after restarting the application. Review any fallback statuses and
   do not describe failed animation as successful animation.
4. If specifically authorized and locally configured, test selected-scene
   ComfyUI animation and lip sync using authorized synthetic voices and images.
   Evaluate synchronization and continuity. Test native VideoToolbox only on a
   compatible macOS FFmpeg installation; Docker GPU access is not assumed.
5. If specifically authorized, test the experimental manual parallax effect
   with a matching illustration and black-and-white foreground mask in Economy
   mode. Inspect alignment, movement, ghosting, particles, lighting, transitions
   and audio synchronization. Confirm mismatched dimensions and incompatible
   animation/cut settings fail clearly. This feature has only simulated tests.

## Recovery, scheduling and budgets

1. Cancel a running local job, restart the worker, and retry. Verify completed
   assets are reused, uncertain provider submissions are not blindly repeated,
   and old exports and snapshots remain unchanged.
2. Test one-time and bounded recurring scheduling, expiration, pause, resume,
   cancellation, skipped intervals, partial batch failure and worker restart.
   Confirm a paused series cannot be restarted by resuming an individual job.
3. Verify budget approval and concurrency behavior with simulated attempts.
   Inspect estimated, reserved, unknown and confirmed values separately. If no
   provider can prove a strict hard cap, keep paid calls disabled and record the
   blocker; configured estimates and prepaid credit are not proof of a cap.
4. Run the applicable platform checks on each intended target. A Mac-only
   deployment does not require declaring native Windows/Linux compatibility.

## Decision and record

For each check record pass/fail/blocked, evidence, limitations and follow-up.
Phase 1 requires its complete in-app workflow, real suitable AI artwork and
voices, recoverable errors, usable exports and the requested budget protection.
Phase 2 additionally requires continuity, references, timeline editing and
selective asset regeneration to work together. Do not mark either phase accepted
while a required result remains failed, blocked, mocked or untested.
