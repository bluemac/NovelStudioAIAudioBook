# NovelStudio AI: getting started on a Mac

NovelStudio organizes authorized novel text into editable scenes and can assemble narration, character speech, illustrations, animation, sound, music and subtitles into an episode. The default Director and illustrations are offline placeholders. A configured image provider or your own illustrations are needed for AI artwork; review all generated content. Real provider interoperability, a current end-to-end render and playback have not been verified in this release exercise.

## Install and start

1. Install [Docker Desktop for Mac](https://www.docker.com/products/docker-desktop/) and start it. Make sure your Mac has enough free disk space for images, audio and video.
2. Open Terminal and run:

   ```sh
   cd /Users/cesarBlue/NovelStudioAI
   test -f .env || cp .env.example .env
   docker compose up --build
   ```

   On another Mac, replace the path with the folder where you saved NovelStudio. The copy command preserves an existing `.env`. The first build can take several minutes.
3. Open **http://localhost:5173**. Leave Terminal and Docker running while working. The API reference is at **http://localhost:8000/docs**.
4. To stop, press Control-C in the terminal, then run `docker compose down`. Project data is kept in a Docker named volume; do not remove the volume if you want to retain it. To restart, run `docker compose up` in the project folder.

The supplied Compose path has not been tested on a clean host in this release exercise. A native development alternative is documented under “Development without Docker” in [README](../README.md).

## Configure providers

In **Settings**, choose a Director, image, voice and animation provider and use **Check availability**. “Configured” means settings were found; it does not prove the provider works. Offline choices avoid paid calls, but the offline image provider produces placeholders. ComfyUI, Ollama, Piper and other local services/models require separate installation and configuration.

For a paid provider, edit `/Users/cesarBlue/NovelStudioAI/.env` on this Mac. Start with the corresponding commented examples in [.env.example](../.env.example): enter the backend-only API key, provider-specific endpoint/model and conservative rates; set `MONTHLY_BUDGET_USD`, set `NOVELSTUDIO_ENABLE_PAID_GENERATION=true`, and restart both API and worker with `docker compose up -d`. Select the provider in Settings. For RunPod images, configure a compatible serverless ComfyUI endpoint, checkpoint and `RUNPOD_API_KEY`; an account key alone does not create the endpoint. For other supported choices and exact variables, see **Provider and cost status** in [README](../README.md).

Never put keys in a chapter, frontend field or Git. Use only content, voices, images and music you are authorized to use. Cost estimates and application reservations are not guaranteed invoice ceilings: startup, idle time, failed calls and provider billing can cost more. Review the estimate and explicitly confirm each paid operation; configure provider-side limits where available. Paid generation is disabled by default. If a request's outcome is uncertain, check its recovery control, provider dashboard and billing before retrying.

## Create an episode

1. In **Dashboard**, create a novel and choose a visual style. Open it in **Novel workspace**.
2. Paste a chapter or import authorized TXT, EPUB or PDF files. For a whole novel, use **Review EPUB, TXT or PDF sections before import**. Review the proposed boundaries, edit titles and text, split, merge or reorder as needed, select sections and import them. For work you cannot finish in one sitting, **Download import draft** saves a private JSON file containing the text; restore it from the same control later. Restored sections are unselected: compare with already imported chapters to avoid duplicates. PDF pages with no extractable text need separate review; scanned PDFs require OCR outside NovelStudio.
3. Open a chapter. Before analyzing it, use **Edit imported chapter before analysis** if the imported source or title needs correction. After analysis, correct the editable production plan; changing the original chapter source after production history exists is not supported.

   To turn speech from an authorized video into chapter text, open the novel workspace and expand **Transcribe a video into chapter text**. Choose an MP4, MOV, MKV or WebM file up to 2 GB, confirm your authorization, and select **Upload and transcribe**. The background worker extracts the audio and runs Faster Whisper locally. The first run downloads model weights and needs internet access; your video and audio are not sent to a transcription provider. Transcription can take a long time on CPU and may delay other queued jobs. Once complete, select **Review transcript**, correct the text and title, select **Use in chapter form**, then create the chapter using the chapter form. Speakers are not automatically labeled and accuracy varies. In the transcript review, select **Find character names** to scan for repeated names, check the suggestions, and add selected names to Character Studio; this local heuristic can miss names or suggest non-characters. It does not automatically match names to images. The source video is removed after success; failed uploads remain for retry and can be removed from the job list. Temporary audio is deleted after processing. Restarting the worker requeues interrupted transcriptions.
4. In **Episode Studio**, choose **Preserve source** and analyze the chapter. Paid Directors require their own cost approval. Review every scene, character, speaker, thought, emotion, location, prompt, camera and continuity note. Correct mistakes in the scene editor and save the plan. Review flagged suggestions; source comparison does not prove speaker attribution or factual accuracy. Abridged mode selects excerpts and is not a summary.
5. Open **Character Studio**. Create missing characters with **Add character**, then edit profiles and assign voices. Preview available voices and approve reference images. Voice assignments persist; separately approved paid previews can incur charges. **Clone an authorized voice** can create an ElevenLabs voice from speech samples after consent and cost confirmation; the provider integration has only been tested offline. Without enough distinct configured voices, characters may share one.
   To choose a voice sample from an authorized video, open the character in **Character Studio**, expand **Clone an authorized voice**, then **Extract a voice sample from a video**. Choose the video, play it and mark start and end (up to 60 seconds), confirm authorization and extract the sample. Listen, download it if you want to keep it, or select **Use this sample for this character** to load it into the cloning form. To suggest a time range, select **Load transcripts and chapters**, choose a timed transcription and a chapter plan with reviewed dialogue assigned to characters, then select **Automatically select dialogue segment**. Older transcripts have no timestamps; transcribe the video again. Choose the same video for extraction and listen carefully: text matching does not prove who performed a line. Extraction does not identify or separate speakers and does not remove music; select clean, isolated speech. **Automatically select a system voice** compares approximate pitch and tone with local system voices and assigns a choice while avoiding other characters’ voices when possible. It is not speaker identification or cloning; listen and adjust the result. Set the character voice provider to System speech before using it. Samples stay in the browser until used or downloaded. Creating a voice clone requires the voice owner's authorization, configured ElevenLabs credentials, paid generation and explicit approval; selecting a sample alone does not create or assign a voice.

6. In the novel workspace, upload authorized illustrations, sound effects and music or use a configured generator. **Extract character references from a video** accepts an authorized local MP4, MOV, MKV or WebM (up to 2 GB) and saves up to 120 sampled frames into the image library without extracting audio. Review the candidates and approve suitable frames in each character’s reference library; extraction does not identify characters automatically, and some appearances may be missed. In Episode Studio, assign scene images and sound cues, set their timing and levels, edit subtitles, and choose camera and transition settings. Approved character references can be used by providers that support them; visual consistency is not guaranteed.
7. Choose output resolution and aspect ratio. Economy uses stills and local camera effects. If configured, review an animation allocation for Cinematic or Full mode; optional local lip sync applies only to eligible scenes. Select an image-attempt limit, review the combined estimate, and confirm paid work when prompted. **Generate episode** creates a background job.
8. Watch its actual status in Episode Studio. On completion, preview the video and use the available MP4, MP3, M4A and SRT export controls. Inspect playback, speech, timing, credits and rights before sharing. Failed jobs display an error and can be retried; check any uncertain paid request first. Scene and individual asset regeneration controls let you retain other assets where supported.

The original sample text is [The Lantern at World's End](../sample/the-lantern-at-worlds-end.txt). Do not initiate a real generation until you are ready to incur any configured provider charges.

## Troubleshooting

- **Page does not open:** check Docker Desktop and the terminal output, then restart Compose. Check ports 5173 and 8000.
- **Provider unavailable:** check Settings, backend `.env`, required service/endpoint/model, credentials and rates; restart API and worker after changing `.env`. A configured status does not confirm a live model.
- **No AI artwork:** the default image provider creates placeholders. Select and configure a supported image provider, or upload authorized artwork.
- **Preview or generation fails:** inspect the job error and provider configuration. Confirm the worker is running. A failed paid request may still be billable; use its recovery control before another attempt.
- **Imported chapters are wrong:** review and correct candidate boundaries before importing. Older saved drafts can contain chapters already imported. Source editing after a plan or production history exists is not available.
- **No output yet:** jobs must complete before exports are available. Do not assume generated media is valid until played and reviewed.
- **Moving or backing up:** the Compose database and media are in its named volume, not in the Git repository. Consult the storage/backup section of the README before moving or deleting it.

For deferred checks and known limits, see [LIVE_VERIFICATION.md](../LIVE_VERIFICATION.md) and [DEFERRED_ENHANCEMENTS.md](../DEFERRED_ENHANCEMENTS.md). Older audit documents and screenshots describe an earlier state and are historical.
