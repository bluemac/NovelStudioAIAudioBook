# Remaining work: pull request plan

This plan covers the work still outstanding as of the current local implementation. It supersedes the *remaining-work breakdown* in `PHASE_2_PR_PLAN.md` without claiming that file's earlier PRs were published. The NovelStudio baseline was pushed to github.com/bluemac/NovelStudioAIAudioBook. The local project remains an untracked subdirectory of its parent repository, so use a dedicated clone for Git operations and avoid unrelated parent-repository files.

Each PR must keep the application runnable, include migrations for schema changes, document configuration and limits, and add meaningful tests. Automated tests use mock providers and cannot make paid calls. Imported fiction and AI output are untrusted. Preserve existing assets, plans, job snapshots and exports. Acceptance checks that need unavailable hardware or services remain explicitly unchecked until run; simulated services do not count as live verification.

## PR A — Docker Compose acceptance and portability

**Progress (2026-12-18):** The isolated smoke test passed on macOS Intel with a Lima Linux VM, Docker Engine 29.10.2, and Compose 2.35.1. It generated and decoded MP4, checked frontend-proxied MP4/MP3/SRT, and verified persistence after restarting services. Native Linux and Windows remain unverified.

**Scope:** Harden the existing isolated Compose smoke test and run the application through create, import, analyze, render, preview/export, restart and persisted-data recovery. Address platform-specific path, file-permission and service connectivity issues found during validation.

**Acceptance:** Smoke test passes on a Docker-enabled host, checks playable output, and leaves unrelated volumes and databases untouched. Record the operating system and Docker version. Test on macOS, Windows and Linux as separate environment checks; do not claim all three from one host. Windows and native Linux hosts remain needed for their separate checks.

**Dependencies:** Docker-enabled host. Independent of PRs B–K.

## PR B — Live local AI image generation acceptance

**Live local result (2026-12-18):** On macOS Intel, ComfyUI v0.2.7 and the Comfy-Org Stable Diffusion 1.5 fp16 checkpoint generated one 256×256 illustration in-app (four steps, CPU); the worker reused it in a 64.8-second 640×360 H.264/AAC episode of the original sample story. FFmpeg decoded the result. The low-resolution, low-step image is visibly poor and the Director and synthesized background are placeholders. This confirms the local request-to-render path, not production visual quality, reference conditioning, licensed-music acceptance, or the paid Runpod adapter.

**Runpod investigation (2026-12-18):** The locally configured key authenticated; a ComfyUI SDXL endpoint was subsequently created and paused with zero maximum workers. Three standalone hosted FLUX Schnell test requests each reported $0.003; one image was downloaded and decoded. The response used `output.result`, and a request for a 512×512 PNG yielded a 1024×1024 JPEG. This standalone check does not verify the existing local ComfyUI adapter, and Runpod generation is not integrated into episode jobs. The separate queue-based ComfyUI adapter now has simulated-provider tests and is wired to the fail-closed budget gate. It has not been tested against the endpoint; durable remote-job intent and ID recovery is now covered by simulated-provider tests; provider billing guarantees remain unresolved before paid generation can be enabled.

**Scope:** Exercise the current ComfyUI adapter with a supported checkpoint and the existing isolated smoke script. Correct issues found in request, polling, cancellation, image validation, retries and output handling. Render an episode with an image generated in-app and a user-supplied or appropriately licensed score; inspect synchronization and exports.

**Acceptance:** A reproducible live test records model, settings, host, result, and provenance; an actual generated image appears in a decoded MP4. Error and cancellation paths have automated simulated-server tests. Mock artwork or pre-generated imported images do not satisfy this check.

**Dependencies:** Running compatible ComfyUI and checkpoint. Can proceed independently of PR A; relevant to PR C and the Phase 1 gate.

## PR C — Character reference generation and conditioning

**Development progress:** Persistent local reference-sheet jobs produce unapproved candidates with generation provenance; episode scenes can snapshot one approved reference with an explicit chapter start and use a fixed ComfyUI image-to-image graph. Automated tests simulate the provider, approval checks, immutable snapshots and retries. Per user instruction, no live provider test was run; character consistency and actual ComfyUI compatibility remain unverified.

**Scope:** Extend image-provider capabilities to distinguish reference-supported and unsupported providers. Implement one supported local reference-conditioned workflow and reviewable multi-angle/expression/pose candidates, recording model, prompt, seed, workflow and source-reference provenance. Never auto-approve outputs. For each job, select only approved references with an explicit chapter-valid range, snapshot their identities and content, and include those identities in asset cache keys. Surface unsupported configurations clearly and preserve text-to-image behavior.

**Acceptance:** Mock integration tests verify provider capability gating, approval, chapter boundaries, per-novel ownership, immutable job snapshots, cache invalidation and retry behavior. A compatible live workflow must generate reviewable results before conditioning is marked verified; consistency remains an observed quality result, not a guarantee.

**Dependencies:** PR B's compatible local model and provider capability; current reference library. Live acceptance is deferred without that environment.

## PR D — Continuity extraction and entity resolution quality

