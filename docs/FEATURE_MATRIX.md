# Feature matrix and current usability

**Post-audit update:** A reviewable EPUB reading-order section preview and atomic selected-section import were added after the audit; this feature has offline tests but no browser acceptance. Sections are candidates, not guaranteed chapter boundaries. Other assessments below remain the original audit snapshot.

Legend: **Observed** = witnessed in the isolated mock browser session; **Offline** = code and automated or simulated evidence; **Historical** = prior result recorded in repository documents, not repeated here; **Unverified** = code exists but actual behavior/quality was not established; **Unavailable** = no usable requested integration. A feature can have more than one label.

| Requirement | State | Evidence / current boundary |
|---|---|---|
| Create novel, visual style, paste chapter | Observed | Safe demo project and original sample chapter saved through UI. |
| TXT/EPUB/PDF import, multiple files | Offline | Bounded parser and tests. One file becomes one chapter; automatic splitting of a whole EPUB into chapters is not implemented. DRM/encrypted content is not supported. |
| Search, list, batch | Offline / partial | Chapter search and up to 20 selected analyzed chapters exist; batch execution was not observed. |
| Resume projects and jobs | Offline / partial | SQLite, job history, snapshots, retry and durable keys. Restart/recovery in the target browser/worker is unverified. |
| Plan generation and edit | Observed / mock | Five scenes for sample; wrong Rowan attribution. Manual review is required. Abridgement is an excerpt selection, not a model-written summary. |
| Ollama/local chat Director | Unverified | Adapters and schema validation exist; no model bundled; earlier documented local tests had failures or semantic errors. Hosted OpenAI/Anthropic Director not implemented. |
| Story memory and timeline | Observed / partial | Mock source-excerpt proposals and manually saved fact observed. Entity/alias and chapter-range logic tested offline; semantic continuity over hundreds of chapters not demonstrated. |
| Persistent character voice assignment | Observed / partial | Two different stored voice IDs in demo. Actual speech quality/distinctness was not tested; finite voice set can be shared. |
| Character profiles/relationships | Observed / partial | Profile and aliases UI exists; facts/entities represent relationships and abilities. No proof of automatic completeness. |
| Reference sheets and conditioning | Offline / unverified | Candidate/approval/chapter-scoped ComfyUI workflow and snapshots; no live consistency demonstration. |
| Multi-character audio | Offline / historical | System/Piper/local HTTP interfaces and measured duration pipeline. Historical render documented; current real voices/emotion/timing not evaluated. OpenAI TTS and ElevenLabs unavailable. |
| Still images and camera movement | Offline / historical | Mock images and optional ComfyUI, camera/effects code; earlier one low-resolution live image/render documented. Not a quality or identity guarantee. |
| Generative battle/video | Partial / unverified | Local HTTP/SVD workflow and priority allocation exist; no bundled model, working live quality evidence or Runway/Kling integration. |
| Lip sync | Partial / unverified | Optional separate local contract and authorization controls; no bundled service or demonstrated result. |
| Sound effects and ambience | Offline / partial | Uploaded audio, synthesized procedural effects and local HTTP contract. No real AI sound provider or broad licensed catalog. |
| Background music | Partial | Authorized uploads and synthesized placeholder exist; no licensed music catalog. |
| Mixing, subtitles, camera effects | Offline / historical | Code and simulated FFmpeg graph tests; earlier narrower real render documented. Current overlap, loudness, clipping, subtitles and parallax require real media tests. |
| Timeline and regeneration | Observed UI / offline logic | Graphical selection, within-track dragging, forms, selective regeneration, revisions and mock tests. Full editor and preview workflows are not browser-acceptance tested. |
| MP4, MP3, SRT | Offline / historical | Routes and rendering implementation exist, with earlier sample files. No current audit render, preview or export performed. M4A export is not provided. |
| 720p, 1080p, 4K and aspect ratios | Implemented / unverified | Options and render commands exist; no current 4K, hardware or playback check. |
| Background jobs, cancellation, scheduling | Offline / partial | Persistent worker, concurrency limits, checkpoints and schedules; current browser walkthrough intentionally had no worker. |
| Cost estimates and spend controls | Partial / blocked | Planning rates and conservative ledger available; cannot prove external invoices meet strict caps. Paid image requests remain disabled; confirmed billing reconciliation unavailable. |
| Provider configuration and credentials | Partial | Local choices in Settings; secrets kept in backend environment, not UI. Unavailable providers are labeled. Configuration is not proof of service or license. |
| WebSocket progress | Offline / unverified live | API and tests exist; no running production job in this audit. |
| Docker Compose | Historical / unverified current | Previous isolated Mac/Lima smoke documented; not run here. Windows/Linux native hosts not tested; they are separate checks, not prerequisites for Mac use. |
| User authentication / multi-user hosting | Unavailable | Local single-user application; do not expose on an untrusted network. |
| Production-ready automatic episode | Not demonstrated | Real quality, budget guarantee, realistic voices/art, consistency, animations, complete browser-to-export and recovery remain open. |
