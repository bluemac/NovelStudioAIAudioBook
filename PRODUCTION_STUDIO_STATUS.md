# Production Studio upgrade status

This is an in-progress upgrade. The existing Autopilot and advanced episode editors remain available. Migrations 0086–0089 add standalone paid illustration and animation candidate records, recovery leases and paid creative suggestions. It has been tested against an isolated database; the active production database has not been migrated. Provider calls, inference, media rendering and real playback were not performed during this upgrade.

## Implemented

The supplied UI handoff README and all 16 illustrative screens were reviewed. Desktop creative workspaces use its blue-gray palette, top navigation, three-panel scene layout and color-coded timeline; example story content, prices and provider selections are not hardcoded.

- Production Studio offers a chapter and searchable scene browser, a rendered-video preview when a completed job is available, a properties inspector, and scene, animation, speech, sound, music and subtitle lanes. It labels planned timing and stale rendered revisions, and connects the playhead and scene selection to measured playback when the timeline exists.
- Scene and speech fields, timing offsets and selected asset IDs are edited in the existing plan; inspector selections can request scene images, speech, animation and supported local sound variations; save, discard and in-memory undo/redo are provided. Existing advanced editing and generation controls remain below the workspace.
- A standalone scene illustration candidate can be generated with local ComfyUI or mock, previewed and explicitly applied; uploads can also be previewed before application. The candidate request retains a recovery token and does not automatically repeat uncertain submissions. OpenAI and RunPod candidates require an estimate and explicit approval; durable intent and monthly reservations are recorded before dispatch, and uncertain requests are not automatically resubmitted. Scene-level animation regeneration can be selected in the inspector; an approved allocation must include the scene. Existing provider approval and rendering controls remain responsible for subsequent generation.
- Character reference images can be uploaded and a chapter-valid approved reference designated as primary. Existing references are retained; eligible new Autopilot work prefers that primary. Affected-scene inspection uses chapter-scoped character identities and aliases; it does not alter existing media.
- Completed Autopilot runs link to Production Studio. For paid animation, compatible earlier clips from completed jobs in the same chapter can be reused when their complete request identity, durable provider attempt and cache integrity match. A current attempt, including an uncertain one, takes precedence. The job timeline records prior job IDs; generated media is still probed before use. Estimates can conservatively include the cost of work subsequently reused.

- Character reference affected-scene selection can atomically prepare selected scene plans across chapters; Autopilot can then estimate and queue work for the existing project after the user authorizes it. The user reviews the modified plan and existing estimate and approval controls before generation.
- Completed Autopilot runs can queue local reassembly with an explicitly selected completed episode for every chapter; chapter order and compatible settings are checked, and the original output is preserved.
- A local Director or configured OpenAI, Anthropic or RunPod Director can propose changes to one saved scene; proposals are validated, displayed, and applied only on request. Paid requests require an estimate, explicit approval and a durable recovery record.

## Acceptance-criteria map

| Criterion | Status | Evidence or remaining work |
| --- | --- | --- |
| AC-01 | Existing workflow retained; not live verified | Autopilot remains separate and editing optional. |
| AC-02 | Implemented; offline UI build | Autopilot link and project/chapter selector. |
| AC-03 | Implemented; offline UI build | ProductionStudio workspace. |
| AC-04 | Partial | Lanes use plan and measured manifest data with scene artwork and fallback indicators; some clip details remain in advanced panels. |
| AC-05 | Implemented; live playback pending | Video time events and scene seeking; no playback test performed. |
| AC-06 | Implemented; offline UI build | Measured timing only for matching revision; otherwise explicitly planned. |
| AC-07 | Partial | Animation, scene reference, speech, subtitle, sound and music controls are available in context; other properties remain in existing advanced panels. |
| AC-08 | Implemented; offline verified | Existing reference library and image upload. |
| AC-09 | Implemented; offline verified | Primary pointer and chapter-valid Autopilot selection; actual conditioning depends on provider. |
| AC-10 | Partial; offline verified | Affected scenes use identities and chapter validity; detailed dependency and regeneration estimates remain. |
| AC-11 | Implemented with explicit two-step authorization | Selected affected scenes can be prepared across chapters atomically, then open the preselected existing-project Autopilot workflow to estimate and queue eligible work. Unchanged completed chapters can be reused. |
| AC-12 | Partial | Existing reference conditioning and animation pipeline remain; end-to-end replacement workflow needs verification. |
| AC-13 | Partial | Direct image assignment is implemented; selective animation from it still uses existing advanced production controls and needs integration verification. |
| AC-14 | Implemented; offline verified | Standalone image and RunPod animation candidates can be previewed and applied; speech and sound regeneration use episode jobs. Live providers and playback remain unverified. |
| AC-15 | Partial; offline verified | Compatible paid animation reuse, selected image/speech/animation subtotals and a conservative episode estimate are available; local-service sound and broader dependency-aware estimates remain. |
| AC-16 | Existing validation retained | Existing plan and timing validation; end-to-end real media validation pending. |
| AC-17 | Existing history retained | Prior immutable jobs remain; new editing does not overwrite completed renders. |
| AC-18 | Existing authorization retained; estimates conservative | Existing paid controls and uncertain-submission handling remain; no paid calls performed. |
| AC-19 | Implemented; offline verified | Scene-scoped local, OpenAI, Anthropic and RunPod proposals are review-only. Paid requests require estimate, approval and durable recovery. Live inference has not been tested. |
| AC-20 | Implemented; offline UI build | Plan-only view identifies missing video and artwork, marks speech as planned, and offers animation planning without implying a clip exists. |
| AC-21 | Implemented; offline verified | Select an explicit completed revision for each chapter and queue packaging through the existing Autopilot worker. Real assembly and playback remain unverified. |
| AC-22 | Implemented; real output pending verification | Existing episode exports and revised multi-chapter Autopilot packaging are available; actual rendering was not tested. |
| AC-23 | Partial; offline verified | Isolated regression checks pass; full regression and existing-data live acceptance remain. |
| AC-24 | Partial | Main workspace implemented; usability and accessibility have not been comprehensively verified. |
| AC-25 | Partial | Focused backend tests and frontend build pass; full CI and real playback are not verified in this session. |

