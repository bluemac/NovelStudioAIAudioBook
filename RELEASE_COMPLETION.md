# NovelStudio AI — Version 1.0 development checklist

Frozen scope: single-user local Mac application. “Complete” below means the implementation and available offline checks are present; it does not mean a live provider, final playback, or a clean Mac installation has been verified. See LIVE_VERIFICATION.md for those separate checks.

- [x] **Novel and story workflow:** project creation, supported imports, reviewed chapter boundaries, editable chapter/plan, character profiles, chapter-indexed continuity, and preservation-mode source checks are connected; focused existing offline tests pass. Chapter source correction after analysis is deferred; plan and continuity edits are available.
- [x] **Voices and artwork:** persistent voice assignments, previews, episode speech, scene images and supported reference conditioning are connected to configured providers; existing offline provider and worker tests pass.
- [x] **Production and editor:** still/animated episode assembly, sound and music assignment, editing, selected regeneration, job status, preview and video/audio/subtitle exports are connected; existing offline pipeline and editor checks pass without rendering.
- [x] **Provider and spending controls:** supported provider configuration, estimated costs, explicit paid approval and durable uncertain-request handling are connected; existing offline tests pass and non-guaranteed external charges are disclosed.
- [x] **Local launch and guide:** document a Mac startup path, provider configuration and the actual novel-to-export workflow; preserve data and identify unavailable providers and verification limits.
- [x] **Release checks:** run the available offline backend and frontend test suites and frontend production build with media executables disabled; record results and external blockers. Do not run live providers or render media.
- [x] **Handoff:** create LIVE_VERIFICATION.md and DEFERRED_ENHANCEMENTS.md, reconcile this checklist, and record remaining blockers without expanding scope.

## Offline verification and limits

- Backend: 810 passed, 31 skipped with FFmpeg and FFprobe disabled; warnings are in the test output.
- Frontend: 117 passed; production build succeeded.
- The original sample's Rowan continuation now has a review-flagged suggestion; interpretation still requires human review.
- An isolated native startup with temporary storage completed migrations, returned HTTP 200 from the API, and kept the worker running. Docker is not installed in the current shell, so Compose startup and a clean Mac installation were not checked here. No live providers, paid jobs, real render, playback or extended browser acceptance were run.
- Source corrections after analysis/production history and other nonessential limitations are documented in DEFERRED_ENHANCEMENTS.md.