**Partial progress:** Chapter context ranking and offline visual continuity use Unicode-aware complete subject matches. Reviewers can manually create and link novel-scoped, chapter-valid entities to facts, including links to existing characters, and inspect original proposal excerpts. Conflict review includes different subjects linked to the same reviewed entity, and links that differ from the reviewed version reopen prior decisions. Accepted facts cannot be edited to start before their source chapters. Recent unmatched facts may still fill unused context slots; aliases are applied only from their explicitly recorded known-from chapter; undated aliases require review. The included two-chapter local extraction fixture timed out on chapter 1 with qwen2.5:7b after both 60 and 120 seconds on the Intel Mac on 2026-12-19. A suitable live model and semantic entity resolution remain unverified.

**Scope:** Verify the existing Ollama extractor on a suitable model and improve proposal provenance, exact/alias matching and ambiguity review without automatically merging distinct entities. Add reviewable entity links for locations, objects and other story entities, and improve contradiction suggestions while retaining manual decisions. Keep chapter-ranged facts and prevent source-chapter facts from being accepted as earlier knowledge.

**Acceptance:** Tests cover conflicting aliases, same-name ambiguity, future-fact boundaries, retries and source evidence. A documented live evaluation on an original multi-chapter fixture records attribution and extraction errors. If no suitable model is available, keep live quality unverified; offline mock proposals remain clearly identified as excerpts rather than semantic extraction.

**Dependencies:** Current profiles, alias and proposal workflows; suitable Ollama model for live evaluation. Independent of PRs E–H.

## PR E — Typed, versioned multitrack timeline

**Development progress:** Version 3 adds ordered scene-relative cuts using novel-owned illustrations and independently timed, overlapping music clips from the novel sound library. Both are saved in revisioned plans and immutable job snapshots, validated against novel ownership, and consumed by the renderer. The existing version 2 API remains available and preserves the extra tracks. Offline tests simulate rendering and verify validation and snapshots; actual FFmpeg execution for the new paths has not been tested at the user’s request. Cuts are contiguous and do not overlap; true overlapping scene transitions remain PR H. Track controls and a keyboard-selectable graphical timeline are implemented; drag-and-drop is not provided.

**Scope:** Define validated timeline revisions with stable IDs and typed visual, narration, dialogue, music and sound items. Define time units, track ordering, source-asset relationships, measured versus estimated duration, overlap rules, transitions and scene boundaries. Migrate existing plans into an equivalent timeline; preserve old plan revisions, queued job snapshots and exports. Add optimistic concurrency and versioned APIs.

**Acceptance:** Existing episodes render equivalently; invalid or stale edits produce actionable errors; queued jobs remain immutable after edits; timing validation rejects truncation of measured speech. Migration, version conflict and compatibility tests pass.

**Dependencies:** Existing plan revisions, measured timing manifests and snapshot system. No new provider required.

## PR F — Editable multitrack episode studio

**Development progress:** The studio exposes keyboard-accessible image-cut and music-clip controls, per-item timing, gain and fades, and pre-save conflict feedback. Existing scene/speech reordering, revision-checked plan save/reload, job queueing, advanced JSON and completed-job previews remain available. Speech can be moved between scenes. Offline validation tests and the frontend build pass. A local image-only preview shows selected illustrations from current edits without rendering or provider calls; video previews remain completed-job snapshots. In-memory component-handler tests cover editing, and server-render tests cover labels and conflict feedback. Browser interaction and real render acceptance have not been performed under the instruction to skip live tests. The editor includes form controls and a keyboard-selectable graphical timeline; drag-and-drop is not provided.

**Scope:** Build a keyboard-accessible editor for PR E's tracks, with scene ordering, durations, item placement and offsets, asset selection, conflict feedback, revision save/reload and an inexpensive local scene preview. Display estimates before generation and measured durations afterward; do not show invented progress or nonfunctional controls. Keep advanced JSON available while needed.

**Acceptance:** Browser tests edit, save, reload and queue a timeline, exercise stale-revision and invalid-timing errors, and preview an individual scene. A saved revision used by a queued job remains unchanged after further edits.

**Dependencies:** PR E. A browser-capable test environment is needed for browser acceptance.

## PR G — External sound regeneration and stable assets

**Development progress:** An optional localhost-only HTTP/WAV provider contract now supports creating sound-library assets and selectively regenerating individual cues. Provider recipes and revision are snapshotted; completed variations are cached for retry and their provenance recorded in the timing manifest. Offline tests simulate the service, selected sound and speech regeneration, a failed assembly and retry, and retained original output. No model or compatible server is bundled; interoperability and quality remain unverified. Paid sound services are unavailable pending enforceable billing limits (PR J), and actual media playback is not verified by simulated tests.

**Scope:** Extend current individual scene-image, local speech, and procedural-sound cue regeneration to supported external sound providers. The current application can generate and vary simple local procedural sounds; these are not AI recordings. Use PR E stable item IDs, versioned cache keys and per-asset checkpoints; snapshot provider and generation inputs. Recompute dependent timing and subtitles after changes and retain old exports. If no authorized supported sound generator is available, expose the limitation rather than invent a result.