## Verification and limitations

Focused offline verification: 49 tests passed, including character references, identity-aware affected scenes, animation reuse and approvals, local creative-proposal validation, mocked reassembly, Director, voice and RunPod adapter fixtures. The frontend production build passed; Vite reports a large-bundle warning. The full CI suite for the subsequent paid-candidate changes has not been run. GitHub CI passed for commit `b54bf36` before those changes. No actual provider interoperability, audiovisual quality, final playback or character consistency is established by these checks.

Standalone local candidate requests use the API process and are not resumed after a server restart; an uncertain recovery record must be reviewed before another request. The local path does not dispatch paid providers; the separate paid path requires explicit approval and retains uncertain reservations.

The image conditioning implementation supports at most one reference per scene where the selected provider supports it; other characters need descriptions or a supplied complete scene illustration. A primary reference does not by itself modify existing plans or completed videos. Selected affected scenes can be prepared across chapters; the batch operation saves plan revisions but users must separately start Autopilot and authorize generation. Future live acceptance should use an authorized original story, check approved costs first, and verify playback, lip sync, captions, reference consistency, asset reuse and actual provider charges.


The standalone paid candidate feature requires migrations through `0088` before use. Tests have used isolated databases only. Applying this migration to the active installation and testing provider interoperability require a separate authorized live acceptance step. A recorded RunPod job ID can be polled with an explicit recovery action and a lease; it is never resubmitted. An OpenAI request with an unknown outcome still requires provider review.

Paid candidate follow-up: six focused offline checks passed, including the isolated migration, paid approval, monthly reservation visibility, duplicate prevention and RunPod remote-ID retention. No live provider request was made.

RunPod image candidate recovery: focused offline tests verified that a known remote ID is polled, no new submission is made, and repeat retrieval does not regenerate the image.

Standalone RunPod animation candidates require a saved scene illustration and motion prompt. The completed candidate can be previewed and applied to the plan; episode allocation verifies the exact illustration, prompt, clip length and candidate integrity. The already-generated clip is excluded from subsequent video generation estimates; other episode costs may remain conservative. A known RunPod remote ID can be retrieved without resubmission. This path has synthetic offline checks only; real video and provider behavior have not been verified.

Latest standalone animation-candidate verification: 50 focused offline tests passed, including candidate reuse, paid-request recovery and isolated migration coverage. The frontend production build passed with Vite’s bundle-size advisory. No provider requests or media rendering were performed.

GitHub Actions passed for commit `18e5762` after synthetic animation reservations were isolated between tests: the full backend suite, frontend tests and production build succeeded. The follow-up mock-artwork label change passed the local frontend build; its GitHub run is separate. Fully dependency-aware cost estimates remain incomplete. Live provider calls, active-database migration and real-media acceptance remain deferred.

Paid creative suggestions require migration `0089`, a configured Director model and pricing, paid opt-in and explicit per-request authorization. Selected image, speech and allocated-animation subtotals are informational; the existing conservative episode estimate remains the authorization ceiling and may include reusable assets. Actual invoices can differ. No live provider was called.

Corrective follow-up: 101 focused offline tests passed, including paid candidate recovery, selected-scope estimates, usage accounting and isolated migrations. Three paid creative-proposal tests also passed, including a mocked OpenAI HTTP response and uncertain-outcome recovery. The frontend production build passed. No active database migration, live AI calls or real-media rendering was performed.

Selected procedural sound variations show a zero application provider charge; local-service sound is shown as unpriced. Infrastructure costs remain excluded. GitHub Actions passed for implementation commit `3599d7f`; later follow-up changes have separate CI runs.

GitHub Actions passed for `b4d1f17`, including the full backend suite, frontend tests and production build. This confirms offline checks only; the active database and live provider behavior have not been tested.

Cache-aware advisory estimates recognize integrity-verified speech and artwork, including eligible reference-conditioned images, while retaining the conservative authorization ceiling. Local-service sound and external infrastructure are excluded; cache availability may change before dispatch. Anthropic and RunPod creative requests use their existing Director endpoint contracts and remain live-unverified.

This follow-up passed 55 focused offline tests covering paid Director contracts, authorization and recovery, cache projections and existing budget behavior. The frontend production build passed with Vite's bundle-size advisory. No live AI provider, local inference or media rendering was used.

GitHub Actions passed for `80b714f`, including the full backend suite, frontend tests and production build. Provider interoperability and actual media quality remain unverified until separately authorized live acceptance.

Reference-conditioned image projections use the same approval, chapter-range, provider, image validation and reference-content hash as queued production. Estimates only read the reference and verified cache; they do not create reference snapshots. Invalid, changed or explicitly regenerated assets do not receive a cache discount.

Reference-conditioned cache follow-up passed 52 focused offline tests and the frontend production build. These tests used an isolated database and synthetic images; they did not call providers or render media.

GitHub Actions passed for `ccfe23b`, including the full backend suite, frontend tests and production build. Real provider interoperability and audiovisual output remain deferred under the live-testing restriction.
