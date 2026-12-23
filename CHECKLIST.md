# Phase 1 checklist

- [x] Docker Compose boots API, worker, and UI with persistent storage on macOS Intel using a Linux Lima VM. Windows and native Linux remain separate cross-platform release checks.
- [x] Create novels and import single or multiple authorized chapters
- [x] Validate and edit a Director plan; assign and preview persistent local voices
- [x] Generate speech and a real AI illustration in-app using a local ComfyUI checkpoint; a 64.8-second preview was rendered on macOS Intel. The low-step CPU image is not production quality; paid providers remain disabled.
- [x] Measure speech and render synchronized MP4, MP3, and SRT
- [x] Preview, export, cancel, and retry jobs; preserve cached assets and job input snapshots
- [x] Recover interrupted jobs and preserve cancellation requests across worker restarts
- [x] Reopen earlier episode exports from chapter history
- [x] Upload and reuse authorized illustrations without image-generation calls
- [x] Preview completed scenes, regenerate selected scene images in a new job, and mix user-supplied timed sound effects
- [x] Reserve local image-generation attempts before submission and enforce a per-job limit
- [x] Persist Runpod submission intents and remote IDs; resume known jobs and block automatic resubmission when the outcome is uncertain. Verified with simulated HTTP, not live paid generation.
- [ ] Guarantee monetary budget limits and record confirmed paid charges (paid calls are disabled; the estimate ledger cannot guarantee provider invoice limits or confirm actual charges)
- [x] Run offline tests and render the original sample

The new 720p sample is 64.8 seconds at 1280×720, using pre-generated AI illustrations, system speech, and a synthesized score. The illustrations were created outside the application and imported; this does not verify live in-app AI image generation. Windows and native Linux Docker verification, paid-provider controls, and other requested features remain outstanding.

## Deferred verification and Phase 2

- Docker Compose acceptance: the isolated smoke test passed on macOS Intel using Lima and Docker Engine 29.10.2 on 2026-12-18. Run `python3 scripts/compose_smoke.py` separately on Windows and native Linux; the test chooses temporary loopback ports.
- Live in-app AI image generation: passed on macOS Intel with ComfyUI v0.2.7, Stable Diffusion 1.5 fp16 checkpoint, CPU, 256×256, four steps, on 2026-12-18. One in-app-generated image was reused across a 64.8-second preview; the result is a low-quality technical test, not a visual-quality acceptance.
- Strict paid-provider budget guarantee and confirmed billing: requires a provider with enforceable hard spending controls and reliable usage or invoice reporting; paid generation remains disabled.
- [x] Approve or clear character references and select approved, chapter-valid items per scene for the local ComfyUI image-to-image workflow (simulated-provider tests only).
- [ ] Verify generated reference-sheet candidates and character consistency with a live local model; the development workflow is implemented and mock-tested only.
- [x] Flag potentially conflicting story facts with overlapping chapter ranges and provide manual editing; semantic contradiction detection remains unimplemented.
- [x] Add structured editorial profiles and novel-scoped character aliases; chapter-specific profile details still require explicit timeline facts.
- [x] Add reviewable continuity proposals with source validation, editable acceptance, rejection, and idempotent mock extraction.
- [x] Allow reviewed, novel-scoped story entity links with chapter availability, optional links to existing characters, and proposal evidence. Reject edits that move an accepted fact before its source chapter. Entity matching and links remain manual.
- [ ] Verify Ollama continuity extraction with a suitable live model; the implemented adapter has simulated-response tests only.
- [ ] Complete reference conditioning, an independently editable multitrack timeline, external sound regeneration, advanced mixing, and end-to-end acceptance; see `REMAINING_PR_PLAN.md`.
- [ ] Publish the planned pull requests. The project baseline was pushed to GitHub; the workspace remains an untracked subdirectory of its parent repository, so use a separate clone for repository operations.
- [x] Add multiple character reference candidates with individual approval, metadata, chapter ranges, and migration of the original selected image.
- [x] Add reviewable character suggestions and persistent overlap decisions that reopen on edits.
- [ ] Verify reference-conditioned generation against a compatible live ComfyUI server; no live test was run for this change.
- [x] Save immutable plan revisions, reject stale edits, preserve existing plans during migration, and keep queued job snapshots unchanged. The typed timeline supports scene-relative cuts, music clips, keyboard-selectable graphical editing and audio/video overlaps; live verification remains outstanding.
- [x] Regenerate selected local speech segments in a new job and reuse successful replacements on retry; unaffected cached speech and older exports remain intact.
- [x] Regenerate selected local procedural sound cues by stable ID; snapshot recipes and reuse generated variants on retry.
- [ ] Add capability-gated external sound generation and regeneration with the applicable budget controls.
- [x] Optionally mux selectable subtitles into MP4 and sanitize standalone SRT cue text; verified with FFprobe.
- [x] Exercise a two-chapter offline review, revision, selective speech, and export workflow. This is a partial integration test and does not verify reference conditioning, a multitrack timeline, or browser interaction.
- [ ] Complete typed timeline tracks, multitrack editing, true overlapping transitions, richer mixing and sound regeneration, live reference conditioning, and full Phase 2 acceptance.
- [x] Add optional scene duration targets, padding when longer than measured speech, and reject targets that would truncate it.
- [x] Save and display measured scene, speech, and sound-cue timing for newly rendered episodes; browser verification and drag-and-drop remain outstanding.
- [x] Offer optional single-pass episode loudness normalization with a final limiter; verify levels independently for publication.
- [x] Allow an episode-specific uploaded-music ducking ratio, saved with queued jobs; the foreground key includes speech and sound effects.
- [x] Support optional scene-relative speech start offsets and reject overlaps with earlier measured speech or pauses.
- [x] Add independent fade-in and fade-out controls for uploaded sound cues.
- [x] Support optional visual crossfades using the next scene’s opening frame while preserving existing speech, subtitle, and scene timing; audio and master-timeline overlap development is implemented but live verification remains outstanding.
- [x] Expose a versioned scene-relative timeline document with revision-checked saves, stable item IDs, historical revisions, and immutable queued snapshots. Version 3 also supports scene-relative image cuts and overlapping music clips; a keyboard-selectable graphical editor and true scene transitions are implemented; their live verification remains outstanding.
- [x] Add validated per-segment speech gain, applied independently of other speech and included in the typed track projection.
- [x] Preserve speech and image regeneration targets by stable item and scene ID when a plan is reordered.
- [x] Provide keyboard-accessible form editing for visual, speech, and sound tracks; manually verified saving and reloading a dialogue edit in an isolated browser session. A graphical timeline and automated browser acceptance remain outstanding.
- [x] Create and preview locally synthesized sound assets and separate variations; manually checked in an isolated browser session.