**Acceptance:** Simulated-provider tests show that only a selected sound or speech item is regenerated, unaffected assets are reused, failure and retry reuse completed replacements, timing conflicts are surfaced, and older exports remain playable. Live provider checks require a configured, authorized provider and applicable hard budget controls.

**Dependencies:** PR E; PR F for complete UI; sound-provider integration and, for paid providers, PR J.

## PR H — Track mixing and overlapping transitions

**Development progress:** Plans can specify true audio/video scene crossfades, shifting the measured master timeline, subtitles and cue positions; the worker rejects speech in the overlap or transitions that exceed scene lengths. Scene sound-effect gain and placeholder-music ducking were added, while legacy transitions retain their prior behavior. Offline simulated tests cover timeline offsets, speech protection and FFmpeg graph construction. Actual FFmpeg rendering, decoding, loudness and player acceptance remain unverified under the instruction to skip live tests.

**Scope:** Add validated per-track and per-item gain, configurable ducking, audio crossfades, and true overlapping scene transitions on the master timeline. Specify whether and when speech may overlap; reject a transition that would truncate speech. Recompute visual, audio and subtitle timestamps consistently. Retain existing cut and fade-to-black behavior for migrated plans. Preserve current optional loudness normalization, limiter, cue fades and MP4/SRT subtitles.

**Acceptance:** FFmpeg integration tests render and decode transitions, silence and short scenes; measure video/audio duration, subtitle positions and output levels within stated tolerances. Tests demonstrate that dialogue is neither lost nor unintentionally shifted and that invalid overlaps fail clearly. Document lossy-encoding and player limitations.

**Dependencies:** PR E; PR F for full controls. Can begin audio/filter design independently, but final timing must use PR E's timeline semantics.

## PR I — Offline end-to-end and browser acceptance

**Scope:** Extend the existing two-chapter offline test to use PRs C–H: continuity review, chapter-valid references, timeline revisions and track edits, one selected asset regeneration, interruption/retry and MP4/MP3/SRT exports. Add browser coverage and inspect decoded artifacts. Record provider mode and asset provenance.

**Acceptance:** Complete mock/offline workflow and browser tests pass without paid calls; future facts and references are not supplied to earlier chapters; jobs remain immutable; recovery reuses assets. Live conditioning remains a separate unchecked acceptance item until PR C is verified on a compatible host.

**Dependencies:** PRs C–H. Browser environment required. Existing two-chapter test is partial and does not by itself close this PR.

## PR J — Enforceable paid-provider budget and usage

**Scope:** Integrate a provider only if its documented controls can enforce the user's approved hard cap, including concurrent requests and uncertain failures. Add provider-specific cost estimation, durable reservations, monthly and episode limits, confirmed usage reconciliation and cancellation behavior. Keep estimated, reserved and confirmed costs distinct. Document what is and is not enforceable.

**Acceptance:** Automated tests use fake providers and cover concurrent jobs, stale approvals, incomplete responses, uncertain charges, reconciliation and ceiling enforcement. Live acceptance requires an authorized account and approved spend; confirm provider-side hard limits before any paid call. If the provider cannot enforce the requirement, keep paid generation disabled and mark the PR blocked rather than weaken the guarantee.

**Dependencies:** A provider and account with demonstrable hard spending controls and trustworthy billing evidence. Independent of local editor work; prerequisite for paid-generation acceptance.

## PR K — Phase 1 release acceptance and documentation

**Scope:** Consolidate the Phase 1 installation and troubleshooting documentation, provider requirements, workflow and limits. Run the complete acceptance workflow against the actual application, including individual preview/export, distinct persistent voices, measured synchronization, failure recovery, and budget protection.

**Acceptance:** PRs A, B and J have passed their applicable acceptance gates; a real in-app AI-generated illustrated episode renders and is reviewed. Docker platform results and any missing combinations are stated explicitly. Do not mark Phase 1 complete based only on mocks, imported artwork or a configuration file.

**Dependencies:** PRs A, B and J; suitable provider accounts and infrastructure.

## Later-phase PRs

These are separate from Phase 2 and should be planned and validated after its acceptance:

- **PR L — Budget-aware generative animation:** provider interface, scene prioritization, approved animation-seconds and spending limits, retry/cancellation, and a verified authorized provider. Requires PRs E, H and J where paid.
- **PR M — Optional lip synchronization:** capability-gated provider integration, consent and asset handling, synchronization tests, and budget controls. Requires PR L and, where paid, PR J.
- **PR N — Production automation:** scheduling, configurable worker concurrency, leases, durable recovery, provider rate limiting and failure observability. Requires stable timeline and job interfaces; prove idempotency and recovery under worker interruption.

## Suggested order

1. Establish a tracked project baseline and remote for actual PRs.
2. Work on D and E independently; follow E with F, G and H.
3. Run A and B whenever the required local services become available; use B to support C.
4. Complete I after C–H. Complete J only with a provider that can meet the strict budget requirement; keep paid calls disabled otherwise.
5. Complete K after Phase 1's external acceptance gates pass. Start L–N as later-phase work.
