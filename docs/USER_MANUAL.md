# NovelStudio AI user manual

A practical guide to the current local prototype. Updated 22 December 2026.

> **Read this first:** the default Director and illustrations are placeholders. Paid image generation is disabled; OpenAI/ElevenLabs voice and sound, Runway, Kling and a licensed music catalog are unavailable. A real, high-quality automatic cinematic episode is not currently verified. Review all text, voices, images, rights and final media yourself. This guide's screenshots are real captures of an isolated sample project; they do not show a finished episode.

## Contents

1. [What the app does](#what-the-app-does)
2. [Requirements and safety](#requirements-and-safety)
3. [Install and start with Docker](#install-and-start-with-docker)
4. [Alternative local development setup](#alternative-local-development-setup)
5. [Navigation](#navigation)
6. [Create a novel and import chapters](#create-a-novel-and-import-chapters)
7. [Analyze and correct a chapter](#analyze-and-correct-a-chapter)
8. [Character Studio](#character-studio)
9. [Story Timeline](#story-timeline)
10. [Episode Studio and tracks](#episode-studio-and-tracks)
11. [Artwork, music and sound effects](#artwork-music-and-sound-effects)
12. [Settings and providers](#settings-and-providers)
13. [Costs and spending](#costs-and-spending)
14. [Generate, monitor and export](#generate-monitor-and-export)
15. [Batch, scheduling and recovery](#batch-scheduling-and-recovery)
16. [Save, reopen, back up and stop](#save-reopen-back-up-and-stop)
17. [Worked example and audit boundary](#worked-example-and-audit-boundary)
18. [Troubleshooting](#troubleshooting)
19. [Known limitations](#known-limitations)

## What the app does

NovelStudio stores novels and chapters locally, proposes structured scenes, keeps character and continuity records, and offers tools to assemble speech, visuals and sound into audiobook videos. The browser is the control panel; a backend stores records and a separate worker performs production. FFmpeg performs media assembly. The product is aimed at fantasy motion comics, but automatic artistic quality, correct speaker attribution, character consistency and full animation are not established.

## Requirements and safety

- A local copy of the project, Docker Desktop and Compose, and sufficient disk space. Real local image/video models may require a supported GPU and large downloads, neither of which is included.
- A modern desktop browser. The screen layout is desktop oriented; accessibility and smaller displays are not fully validated.
- Text, music, images and voices you are authorized to use. Do not bypass DRM or clone a real person's voice without authorization. User-provided rights metadata is not a legal license.
- Treat the app as a **local single-user tool**. It has no user authentication or multi-tenant access controls. Do not expose its services on an untrusted network. Back up data before changing versions or removing volumes.
- Optional services, including Ollama, ComfyUI, Piper and custom local sound/video/lip-sync servers, are separately installed and configured. A configured service may fail or produce poor results. Use only trusted, non-billable local services unless an enforceable paid budget mechanism has separately been established.

## Install and start with Docker

1. Install and start Docker Desktop for your operating system.
2. Open a terminal in the folder containing `docker-compose.yml` (the **project root**). On this computer it is `/Users/cesarBlue/NovelStudioAI`; your path can differ.
3. If you need configuration overrides, copy `.env.example` to `.env`. The defaults use the mock Director, mock images, and system speech. Keep `.env` private.
4. Run `docker compose up --build`. Docker builds the API, worker and frontend and creates persistent storage. The first build may download base images and dependencies.
5. Visit `http://127.0.0.1:5173`. If you set `NOVELSTUDIO_FRONTEND_PORT`, use that port instead.
6. To stop, press Control+C in the terminal and run `docker compose down`. Do **not** use `docker compose down -v` if you want to retain the storage volume.

The Compose configuration was not started during this documentation audit. A previous isolated macOS/Lima smoke result is documented in the repository; that is not proof of your machine's installation.

## Alternative local development setup

This is for users comfortable with a terminal. Install Python 3.12+, Node.js 22, FFmpeg, FFprobe and an appropriate local speech engine. From the project root:

```bash
python3.12 -m venv .venv
. .venv/bin/activate
pip install -r backend/requirements.txt
alembic -c backend/alembic.ini upgrade head
uvicorn backend.api.main:app --reload
```

In a second terminal, activate the same environment and run `python -m backend.jobs.worker`. In a third, run `cd frontend`, `npm ci`, then `npm run dev`. Open the URL printed by Vite. `NOVELSTUDIO_STORAGE` can change the storage directory; API and worker must use the same database and storage. Default local data is under `storage/`. The browser capture used an isolated temporary database and no worker; a subsequent idle-worker startup used an empty queue.

## Navigation

The left sidebar contains **Library**, **Novel workspace**, **Character studio**, **Story timeline**, **Episode studio** and **Settings**. Select a project in Library before opening project-specific views. The interface can scroll far down; the sidebar remains at the left.

![Library dashboard and navigation](screenshots/01-dashboard.png)

## Create a novel and import chapters

1. In Library, enter a name, select one of the available styles and click **Create novel**.
2. In Novel workspace, change **Visual style** if needed. A new style affects later analysis; previously saved prompts and queued snapshots do not change automatically.
3. Under **Import a chapter**, type a title and paste text, then click **Add chapter**. The app assigns the next chapter number.
4. For files, use the chooser and select up to 20 permitted TXT, EPUB or PDF files. The selected order becomes the import order. The standard importer combines each file into one chapter. Alternatively, open **Review EPUB, TXT or PDF sections before import**, select an EPUB, UTF-8 TXT or PDF file, review and edit its reading-order, detected-heading or PDF page-group candidates, use **Split at cursor**, **Merge with next section** or the move controls if needed, select the reviewed sections (or use **Select all** after reviewing), and click **Import selected sections**. The app imports in sequential batches of up to 20; confirmed batches remain saved if a later batch fails. Check any uncertain batch before retrying; when its receipt confirms the import, the open preview removes those sections. You can optionally choose a starting episode number at or above the next available number. Up to 500 sections and 4,000,000 extracted characters can be previewed. The list is paged; unselected sections remain available after a successful batch. Import or explicitly discard the in-memory preview before leaving the workspace or choosing another file. EPUB sections, detected TXT headings and PDF page groups do not reliably correspond to chapter boundaries, so review them before import. This control was added after these audit screenshots and has offline tests only. Files have size and extracted-text limits; encrypted/DRM content and scanned PDFs without extractable text are not supported. The reviewer lists PDF pages with no extractable text; check those pages in the original before importing.
5. Search or select **Open** beside a chapter. You can select analyzed chapters for batch production further down the workspace.

![Novel workspace before adding a chapter](screenshots/19-workspace-import-detail.png)

![Chapter form containing original sample text](screenshots/24-chapter-entry-detail.png)

![Chapter list after the sample is saved](screenshots/20-chapter-detail.png)

## Analyze and correct a chapter

1. Open the chapter; Episode Studio shows its number, title, analysis mode and saved revision.
2. Choose **Preserve source** to retain the source, or **Abridged excerpt** to select portions. Abridgement is not a generated summary.
3. Click **Analyze chapter**. In default mode the offline Director applies simple rules. A separately configured model may generate richer plans but has not been proven reliable. Offline analysis, new plan saves and new jobs allow at most 5,000 speech and narration segments. Split or edit larger chapters before production; historical plans remain readable.
4. Inspect every scene and segment. The original demo produced five scenes and identified Mira and Rowan, but assigned Rowan's second quotation to Narrator. Correct speakers, text, scene prompts, emotions, camera choices and other fields before saving.
5. Review the source-text comparison: it normalizes whitespace and removes quotation marks, and cannot verify speaker attribution. Formatting at segment boundaries can also produce a warning. Select **Save plan** after editing. **Discard edits and reload saved plan** replaces current unsaved work. Save or discard edits before leaving the editor or starting another analysis. If analysis finishes while you are editing, copy your draft before reloading the new saved plan. A revision conflict requires reloading and reviewing differences.
6. **Production estimate** uses optional planning assumptions. It is not a quote, invoice or approval to spend.

![Episode Studio before analysis](screenshots/25-episode-before-detail.png)

## Character Studio

After analysis, select **Character studio**. Each card contains a name and controls for:

- **Profile and aliases:** appearance, apparent age, personality, hair, eyes, clothing and other descriptive details. Save the profile after editing. Aliases with a known-from chapter can be used in chapter-specific matching; undated aliases are excluded from those suggestions.
- **Voice provider and offline voice:** choose the backend default, system speech, Piper or a local voice service, when configured. The chosen identifier persists. More characters than distinct available voices can share a voice; different IDs do not guarantee pleasing or distinct output.
- **Speaking speed and description:** enter a supported speed and save the character. The preview uses the last saved settings. Playback requires the configured speech provider and may create a local preview; it was not assessed in this audit.
- **Character reference library:** add an uploaded illustration or request a candidate through a configured supported provider. Review a candidate, supply metadata and an explicit chapter range, then approve it. Reference use requires a supported ComfyUI conditioning workflow and remains unverified for visual consistency. Mock candidates are placeholders.

![Characters and stored voice choices from the sample](screenshots/07-character-studio.png)

![Expanded character profile fields](screenshots/13-character-profile.png)

![Reference library controls](screenshots/14-character-references.png)

## Story Timeline

Select **Story timeline** for chapter-indexed continuity.

1. Choose a chapter under **Review continuity proposals** and click **Extract proposals**. In default mode this returns source excerpts for manual review, not AI understanding.
2. For each proposal, check the source, category, subject, fact text and chapter range. Use **Find chapter-valid story entities** if appropriate. Accept only a fact you have verified; reject irrelevant proposals.
3. To add a fact directly, choose a category, enter a subject and fact, and set **Known from chapter**. Set a last chapter only if the fact should stop applying later. Click **Add fact**.
4. Review overlapping-fact warnings and explicit keep/dismiss choices. Edit facts when a character's clothing, injury, relationship or other state changes. A record should not claim future knowledge in an earlier chapter.

![Mock continuity proposals awaiting review](screenshots/21-proposal-detail.png)

![A manually added sample fact](screenshots/22-fact-detail.png)

## Episode Studio and tracks

The production plan is a set of scenes containing narration/dialogue/thought segments, prompts and timing. The controls include:

- **Draft scene preview:** approximate local preview; it is not the final encoded output or proof of synchronized timing.
- **Graphical scene timeline:** select an item or drag it within its track; use the accessible start field where offered. Displayed automatic starts and Director estimates are not measured audio durations.
- **Edit tracks:** move or edit speech and adjust scene-relative offsets and gains.
- **Visual cuts and music clips:** assign uploaded novel-owned images and music, set starts, duration, gain and fades. Music clips may overlap. Some controls require an uploaded asset.
- **Scene editor:** alter descriptions, visual prompts, camera movement, dialogue, audio cues, effects and animation priority. Select individual speech, sound or image assets for regeneration where supported. Required numeric timeline fields can be cleared and retyped. An unfinished number blocks saving, generation, preview and structural rearrangement; correct it or reload the saved plan to discard incomplete number drafts. This behavior was added after the screenshots and has offline tests only.
- **Parallax mask:** an experimental manually uploaded black-and-white foreground mask must match the illustration dimensions and obey the scene restrictions. Quality is not verified.
- **Advanced plan JSON:** exposes technical plan data. Edit only if you understand it; invalid data is rejected. It is not necessary for ordinary review.
- **Animation allocation preview:** estimates scene allocation against assumed prices and saved revision. Local animation/lip-sync need separately configured services; a planning estimate is not a provider guarantee.

![Graphical scene timeline; mock estimates, not measured audio](screenshots/10-timeline-detail.png)

![Track editing controls](screenshots/11-track-editing.png)

## Artwork, music and sound effects

In **Novel workspace**, upload authorized PNG/JPEG/WebP illustrations, an MP3/WAV/M4A music track, or supported sound-effect files. The app offers simple local procedural sounds and optional local sound-service configuration. Procedural tones/noise are not AI-generated recordings. Music may be looped and ducked beneath foreground audio.

Within Episode Studio, select **Novel track**, **Synthesized placeholder**, or **No background music**. Assign uploaded images/cues to the intended scene. Avoid assuming a supplied asset's license permits publication. The app does not currently include a licensed music marketplace.

## Settings and providers

Settings shows provider choices, planning rates, recurring production, storage and spending status. The provider selector affects future work; queued jobs retain snapshots.

- **Director:** offline mock, Ollama or a local chat service. Local model and endpoint must be separately configured.
- **Voice:** system speech, local HTTP voice or Piper. Piper requires an executable and licensed model files in both API and worker environments. No voice-cloning feature is included.
- **Image:** offline storyboard placeholder or compatible local ComfyUI. A local checkpoint and model revision must be configured separately.
- **Video/lip sync:** still images, optional local animation/SVD and optional local lip-sync services. No model/server is bundled.
- **Local endpoints and models:** enter only trusted local service configuration. Settings restricts accepted local origins; saving a choice does not test quality or service availability.
- **API credentials:** if future/experimental backend configuration requires credentials, provide them only on the backend through your private `.env` or environment configuration, never in the browser, screenshots, source control or chat. OpenAI/Runpod image adapters are present for development but paid episode generation remains blocked; adding a key does not enable it or guarantee a cap.
- **Check availability:** a configuration/connectivity check, not proof of model quality or successful episode production.

![Settings overview](screenshots/23-settings-detail.png)

![Local provider configuration section](screenshots/15-provider-configuration.png)

## Costs and spending

**Planning rates** are user-supplied assumptions. Blank values mean unknown. The dashboard and Settings distinguish estimates, reservations and known confirmed amounts. A known subtotal is not a complete invoice. The app cannot currently guarantee an external provider's exact episode/monthly invoice limit, including idle and infrastructure costs, and paid generation remains disabled. Never infer that a zero estimate means a service is free.

![Paid-provider status and spending information](screenshots/16-spending.png)

## Generate, monitor and export

After reviewing and saving the plan, configure the maximum image attempts, narrator/music volume, ducking, resolution, encoder, quality, subtitles and aspect ratio. The CPU encoder is the normal choice; the Mac VideoToolbox option is experimental and may be unavailable in Docker. The preview resolution is lower quality and does not prove a higher-resolution run.

When the worker and required services are correctly running, **Generate episode** queues a job. This action actually creates media and was **not** run for this audit. Watch the job's real state and errors. If completed, the Episode preview area presents a player and links for **MP4**, **MP3**, and **SRT**. M4A export is not currently provided. Review the final media for voice attribution, image consistency, music rights, subtitle timing and audio levels before sharing. The audit did not produce a new playable output or verify the links.

![Output configuration controls; the audit did not start a render](screenshots/12-export-controls.png)

## Batch, scheduling and recovery

- In Novel workspace, select up to 20 chapters with saved plans and use **Queue selected**. The batch shares selected render options; each episode has its own attempt limit. Paid generation is unavailable.
- Episode and batch schedules accept local date/time and optional approval expiration; check the displayed UTC instant around daylight-saving changes. Settings can create a bounded recurring series from an eligible future scheduled job. These operational workflows have offline coverage but require real restart/browser verification.
- Cancel active jobs with the visible control. A running provider may not stop instantly. Completed output can be removed through the UI; that removes episode files, while job/cost history is retained.
- For a lost response, follow the on-screen **check status** and pending-operation controls. An absent receipt does not prove the original request stopped. Releasing an unverifiable receipt after manual review can permit duplicate work. Clearing browser storage, multiple tabs or older unkeyed clients weaken the recovery guarantee.

## Save, reopen, back up and stop

Novel/chapter records and saved plans are persisted. Reopen a project from Library and choose a chapter. Use episode history to select earlier jobs and any completed exports still present. Save the plan after edits; queued jobs use their own snapshot rather than later edits.

In Settings, **Check referenced files** reports missing or unsafe references for saved images, sound assets, novel music and completed jobs’ primary output files. It checks at most 5,000 references and lists at most 100 unavailable items; the screen warns if either limit is reached. It does not open files or verify their contents, playback, or all job artifacts. The screenshots in this manual predate this control.

For backup, stop the services and copy the **entire application storage volume and its SQLite database together**. For a local non-Docker setup, inspect `NOVELSTUDIO_STORAGE` or the default `storage/` folder. Test a restore in a separate environment before relying on the backup; a full restore was not tested in this audit. For a native installation with the default SQLite database, the README describes a new terminal-based offline archive and restore tool. Stop the API, worker and all other writers first. Archives are unencrypted, are not authenticated, and contain private story text and assets. Store them privately and restore only trusted archives. Restore only to a new directory and inspect it before use. If a restore fails or is interrupted, the application refuses to use the marked incomplete directory; inspect and remove that directory before retrying. The tool has synthetic offline tests, not a verified Docker-volume restore. It excludes external databases and models outside storage. Keep `.env` and backups private. To stop Compose use `docker compose down`, without `-v`.

## Worked example and audit boundary

The screenshots use the repository's original `sample/the-lantern-at-worlds-end.txt`. In an isolated temporary database we created “The Lantern at World's End - audit demonstration,” pasted the chapter, ran the offline Director, inspected the five-scene plan and character cards, generated mock continuity excerpt proposals and added a manual Mira fact. The Rowan attribution error described above demonstrates why correction is necessary.

The documentation session stopped there. No worker ran during browser capture, and no finished episode was generated, played or exported. An idle worker was later started briefly against the empty audit queue. To continue in your own environment, correct and save the plan, configure authorized working assets/providers and worker, and only then choose **Generate episode**. A successful output depends on your configuration and must be independently reviewed; the screenshots are not evidence of a completed episode.

## Troubleshooting

| Symptom | What to check |
|---|---|
| Browser cannot connect | Docker/terminal is running, ports are free, and you used the configured frontend port. Inspect Compose logs without sharing secrets. |
| No novel appears | Return to Library and open the correct project. Verify you are using the same storage volume/configuration. |
| Import fails | Use authorized, unencrypted TXT/EPUB/PDF within limits. A scanned PDF may not contain extractable text. Split a large book into chapters. |
| Wrong/missing speaker | Edit the segment manually and save. The mock Director uses simple rules and can misattribute dialogue. |
| Voice preview fails | Check the selected provider, installed system voice/Piper files, backend configuration and logs. Do not reset an uncertain local-service preview until you have checked whether it is still running. |
| Illustration is a placeholder | Default image provider is mock. Configure a separate supported ComfyUI/model and verify it; no quality guarantee is made. |
| Reference is unavailable | Check project ownership, approval and chapter range, and whether the selected image provider supports conditioning. |
| Job is queued indefinitely | Check that the worker is running and the job is not scheduled for the future or paused. |
| Job failed | Read its error and check provider/asset/FFmpeg configuration, storage and limits. Retry with existing assets only after reviewing uncertain submissions. |
| No MP4/MP3/SRT link | A successful completed job with retained output is required. Removing output deletes files while retaining history. |
| Paid generation disabled | This is intentional until a strict provider-side invoice cap is proven. A saved key or planning rate cannot enable it safely. |
| Settings or plan conflict | Preserve your draft, inspect the current version and use the explicit reload/recovery control before retrying. |
| Storage recovery warning | Do not clear local storage blindly. Check the receipt, cancel a still-pending key safely, or review history before releasing an unverifiable operation. |

## Known limitations

No comprehensive real-provider/browser-to-export acceptance was performed in this audit. Full automatic narrative comprehension, consistent character imagery, expressive multi-voice performance, battle animation, lip synchronization and professional audio mix are not proven. Many requested hosted providers and licensed music are unavailable. Paid calls are disabled. A real image/voice/video model is not bundled. Local services may be slow or require expensive hardware. The app has no authentication and is not ready for untrusted multi-user hosting. See [APPLICATION_AUDIT.md](APPLICATION_AUDIT.md), [FEATURE_MATRIX.md](FEATURE_MATRIX.md) and [REMAINING_DEVELOPMENT_PLAN.md](REMAINING_DEVELOPMENT_PLAN.md) for evidence and remaining work.
