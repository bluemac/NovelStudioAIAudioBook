# Cinematic animation upgrade

Worktree: `/Users/cesarBlue/NovelStudioAI-Cinematic`, branch `cinematic-upgrade`. Changes have not been deployed or merged. No database migration is required.

## Implementation and acceptance criteria

- AC-01–02: Live-action fantasy is selectable and expands into image direction; new Autopilot artwork prompts include widescreen framing. Existing unassigned prompts can receive the style from the Production Studio inspector without replacing their text or pinned artwork.
- AC-03–11: Existing Directors can supply source-anchored motion beats without additional per-shot calls. A conservative local fallback proposes source-based action and camera direction. Takes resolve against measured speech, with approximate within-segment timing; each allocated clip receives its own progressive prompt. Effects and environmental motion are conditioned on the source. These instructions cannot guarantee a provider's visual output.
- AC-12–17: Existing character references, selected artwork, speech and plans remain intact. Scene/chapter suggestions modify only the editable draft, and selected regeneration continues through existing job and approval controls. Hailuo quality is configurable for future jobs and is bound into estimates, snapshots and cache decisions. Existing budget and uncertain-submission safeguards remain in place.
- AC-18–20: An offline WBT-style fixture exercises an opening composition and 10- and 6-second progressive directions, timed against simulated measured speech. The saved WBT scene was also inspected read-only; the planner recognized its described fusion, jaw opening, roar, impact and later horn movement without modifying it.
- AC-21–24: Autopilot retains its existing workflow and simulation labeling. Existing plans without takes retain their prior serialization and behavior. Successful clips remain cached on failure; under the existing Autopilot fallback policy earlier clips remain in the render with partial coverage reported. ComfyUI SVD looped frames are not counted as new motion.

## Offline verification

The frontend production build passed. A focused backend pass reported 77 passed; a subsequent Director/provider/timing pass reported 87 passed, and the final cinematic fixture pass reported 22 passed. Tests used isolated databases, synthetic assets and mocked provider responses. No live inference, paid provider calls or actual media rendering were performed.

## Limitations and deferred live verification

Timing within a speech segment is estimated. A model can ignore motion instructions or change anatomy; the application cannot guarantee choreography, visual consistency or artistic quality. Continuation checks detect extreme exposure and near-featureless frames, not obscured faces or every kind of motion blur. SVD is image-conditioned and does not follow motion text. A standalone animation candidate cannot be combined with takes until one is removed. Chained clips do not use the existing single-clip lip-sync path. Some image models produce a non-16:9 source and cinematic output may center-crop it. Actual Hailuo quality-mode availability, provider interoperability, visual continuity, lip sync, timing, sound, full playback and real charges require separately authorized live testing.

Usage: see the cinematic animation section in `README.md`. Choose a style and animation mode, review the estimate and approve paid work; for an existing project use the animation inspector's scene/chapter suggestions, save the draft, then explicitly regenerate the desired assets through the existing approval flow.