- [x] Implement version 3 scene-relative visual cuts and overlapping music clips with revision and job snapshots, asset ownership checks, and simulated-render tests.
- [ ] Verify the new visual-cut and music-clip filter graphs with real FFmpeg when live tests are permitted; verify the graphical editor and true overlapping scene transitions in the browser and with FFmpeg.

- [x] Add accessible form controls for visual cuts and music clips, scene-relative timing, conflict feedback, and moving speech between scenes; retain revision save/reload and completed-job previews.
- [ ] Run browser interaction and actual media-render acceptance for the multitrack editor when live testing is permitted.

- [x] Add an image-only preview of current scene edits and simulated editor interaction tests; enforce novel-scoped asset selection on revision saves.

- [x] Implement an optional configured local HTTP sound contract, source provenance, selected cue regeneration, cached retry, and offline simulated-provider tests.
- [ ] Verify a compatible independently installed sound service and decoded exports when live tests are allowed; paid sound generation remains unavailable pending enforceable limits.

- [x] Implement scene audio/video overlaps with measured speech safety, scene sound-track gain, adjusted timestamps, and simulated graph/timing tests.
- [ ] Render and decode overlap, short-scene, loudness and subtitle cases when live media tests are allowed.

- [x] Add chapter-scoped alias metadata and review-only entity suggestions with explicit proposal linking; migrate existing aliases without guessing their dates.
- [x] Add transition preflight checks, duration-probe hardening, a keyboard-selectable graphical timeline, and a simulated two-chapter recovery workflow.
- [ ] Verify graph interactions, actual media renders, and provider/reference compatibility when live tests are allowed; draft audiovisual preview and drag-and-drop remain unimplemented.

- [x] Add durable provider attempts, approval identities, conservative atomic reservations, uncertainty and trusted-receipt accounting, and migrate existing Runpod intents without double counting.
- [ ] Integrate real provider invoice reconciliation and prove provider-side episode/monthly hard ceilings; paid generation remains blocked.
