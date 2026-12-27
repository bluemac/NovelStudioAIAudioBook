# Getting started with NovelStudio AI

**Who this is for:** someone new to the application. This guide describes the current local prototype, not a promise of finished professional AI animation. For detailed controls, see [USER_MANUAL.md](USER_MANUAL.md); for current limitations, see [FEATURE_MATRIX.md](FEATURE_MATRIX.md).

## Before you begin

NovelStudio organizes a story into chapters, proposes a scene plan, lets you edit voices and visuals, and can assemble a video on your own computer when its worker and media tools are correctly configured. Its default Director and illustrations are **mock placeholders**. You must check the plan, own or have permission to use the text and assets, and understand that paid providers and a licensed music catalog are unavailable. The sample demonstration below stops before generating media; no video was created during this documentation session.

### You need

- A computer with enough free storage and memory for your source material and videos. Large models and 4K video can require substantial hardware; no minimum production specification has been established.
- Docker Desktop with Docker Compose, or the Python/Node/FFmpeg setup in the [manual](USER_MANUAL.md#alternative-local-development-setup).
- A local copy of this repository. The project root is the folder containing `docker-compose.yml`, `backend/` and `frontend/`.
- Original or authorized novel text. TXT, EPUB and PDF imports are supported without bypassing DRM. The standard importer treats one file as one chapter. The newer preview lets you review EPUB reading-order sections, detected English TXT headings or PDF pages grouped after detected headings as candidate chapters; boundaries are not guaranteed.
- A local speech engine for real voice output and, for real AI illustrations, a separately installed compatible ComfyUI and model. None is a guarantee of quality or compatibility. No paid API key is needed for the default mock mode.

## 1. Start the application

1. Open a terminal. Change into the project root. For example, on this computer the project is now located at:

   ```bash
   cd /Users/cesarBlue/NovelStudioAI
   ```

   Your folder path may be different. Do not type `cd` and the example path if your copy is elsewhere.
2. Start Docker Desktop and wait until it is ready.
3. Optional: copy `.env.example` to `.env` in the project root if you need to configure local services. Keep `.env` private; do not put keys in chat or commit it.
4. In the project root run:

   ```bash
   docker compose up --build
   ```

5. Open **http://127.0.0.1:5173** in your browser. Leave the terminal and Docker running. To stop the services, press **Control+C** in the terminal, then run `docker compose down` from the same folder. Do not add `-v`: removing the volume removes stored application data.

The Compose path was not rerun during this audit; see the repository README and troubleshooting section if your setup differs. The screenshots below were captured using an isolated local development setup with a mock Director, no worker and no media rendering.

## 2. Create a project

On **Library**, type a name in **Name your novel project**, choose a visual style and select **Create novel**. The dashboard's usage totals are estimates or known subtotals, not a verified provider bill.

![Actual Library screen with empty demo library](screenshots/01-dashboard.png)

## 3. Add a chapter

In **Novel workspace**, enter a chapter title and paste your text, then choose **Add chapter**. Alternatively use the file chooser to select up to 20 authorized files. The standard importer treats each file as one chapter. For an EPUB, UTF-8 TXT or PDF file, open **Review EPUB, TXT or PDF sections before import**, choose the file, review and edit the candidates, split, merge or reorder candidates if needed, select the reviewed sections (or choose **Select all** after reviewing), and choose **Import selected sections**. Imports run in batches of up to 20; confirmed batches remain saved if a later batch stops. Check any uncertain batch before retrying; when its receipt confirms the import, the open preview removes those sections. You can optionally choose a starting episode number at or above the next available number. A section can contain part of a chapter or several chapters; review its boundaries. PDF pages with no extractable text are listed for you to check in the original. Import or discard the in-memory preview before leaving the workspace or choosing another file. This newer control was added after the screenshots and has offline tests only. To analyze unplanned chapters together with the offline or a configured local Director, use **Analyze unplanned chapters** in Novel workspace. The operation runs while the view is open, is not a persistent background job, and stops on errors; check saved plans before retrying. Paid Directors require individual cost approval. Select **Open** on a saved chapter. Before its first analysis, use **Edit imported chapter before analysis** if you need to correct the title or text, then save. The app protects existing plans and production history; story facts entered separately are not changed. Review the resulting plan.

![Novel workspace and chapter entry form with original sample text](screenshots/24-chapter-entry-detail.png)

## 4. Analyze and review

In **Episode studio**, choose **Preserve source** or **Abridged excerpt** and select **Analyze chapter**. The default mock uses simple rules, not a full AI model. Review each scene, speaker, text, camera and prompt carefully. In the audit example it attributed one of Rowan's lines to Narrator. Open a scene or **Edit tracks** to correct errors, then select **Save plan**. Save or discard plan edits before leaving or analyzing again. Abridged mode selects excerpts; it is not an AI-written summary.

![Episode Studio before analysis](screenshots/25-episode-before-detail.png)

![Graphical timeline from mock analysis; durations are estimates](screenshots/10-timeline-detail.png)

## 5. Set up characters and continuity

Open **Character studio** to edit voice provider, voice ID, speaking speed, description and profile. Save the character before previewing a voice. A selected voice is only a configuration: distinct real audio depends on the installed provider and voice models. Reference-sheet candidates require a compatible provider and must be reviewed and approved; consistency is not guaranteed.

Open **Story timeline** to record chapter-scoped facts and review proposals. Default proposals are source excerpts to edit manually, not semantic extraction. Set the first chapter in which a fact is known so later knowledge is not intentionally supplied to earlier episodes.

![Character Studio in the isolated mock project](screenshots/07-character-studio.png)

![Story Timeline and manual fact form](screenshots/08-story-timeline.png)

## 6. Add licensed assets and prepare output

In **Novel workspace**, optionally upload authorized illustrations, music and sound effects. In Episode Studio select the music source, review scene/track choices, and set image attempts, volume, resolution and aspect ratio. Estimates are planning assumptions, not a spending guarantee.

A real render requires a running worker and working speech, image and FFmpeg configuration. When those are available and you decide to proceed, **Generate episode** queues work; processing time varies. On a completed job, the episode preview and download links appear for MP4, MP3 and SRT. The audit did not create a job or verify those links with a new output. If it fails, inspect the error and retry/recovery controls rather than repeatedly submitting an uncertain request.

![Actual episode controls; no generated video was produced in this audit](screenshots/12-export-controls.png)

## 7. Reopen and back up

Return to **Library** and open your project; select its chapter and use episode history to locate saved jobs. Compose stores application data in a Docker volume. Stop the application and back up the database **and the complete storage volume together** before migration or deletion; the repository's README explains the storage layout. Restore procedures have not been verified by this audit.

## If something goes wrong

- **Page does not open:** ensure Docker Desktop is running, the Compose services started without errors, and port 5173 is free. If you changed `NOVELSTUDIO_FRONTEND_PORT`, use that port.
- **No realistic artwork:** default images are placeholders. A separate supported ComfyUI service/model is required; configuration does not prove it works.
- **Speaker is wrong:** edit the plan and save it. The default Director can misattribute dialogue.
- **Job stays queued:** check the worker service. The documentation screenshots deliberately used no worker.
- **Paid provider unavailable:** this is intentional. The application cannot currently prove the required strict provider invoice cap.
- **A retry or creation is uncertain:** use the displayed status check. A missing receipt can mean a request is still in progress; cancel the pending operation only through its recovery control. Do not remove browser storage to force a retry.
- **Data or a model is missing:** see [USER_MANUAL.md](USER_MANUAL.md#troubleshooting) and [APPLICATION_AUDIT.md](APPLICATION_AUDIT.md).
