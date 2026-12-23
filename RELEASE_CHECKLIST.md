# Release and acceptance checklist

Do not infer acceptance from mock tests or provider configuration. Record the
version, date, environment and outcome for every live check. Do not run live
checks or incur provider charges without the user's authorization.

## Offline checks

- [ ] Install the pinned Python and frontend dependencies in isolated environments.
- [ ] Run migrations against a fresh database and a populated legacy database.
- [ ] Run `FFMPEG=/nonexistent/ffmpeg FFPROBE=/nonexistent/ffprobe python -m pytest -q`.
- [ ] Run `npm ci` and `npm run build` in `frontend/`.
- [ ] Confirm tests use mock transports and paid provider calls are disabled.
- [ ] Review changes to `.env.example`, provider capabilities, storage and migrations.
- [ ] Check that logs, snapshots and API responses do not contain API credentials.
- [ ] Verify reference-edit conflicts and image/audio snapshot integrity, including
      legacy jobs, recurring snapshots, and regenerated cues.

## Deployment and security

- [ ] Use one worker supervisor and one local storage volume; do not deploy this
      unauthenticated single-user application on an untrusted network.
- [ ] Back up the database and entire storage volume together while stopped;
      test a restore in a separate environment.
- [ ] Verify migration and restart recovery on the target host. On macOS, an
      earlier isolated Compose smoke run exists; native Windows and Linux checks
      are separate platform checks, not requirements for a Mac-only deployment.
- [ ] Verify source text, images, music and voices are authorized for use.
- [ ] Ensure local AI services cannot forward requests to paid services unless
      provider-side limits have separately been demonstrated to meet the user's
      approved ceiling. Paid integrations remain disabled in this build.
- [ ] Keep credentials on the backend, outside source control and browser state.

## Deferred real-world acceptance

These steps require separate permission and were not run as part of offline work.
The detailed procedure and evidence requirements are in
`LIVE_ACCEPTANCE_PROCEDURE.md`.

- [ ] Start Compose on the intended host; verify migrations and persistent volume.
- [ ] Import original text and review/edit a complete production plan.
- [ ] Test selected configured model and voice services, licensing and quality.
- [ ] Verify per-character voice-provider overrides and the default narrator
      across queued, retried and recurring episodes.
- [ ] Test real ComfyUI images, reference conditioning, SVD video and any local
      lip-sync service; assess continuity, synchronization and output quality.
- [ ] Generate an episode with real audio and visual assets, inspect measured
      timeline and subtitles, and decode/play the resulting MP4 and audio export.
- [ ] If using experimental mask parallax, inspect alignment, ghosting, effects
      and synchronization with a matching authorized illustration and mask.
- [ ] Verify browser preview, export, individual/batch scheduling, cancellation,
      restart recovery, and output removal on the target host.
- [ ] Verify actual audio levels and clipping before publication.
- [ ] Run the relevant platform-specific checks on each intended operating system.

Phase 1/2 completion must not be claimed while required real-world criteria are
unproven. There is no bundled licensed music catalog, no bundled image/video/voice
model and no proven external hard billing cap. Recurring scheduling has only
offline coverage and requires real-world restart and browser verification.
