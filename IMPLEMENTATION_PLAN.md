# Implementation plan

## Implemented foundation

- FastAPI, React/TypeScript, SQLite/Alembic, a single durable worker, WebSocket job updates, and Docker Compose configuration.
- Novel creation, atomic multi-file import, chapter search, validated and editable scene plans, persistent character voices, speaking speeds, and previews.
- Mock media, optional Ollama and local ComfyUI adapters, content-addressed assets, job input snapshots, retry and image-attempt reservations.
- FFprobe timing, configurable H.264 output dimensions, MP3/SRT exports, user-supplied music with ducking, and timed local sound-effect cues.
- Completed-scene previews and per-scene image regeneration with job-specific seeds and attempt limits.
- Atomic batch queueing of up to 20 previously analyzed chapters for local providers.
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

## Later phases

- Extend the chapter-indexed manual story timeline with automatic extraction, conflict resolution, approved character reference sheets, and timeline edits without leaking future facts into earlier chapters.
- Extend image regeneration to other assets, add richer tracks and mixing, transitions, and more precise subtitle alignment.
- Introduce budget-aware generative animation, optional lip synchronization, scheduling, and robust worker leases and rate limiting.
