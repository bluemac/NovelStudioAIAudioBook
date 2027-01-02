# NovelStudio AI

## Autopilot quick start

Choose **Autopilot** in the workspace. Select an existing project, or enter a new project title and paste story text or select a TXT, EPUB, or PDF. Choose production settings; existing projects retain their visual style and saved editorial selections. **Simulate planning only** is enabled initially: the worker creates chapters and editable plans but no video. Runs remain available after leaving the page. Use the existing studios to review results.

For a real run, configure the required providers and backend credentials, open **Advanced settings**, disable simulation, and enter a maximum estimated spend and animation limit. Select **Create Video**, review the displayed scope and confirm applicable paid work. The run continues in the worker after the page closes. When complete, select it in **Production runs** to preview and download its available outputs.

Autopilot provider paths, reference creation and multi-chapter packaging are implemented but have not been live verified. Paid planning may require a bounded approval, followed by one grouped reference-and-production approval; material changes require renewed approval. Real production requires configured providers and a running worker. See [AUTOPILOT_UPGRADE_STATUS.md](AUTOPILOT_UPGRADE_STATUS.md) for exact limitations and deferred live verification. Applying migrations through `0089` requires the normal backend migration procedure; back up existing data before updates.


A single-user local cinematic audiobook studio with editable production plans, character and continuity tools, supported AI provider integrations, and an FFmpeg-based episode pipeline. Start with the [Mac getting-started guide](docs/V1_GETTING_STARTED.md). Provider integrations and current rendering/playback require the separately authorized checks in [LIVE_VERIFICATION.md](LIVE_VERIFICATION.md); mock artwork is a placeholder. See [DEFERRED_ENHANCEMENTS.md](DEFERRED_ENHANCEMENTS.md) for known limits. Older audit documents and screenshots describe a historical state.

## Tailscale access

To use the local studio through Tailscale Serve, set `NOVELSTUDIO_TAILSCALE_HOST` in the backend `.env` to this Mac's exact MagicDNS name (without `https://` or a port), then restart the API and frontend. Configure Tailscale Serve for the frontend port and use its HTTPS URL on a device signed into the same tailnet. Enabling Serve may require a tailnet administrator. The application accepts only the explicitly configured hostname; do not enable Tailscale Funnel for private studio access.

## Start with Docker

Install Docker Desktop or Docker Engine with Compose, then from this directory run:

```sh
docker compose up --build
```

Open http://localhost:5173. API documentation is at http://localhost:8000/docs. A named Docker volume persists the database, cache, and episode files. The API runs migrations at startup. The worker is deliberately single-process: do not scale it to multiple replicas. It recovers interrupted jobs at startup; cancellation interrupts FFmpeg operations and is also checked between scene-processing steps; a speech or provider request may finish before cancellation takes effect. To stop, run `docker compose down`. The isolated Compose smoke test passed on macOS Intel with a Lima Linux VM, Docker Engine 29.10.2, and Compose 2.35.1 on 2026-12-18; native Linux and Windows remain unverified. To run the isolated Compose acceptance smoke test on a host with Docker, run `python3 scripts/compose_smoke.py` using temporary loopback ports. It forces mock providers, renders and decodes an episode, checks persistence after restart, and removes only its uniquely named test project and volume.

Migration 0047 stops without deleting jobs if an older database contains multiple active reference-generation jobs for the same character, including a finalizing job. If startup reports this conflict, stop the worker and back up the database and storage before reviewing the conflicting job records and resolving the overlap. Retry the migration only after confirming which job should remain active.

Create a novel, paste text or upload up to 20 authorized TXT, EPUB, or PDF files at a time, open the chapter, optionally use **Edit imported chapter before analysis** to correct its title or source, and select **Analyze chapter**. Source corrections are available before any plan or production history exists; correcting source advances the chapter revision to protect against concurrent analysis. For an EPUB, UTF-8 TXT or PDF file, **Review EPUB, TXT or PDF sections before import** previews up to 500 candidate sections (EPUB reading order, detected English TXT headings or PDF pages grouped after detected headings); review/edit them, split at the cursor, merge adjacent sections or reorder candidates, and import the selected sections in sequential batches of up to 20. You can select all reviewed sections; already imported batches remain saved if a later batch stops, and an uncertain batch must be checked before retrying; when its receipt confirms the import, the open preview removes those sections. You can optionally choose a starting episode number at or above the next available number. PDF pages without extractable text are listed for review. A section is only a candidate, not a guaranteed chapter boundary; preview text is kept in memory unless you download a private import draft; restored drafts require review before import. The preview path has offline tests but has not been browser-verified. Offline analysis, new plan saves and new job preparation reject more than 5,000 speech and narration segments. Split or edit those chapters before production; historical plans remain readable and existing queued jobs are unchanged. Optionally attach a track you are licensed to use in the novel workspace; it is looped and ducked under the speech. Upload authorized illustrations and sound effects to the same workspace and assign them to scenes. In the scene editor, review the Director’s sound suggestions; the exact-match action can add uniquely named library sounds at the start of a scene for further timing and volume edits. Review and edit scenes in the timeline (or edit the advanced JSON). The scene editor can suggest chapter-valid appearance, clothing, injury and weapon facts for directly named characters; review and apply them to prompts in groups of up to ten per scene. Aliases are not inferred. Set the image-attempt limit, output size, render quality, aspect ratio and audio levels, then select **Generate episode**. The episode page shows actual persisted job state; on completion, preview the MP4 and download MP4, MP3, M4A, or SRT when available. M4A is produced for new jobs; older episodes may not have it. Retry a failed job from the same screen. The episode-history selector retains access to the latest 100 jobs for the selected chapter, including older completed exports. The original story is `sample/the-lantern-at-worlds-end.txt`; `sample/sample-cinematic-art.mp4` is a 64.8-second 720p render using pre-generated AI artwork, system speech, and a synthesized score. See `sample/README.md` for provenance and reproduction.

In Novel workspace, **Analyze unplanned chapters** processes up to 500 chapters in episode order using the offline or a configured local Director, without overwriting existing plans. Review every resulting plan. The operation runs in the open view, is not a persistent background job, and stops after the current request if you leave, and stops on errors so you can refresh and check the saved plan before retrying. Paid Directors require individual cost review and approval; local services must be trusted not to forward paid requests.

Choose the novel's visual style when creating it or change it in the novel workspace. New analyses use the current style; previously saved scene prompts and queued jobs do not change automatically. To queue several episodes, first analyze and save each chapter's plan, then select up to 20 chapters in the novel workspace and use **Queue selected**. The batch shares render options and per-episode image-attempt limits; all jobs are committed together or none are. Each job snapshots its own plan, character voices and speeds, sound cues, and music. For paid image, voice, or RunPod animation providers, select chapters and use **Review selected episode costs**. Review the combined estimate and confirm; the browser queues episodes one at a time through the existing per-episode approval and recovery path. This paid flow is not atomic: it stops at the first rejection or uncertain response, leaving earlier jobs queued. Open the affected chapter and check its request and episode history before retrying. Closing the page stops later submissions. Provider invoices may exceed estimates. When RunPod Hailuo or Runway Kling is configured, the batch review can include a separately bounded animation allocation for each episode; select a final resolution and review the per-scene allocations. A configured local lip-sync service can be explicitly authorized for eligible single-dialogue, single-clip scenes; multi-clip and partial scenes are skipped.

## Development without Docker

Python 3.12+, Node.js 22, FFmpeg, FFprobe and espeak-ng (or macOS `say`) must be installed and on PATH. On macOS the offline voice IDs map to installed system voices. From the project directory:

```sh
python3.12 -m venv .venv
. .venv/bin/activate
pip install -r backend/requirements.txt
alembic -c backend/alembic.ini upgrade head
uvicorn backend.api.main:app --reload
```

In a second terminal, activate the same environment and run `python -m backend.jobs.worker`. In a third terminal, run `cd frontend && npm ci && npm run dev`. Tests run with `python -m pytest -q backend/tests`; frontend builds with `npm run build` in `frontend/`.

Storage defaults to `storage/`, or set `NOVELSTUDIO_STORAGE` to another directory before starting both API and worker. `FFMPEG` and `FFPROBE` can contain absolute paths to the respective binaries. API and worker must share the same database and storage directory.

## Provider and cost status

The default Director, images, and soundtrack are offline mocks; voice uses locally installed speech synthesis. The default configuration makes no paid calls and requires no API keys. Optional Ollama and local ComfyUI adapters are available. OpenAI and RunPod image adapters and a reservation ledger are implemented. Paid calls are disabled by default and require explicit backend opt-in and per-job confirmation; invoice amounts can exceed the estimates. The adapter is tested with a fake HTTP provider, not a live paid account. A live Ollama 7B test timed out after 180 seconds on this CPU-only machine; small 0.5B and 1.5B models changed source text in full-plan tests, so those plans were rejected. In a separate indexed-mode test, a 1.5B model returned a valid plan without changing the source; it misattributed a speaker and invented setting details, so it still required correction. A 0.5B indexed result used invalid indexes and was rejected. A live local ComfyUI v0.2.7 CPU test generated one 256×256, four-step Stable Diffusion 1.5 image and reused it in a 64.8-second preview episode on an Intel Mac. The generated image is visibly low quality; this proves the in-app pipeline, not production-grade visual quality. Automated tests also use a simulated ComfyUI server. ElevenLabs episode speech is implemented with simulated transport and worker tests; live provider compatibility is unverified and paid voice previews require separate approval. RunPod Hailuo image-to-video is implemented with simulated tests, but live provider compatibility and output quality are unverified. OpenAI Realtime speech has simulated transport tests but has not been verified against a live provider. Runway Kling 3 Pro image-to-video is implemented with simulated tests only; live compatibility is unverified. Other Runway/Kling models, FLUX-specific workflows, and licensed music catalogs are **not implemented**. The local SVD workflow and local animation/lip-sync contracts have simulated coverage only. ElevenLabs instant voice cloning is available with explicit owner authorization and cost approval; live interoperability is unverified.

### Paid image generation and estimates

The OpenAI image adapter, Runpod Serverless ComfyUI adapter, and estimate ledger require explicit opt-in before paid jobs are accepted. The Runpod adapter has simulated-HTTP tests only; it has not been tested against the configured endpoint or used in an episode. Before a submission the worker persists an intent and reservation; after receiving a remote ID it persists that ID so retries can poll the same request. If the submission outcome is unknown, automatic resubmission is blocked: inspect the provider account and billing before deciding how to proceed. Reservations remain recorded because failed or uncertain requests can still be charged. It submits a fixed standard-checkpoint workflow and expects a base64 image from the Runpod worker. Approved chapter-valid character references may be sent using the worker’s documented image-input contract; reference PNGs are limited to 6 MiB. This requires a compatible checkpoint and ComfyUI worker; image-to-image conditioning does not guarantee identity. Live compatibility remains unverified. Configure `RUNPOD_API_KEY`, `RUNPOD_IMAGE_MAX_COST_USD`, and `MONTHLY_BUDGET_USD` on the backend; see `.env.example`. Set the non-secret image endpoint ID and checkpoint in Settings under **RunPod endpoints and models**, or use `RUNPOD_ENDPOINT_ID` and `RUNPOD_CHECKPOINT` in the backend environment. Never enter the API key in an endpoint field. A running worker can accrue charges during startup and idle time, and the account-wide hourly limit is not an episode or monthly invoice cap. The endpoint can remain paused while this is unresolved. The [official spend-limit documentation](https://developers.openai.com/api/docs/guides/spend-limits) states that enforcement is not instantaneous, and the image API returns token usage rather than a guaranteed final dollar charge. The configured per-request estimate cannot prove that an external invoice will stay within the user's exact limit. An external invoice can therefore exceed the application reservation limit.

Runway Kling 3 Pro is an optional paid image-to-video provider using Runway's authorized API. Set `VIDEO_PROVIDER=runway_kling`, `RUNWAYML_API_SECRET`, `RUNWAY_VIDEO_6S_MAX_COST_USD`, `RUNWAY_VIDEO_10S_MAX_COST_USD`, `MONTHLY_BUDGET_USD`, and `NOVELSTUDIO_ENABLE_PAID_GENERATION=true` in the backend `.env`, then restart API and worker. Configure conservative prices for each fixed-duration clip after checking current Runway pricing; estimates are not invoices and failed or cancelled tasks may still be charged. Save scene animation prompts and priorities, review and approve an animation allocation, then review and confirm the combined episode estimate before generation. Preview resolution does not send paid video requests. The adapter requests no generated audio and rejects returned video with an audio track. Input image data URIs are limited to 5 MB. Runway returns temporary output URLs; the adapter accepts only the configured CloudFront host (`RUNWAY_OUTPUT_HOST`, default `dnznrvs05pmza.cloudfront.net`, the host in Runway's example). If Runway changes its output host, verify it in the provider account, update the backend configuration and restart the worker before retrying. Recovery of an already recorded task ID uses the current configured host without submitting another task; output links may expire, and an unknown submission cannot be automatically recovered. The host, model availability, provider interoperability, output quality, and playback have not been verified live; only simulated requests and worker tests have run. A recorded task ID can be polled after interruption; an unknown submission is never automatically repeated. See [Runway input requirements](https://docs.dev.runwayml.com/assets/inputs/), [output handling](https://docs.dev.runwayml.com/assets/outputs/), and [pricing](https://docs.dev.runwayml.com/guides/pricing/).

For OpenAI image generation, configure `IMAGE_PROVIDER=openai`, `OPENAI_IMAGE_MODEL`, `OPENAI_IMAGE_QUALITY`, `OPENAI_IMAGE_MAX_COST_USD`, and `MONTHLY_BUDGET_USD` on the backend. No API key is needed to view an estimate. The user-provided per-request value is an estimate, not a verified price. The dashboard labels reservations separately from confirmed charges; confirmed invoice amounts are unavailable. Automated tests replace the HTTP provider with a fake and block outbound network access. Set `NOVELSTUDIO_ENABLE_PAID_GENERATION=true` only when ready for paid work, restart both API and worker, review the current estimate and confirm each job. For a paid image variation, select the scene before reviewing its estimate; changing the selection requires a fresh estimate. Paid episode creation uses a persistent browser recovery key; if the response is lost, check or resolve the request before trying again. Clearing browser storage weakens this recovery. Where available, Web Locks reject simultaneous creation submissions and standalone paid analysis, preview, or sound submissions from another tab; complete cross-tab recovery is not supported. Set provider-side spending controls where available. The paid adapters have not been verified against live services.

RunPod Hailuo image-to-video is an optional paid animation provider. Configure `VIDEO_PROVIDER=runpod_hailuo`, `RUNPOD_API_KEY`, conservative six- and ten-second prices and `MONTHLY_BUDGET_USD` as shown in `.env.example`, opt in to paid generation, and restart the API and worker. In Episode Studio, save the plan, give the desired scenes animation prompts and priorities, select Cinematic or Full in Animation allocation, enter a maximum clip duration and animation reservation limit, estimate and approve the allocation, then review and approve the combined episode estimate. Select a final resolution; Preview never submits paid animation. The provider accepts six- or ten-second clips. Cinematic mode allocates one clip per scene; Full mode can allocate up to 20 six- or ten-second clips per scene within the approved limits. New allocations use a frame near the end of the previous clip as the next input; continuity is not guaranteed and motion may still jump. Older queued snapshots retain their original input behavior. If measured narration exceeds the generated clips, the last frame is held for the remainder. Scenes with visual cuts, effects, or parallax are skipped. Lip sync is not applied to a partially animated scene or a scene with multiple generated clips. Source PNGs must have a short side of at least 300 pixels and meet the provider's aspect-ratio limits. The adapter restricts generated video downloads to HTTPS `video.runpod.ai` without redirects and currently rejects other output hosts. Provider invoices can exceed configured estimates; configure provider-side limits. Known RunPod job IDs are polled on retry, while an unknown submission is never automatically repeated. Provider-reported costs are recorded when representable in the local ledger. The adapter and assembly have synthetic tests only; do not assume a live endpoint or final playback has been verified. See [RunPod's Hailuo model documentation](https://docs.runpod.io/model-apis/models/hailuo-2-3-fast).

To try Ollama, copy `.env.example` to `.env`, set `DIRECTOR_PROVIDER=ollama`, `OLLAMA_MODEL` to a model installed in Ollama, and `OLLAMA_URL` to your local server. Restart Compose. Ollama must be reachable from the API container; slow CPU models can take several minutes. `OLLAMA_TIMEOUT_SECONDS` controls the request timeout (default 600, maximum 3600 seconds). Its output is schema-validated and rejected if it changes or omits source words or punctuation; whitespace is normalized and quote delimiters around dialogue or thoughts may be omitted. Review speaker attribution, visuals, punctuation and fidelity; this check does not guarantee safety or correctness. Set `OLLAMA_ANALYSIS_MODE=indexed` to have the model annotate fixed offline segments: the application retains the source text, validates scene and segment indexes, and applies model-provided descriptions, visuals, speakers, and emotions. It retains explicit nearby speaker tags, keeps narration on the narrator voice, and accepts a proposed dialogue speaker only when the name appears in the chapter or retrieved context. Review the resulting plan: these checks cannot establish that a grounded speaker is correct or prevent invented visual details.

An OpenAI indexed Director is available as an explicitly approved paid analysis. Configure `OPENAI_API_KEY`, `OPENAI_DIRECTOR_MODEL`, `OPENAI_DIRECTOR_MAX_TOKENS`, the input/output token rates, `MONTHLY_BUDGET_USD`, and paid opt-in in the backend environment as shown in `.env.example`; choose **OpenAI Director** in Settings. The chosen model must support Chat Completions JSON mode. Review the estimate and explicitly approve analysis in Episode Studio. The same source-preserving validation, pending continuity suggestions, conservative reservations, and recovery safeguards apply. The integration has synthetic HTTP tests only; live interoperability, model quality, and actual charges remain unverified. See the [OpenAI Chat Completions reference](https://developers.openai.com/api/reference/resources/chat/subresources/completions/methods/create).

An Anthropic indexed Director is also available through the Messages API. Configure `ANTHROPIC_API_KEY`, `ANTHROPIC_DIRECTOR_MODEL`, `ANTHROPIC_DIRECTOR_MAX_TOKENS`, input/output token rates, the monthly budget and paid opt-in in the backend, then select **Anthropic Director** in Settings. Review and approve each analysis estimate. Model output is validated, source-linked suggestions require review, and uncertain requests are not automatically resubmitted. Offline tests use simulated HTTP responses; live compatibility, output quality and charges remain unverified. See the [Anthropic Messages API](https://platform.claude.com/docs/en/api/messages/create).

A RunPod vLLM-compatible Director is also available as an explicitly approved paid analysis. Configure the backend-only key, output token limit, current input/output rates and monthly reservation limit in `.env` as shown in `.env.example`, then restart the API. Choose RunPod in Settings and enter its non-secret Director endpoint ID and model identifier there, or configure `DIRECTOR_PROVIDER`, `RUNPOD_DIRECTOR_ENDPOINT_ID` and `RUNPOD_DIRECTOR_MODEL` in the backend environment. In Episode Studio, select the analysis mode, review the estimate, and approve the request. On completion, reload the saved plan and review all speakers, descriptions and visual details. The estimate uses UTF-8 bytes as an approximate input-token proxy, reserves the configured maximum output tokens, and excludes infrastructure and other provider charges; invoices can exceed it. An interrupted or uncertain analysis retains its reservation and cannot be automatically resubmitted with the same recovery ID. Check request history, the saved plan and provider billing before starting another. The adapter has synthetic HTTP tests only; live compatibility and model quality are unverified. See [RunPod’s vLLM documentation](https://docs.runpod.io/serverless/vllm/overview).

Indexed Ollama, local chat and RunPod analysis sends every scene segment in bounded batches, dividing long segments into excerpts while retaining the complete original text in the plan. Conflicting speaker suggestions and omitted annotations are marked for review. Additional excerpts can increase the number and estimated cost of RunPod requests. Full-plan Ollama mode still sends the entire chapter in one request and is subject to the model's context limit.

To try local ComfyUI, install a compatible standard Stable Diffusion checkpoint in ComfyUI, then set `IMAGE_PROVIDER=comfyui`, `COMFYUI_CHECKPOINT` to the exact checkpoint filename, and `COMFYUI_URL` to the local server in `.env`. The adapter submits a fixed `CheckpointLoaderSimple`/`KSampler` workflow. In the scene timeline, **Apply unambiguous references** fills only empty generated-artwork selections for scenes with one named character and one approved, chapter-valid reference; review and save the plan afterward. When a scene selects an approved, chapter-valid reference, it uses standard ComfyUI `LoadImage`, `ImageScale`, and `VAEEncode` nodes for image-to-image conditioning at denoise 0.55. It does not accept arbitrary workflows or FLUX-specific nodes. This conditioning workflow has simulated-provider tests only; identity consistency and live compatibility have not been verified. For Docker, ComfyUI must be reachable from the container at `host.docker.internal`; configure its network binding carefully and do not expose it to the public internet. API and worker must receive the same image settings. In Settings, use **Check availability** to check local services, installed model or checkpoint lists, speech, FFmpeg, and FFprobe. These read-only checks do not generate content or verify that a model will run successfully. Configure `COMFYUI_WIDTH` and `COMFYUI_HEIGHT` (256–2048, multiples of 64) and `COMFYUI_STEPS` (1–100) to suit the host; smaller settings reduce resource use but may reduce quality. API and worker must share the same values. To test a compatible running server without touching the library, set `COMFYUI_URL`, `COMFYUI_CHECKPOINT`, and these optional settings in the shell, then run `python scripts/comfyui_smoke.py --output /path/to/new-test.mp4`. Add `--sample` to render the bundled original story while reusing a single generated image across scenes. It renders with a temporary database and one local ComfyUI image; its Director and soundtrack are placeholders. The automated script test uses a simulated server and does not prove live generation.

The maximum image count is a per-job **generation-attempt** limit. The worker reserves an attempt before a cache miss is submitted, so a failed or uncertain request still counts. Cached images and uploaded illustrations do not consume attempts; set the limit to zero for an episode that uses only uploaded illustrations. Upload authorized PNG, JPEG, or WebP files in the novel workspace and assign them in the scene editor. Choose scenes for a fresh generated image after finishing edits; a new episode job uses a distinct seed and cache entry for each selection, while other cached assets are reused. A retry reuses any successfully generated replacement. Select individual speech segments for fresh local synthesis after completing plan edits; unchanged speech stays cached, and a retry reuses the fresh segment. Speech and image regeneration selections use stable item and scene IDs and are resolved against the saved job snapshot; older position-based API requests remain supported. Procedural wind, rain-like noise, and magic tones can be created locally and selected for per-cue variation in a new job; retries reuse the same generated variant. These are simple synthesized sounds, not AI recordings. Uploaded sounds cannot be regenerated; configured local-service sounds support per-cue variation. Mock-generated images remain placeholder artwork. Completed episodes also offer previews of individual rendered scene clips; these contain speech and sound effects before the final music mix. New renders include a timing manifest derived from measured speech and scene durations, displayed in the preview; older renders remain playable without it. If the limit is exhausted, explicitly approve a higher limit in the episode studio to retry; a running ComfyUI request may finish on its server after cancellation. Provider settings, the plan, voices, illustration and sound references, regeneration selections, and render options are fixed when the job is queued. Change `COMFYUI_MODEL_REVISION` when replacing a model file under the same name to prevent old cached images from being reused. These limits do not constitute monetary tracking for external services.

Character Studio supports structured editorial profile details and alternative names. Exact normalized names and aliases resolve to the same character within a novel, with collisions rejected. Basic character, profile, alias and story-fact edits in the studio use revisions to detect conflicting saves; a conflicting draft is retained until explicitly discarded. Save voice and description changes before previewing them. API clients that omit `expected_revision` remain compatible but can overwrite concurrent edits. Profile details describe the current character and do not automatically enter Director context; add chapter-ranged facts in the Story timeline for historical continuity.

After migrations 0057, 0058 and 0060, SQLite will not reuse newly deleted
story-fact, fact-link, alias, reference-item, or overlap-decision IDs. The
migrations preserve existing rows; IDs that were deleted before migration
cannot be reconstructed. Revision-aware entity unlinking uses the saved link
ID; older API clients that omit it do not receive stale-link protection.

In the episode editor, an ElevenLabs sound cue can prepare a variation from its saved prompt. Review the estimate and confirm the paid request; after completion or recovery, preview the sound and choose **Use this sound for this cue**, then save the plan. The original cue timing and volume remain in place. If the cue changes during preparation, reopen it before applying a sound. Provider output and billing remain subject to live verification.

In Character Studio, add uploaded illustrations or queue a reference-sheet candidate. Local ComfyUI and configured RunPod image generation request multiple angles and expressions; inspect each result, as candidates are not automatically approved. RunPod requires paid generation to be enabled, a configured request estimate and monthly budget, and explicit approval of the displayed quote. Its estimate is not an invoice guarantee. A known remote job ID is retained for recovery; if submission is uncertain and no ID was received, check RunPod before creating another job. The mock provider produces a labeled placeholder. Approve a candidate and set a starting chapter before selecting it in a scene. Local ComfyUI and compatible RunPod workflows support one selected reference per scene using image-to-image conditioning; other providers reject reference selection. The job snapshots reference bytes and generation settings. This workflow has only simulated-provider tests; character identity and live generation remain unverified.

Reference records carry a revision. The studio sends that revision when saving or removing a reference and rejects stale edits; refresh and review the current record before discarding a conflicting draft. For compatibility, older API clients that omit `expected_revision` can still make unconditional changes, which increment the revision for subsequent studio edits.

Local ComfyUI scene-image and reference-sheet submissions write pending markers
before provider calls. If the outcome is uncertain, retrying the same cache key
will not automatically resubmit it. Check the local service; if needed, select
the scene for regeneration in a new episode job or start a new reference job.
A failure after a marker is written but before submission can also require that
manual decision. A validated cached result clears its marker. Other completed
assets remain reusable. This behavior has simulated coverage only.

Local HTTP voice generation also records pending markers for episode segments
and previews. After an uncertain response, check the local voice service before
selecting that segment for regeneration in a new job or explicitly resetting a
preview. Resetting a preview permits another request even if the service is
still working. System speech and Piper do not use this HTTP submission marker.

For an experimental manual parallax effect, upload an illustration and a matching black-and-white foreground mask as illustrations, assign the opening illustration to a scene, and select its mask in the additional timeline tracks. The mask must have exactly the same pixel dimensions; white marks foreground and black marks background. This two-layer approximation can leave a ghost of the foreground in the background. It requires Economy mode, an uploaded still, no visual cuts, and no regeneration of that still. This is not automatic depth estimation, and its FFmpeg output has not been visually verified.

New jobs record hashes of selected uploaded images, masks, music and sound assets used from storage. At production start the worker makes temporary copies, verifies them against the saved hashes, and uses those copies throughout the attempt. Character reference snapshots receive the same treatment. Each input is limited to 50 MB. If an input has changed or disappeared, restore it or review the plan and queue a new job. A sound cue selected for regeneration does not require its old audio file unless another track also uses it. Copies are removed when an attempt exits normally; after a crash, the next worker startup removes marked abandoned copy directories after acquiring its worker lock. Older jobs without recorded hashes retain path-only behavior for those assets. Generated image and speech caches gain an integrity baseline on first use and reject later changes; select the affected scene or speech segment for regeneration. A damaged generated character-reference cache requires a new reference job. A baseline does not establish that an older cache was originally correct, and generated caches are not locked against changes throughout rendering. Keep storage on a trusted local filesystem.

Episode export and preview routes reject symlinked output files or output
directories. Timing manifests are limited to 10 MB when read. These checks do
not protect against a local process changing files concurrently; keep the output
directory on trusted storage.

Character voice previews are cached for the saved voice settings. If a preview
is missing or changed after its checksum was recorded, use **Reset voice
preview** and press play to generate a new one. First use of an older preview
establishes a baseline but does not verify its earlier integrity.

The worker removes its marked render-attempt directory after an attempt exits.
After an abrupt shutdown, the next supervisor startup removes marked abandoned
attempts only after acquiring its exclusive lock; unmarked directories and
symlinks are left alone. Older unmarked attempts may require manual storage
review.

The offline voice engine assigns from a small set of synthetic system voices; additional characters may share a voice. Character speaking speed can be adjusted and previewed in Character Studio; each queued job freezes the voice and speed settings. The episode studio also has a narrator-volume control. espeak-ng uses local rate, pitch and amplitude controls for supported emotion labels, while macOS `say` adjusts rate only. These controls are approximations, and never insert delivery instructions into spoken text.

Each character can inherit the default voice provider or select system speech, Piper, or the configured local voice service. These choices are independent of the character's voice ID; local services must understand the six application voice IDs. The default provider remains in use for narration and characters without an override. A job freezes each speaking character's provider configuration, and its timeline records the provider and voice ID without exposing local endpoint settings. Older jobs retain their saved default behavior. Configure and license each local voice before use; real provider compatibility and voice quality have not been verified by the offline tests.

Local voice, sound, animation, lip-sync and ComfyUI media endpoints must return
media without HTTP transfer compression. The app requests identity encoding and
rejects compressed media responses before reading them to keep size limits effective.
ComfyUI upload, submission and history responses also require identity encoding
and have a 2 MB control-response limit. Ollama and ComfyUI availability checks
use the same limit and encoding requirement.

The offline Director uses simple paragraph and attribution rules and can misidentify or miss speakers. It recognizes uppercase-initial names, including accented names, in explicit tags and clearly tagged quoted thoughts such as “I should run,” Mira thought; ambiguous or untagged thoughts require review. Review the plan carefully. The Story timeline stores user-authored facts with chapter ranges; analysis receives at most 12 locally ranked facts that are active for the chapter. Complete subject-name matches and reviewed linked-entity names or chapter-valid aliases are ranked first using Unicode normalization and case folding, then remaining slots are filled by recency; review the supplied context because this is not semantic entity resolution. The timeline can create chapter-sourced proposals for manual editing, approval, or rejection. Accepted facts retain their original proposal excerpt as reviewable evidence; editing a fact cannot move it before its source chapter. In the Story timeline, link facts explicitly to novel-scoped character, location, object, creature, event, or ability entities. Links never merge records automatically, and an entity cannot be linked to a fact that starts before it is known. Character entities can point to a Character Studio character. The default mock extractor suggests raw excerpts and does not interpret the story; select Ollama or Local chat service under **Continuity extraction** in Settings, or set `CONTINUITY_PROVIDER=ollama` or `CONTINUITY_PROVIDER=local_chat` with the corresponding backend model settings, to try model extraction. Its live quality is unverified; proposed excerpts and chapter offsets are validated and facts cannot start before the source chapter. To assess a local model on the included two-chapter original fixture, run `python scripts/evaluate_continuity.py --model MODEL --output /path/to/new-report.json` and review the proposals manually; source validation alone does not establish quality. Reviewed proposals remain separate from approved facts, and rerunning identical extraction does not duplicate them. Rejected proposals and proposals whose accepted fact was removed can be reopened for review; proposals with an existing accepted fact cannot be reopened. Studio review actions use proposal revisions so delayed actions cannot alter a later review cycle; legacy API requests without revisions remain compatible but are not protected. The timeline flags up to 100 pairs with matching subjects or a shared reviewed entity, matching category, different text, and overlapping chapter ranges for review; these may both be true and are not automatically resolved. Users can keep both or dismiss a warning; it reappears if either fact or its entity links differ from the reviewed version and can be reopened manually. Studio decisions include the displayed pair signature and review version to reject stale reviews, including changes followed by a reopen; legacy API clients that omit these checks are not protected. Overlap matching normalizes Unicode, whitespace, and case while preserving the original text; it does not infer semantic contradictions. The system does not automatically build a complete knowledge graph, verify that dates are correct, or prevent a model from hallucinating spoilers. The episode studio supports scene ordering and basic track editing for visual prompts, speech, and sound-cue timing, with advanced JSON available for other fields. The track editor includes keyboard controls and within-track dragging on a graphical scene timeline. Plan edits create saved revisions; a stale editor must reload before overwriting a newer revision. Queued jobs retain their original plan snapshot. The API exposes a versioned scene-relative timeline document at `/api/chapters/{chapter_id}/timeline-v2`. It supports scene ordering, one visual per scene, ordered narration/dialogue/thought segments, sound cues, scene music moods, and an episode-wide music choice (novel track, synthesized placeholder, or silence). Saves use revision checks and translate back into the rendering plan; historical revisions and queued-job snapshots are available. Director duration estimates are labeled as estimates; measured timing is available only after rendering in the job timing manifest. Existing form editing remains available. The `/api/chapters/{chapter_id}/timeline-v3` API additionally supports ordered scene-relative cuts to novel-owned image assets and overlapping music clips from the novel sound library. Cuts replace the preceding image until the next cut; music clips have a duration, gain and fades, may span scene boundaries, and must end within the measured episode. Jobs snapshot asset paths and timeline revisions. The episode studio includes keyboard-accessible form controls for these tracks, with asset selection, scene-relative placement, gain and fades, and validation feedback; the v3 API and advanced plan JSON also remain available. Scene and speech reordering, revision-checked save and reload, and completed-job scene previews are available in the studio. The approximate draft scene preview plays unsaved scene text using a local browser voice, switches uploaded illustrations at cut offsets, and plays uploaded sound and music clips at scene-relative offsets without creating a job or generating media. It does not reproduce final character voices, automatic speech timing, overall episode background music, fades, ducking, camera movement or transitions. Browser autoplay may block audio, browser playback has not been verified, and these clips do not establish final render quality. Stop the preview or edit the plan to release browser audio resources. The v3 render path has only simulated coverage so far. Visual cuts do not overlap and speech overlaps are rejected by the worker after measuring generated audio. Optional local animation can be allocated to selected scenes, subject to the constraints described below; the editor is not a full multitrack editor. The renderer offers preview, 720p, 1080p and 4K in landscape or portrait, with fast, balanced and high-quality CPU encoding; an experimental native macOS VideoToolbox selection is also available but unverified and generally unavailable inside Docker; preview, landscape 720p and portrait 720p have been verified in the current environment. Scene duration can be left automatic or set longer than measured speech and pauses; the worker pads with silence and rejects a shorter target. Sound cues starting outside the measured scene are rejected; each cue supports volume and optional fade-in and fade-out. Local camera effects include zoom, pan and shake; scene plans can also request a moving particle overlay and a fade to black at scene boundaries. Optional visual crossfades blend the next scene’s first frame into the end of the current scene while preserving the original audio and subtitle timing. They do not overlap or shorten the audio timeline. Fade-to-black also leaves timing unchanged. Speech is converted to a common audio format, with per-segment volume and configurable pauses between segments and optional scene-relative segment start times. The worker rejects a start time that overlaps measured earlier speech or its pause; subtitle offsets follow measured rendered-scene durations. SRT cue text is flattened and escaped to preserve cue structure, and an optional selectable subtitle track can be embedded in MP4; player support varies. Uploaded MP3, WAV, or M4A music is ducked under foreground speech and effects with an adjustable compression ratio (1 disables ducking); without a track, the soundtrack is a quiet synthesized placeholder. The optional single-pass loudness setting targets -16 LUFS with a final peak limiter; results depend on source material and lossy encoding, so verify levels for publication. Other requested mixing and transition controls remain unimplemented. It is not intended for production publication.

Full-plan Ollama analysis checks source text after normalizing whitespace; it preserves word boundaries and quoted narration while allowing omitted dialogue and thought delimiters. Its conservative comparison can reject a model's otherwise acceptable segmentation when punctuation is separated by inserted spaces. Indexed analysis retains the deterministic source segments and is an alternative when full-plan output fails this check; attribution still needs review.

The app is designed for a trusted local machine. Do not expose its unauthenticated API to the internet. HTTP and WebSocket requests require a localhost, 127.0.0.1 or ::1 Host header; browser requests with non-local Origin headers are also rejected. These checks are not authentication and do not protect against untrusted local software. Keep the API bound to loopback. EPUB and PDF import support unencrypted files only; access restrictions and DRM are not bypassed. Their parsers run in disposable child processes with a 30-second timeout and at most two concurrent imports per API process. CPU limits apply where supported, and Linux also has an address-space limit; Windows and macOS do not have an equivalent memory limit here. This is resource containment, not a security sandbox. Uploaded fiction is treated as data. Use only text and assets you have the rights to process. Recurring schedules require a complete saved production snapshot with asset hashes; an older scheduled job without these fields must be replaced with a newly scheduled template before it can recur.

### Optional local sound service

Sound-library entries can store user-supplied creator, source, permission and
attribution notes. These notes are not license verification; the user remains
responsible for obtaining permission. When a queued episode references a
sound or music clip from the library, its notes are snapshotted and included in
the episode timeline manifest. Editing the library later does not rewrite old
jobs. Novel-level background music also supports these notes. Replacing or detaching
a track clears its notes; jobs retain their original snapshots.

NovelStudio can use an independently installed local sound generator through a small HTTP contract. No model or server is included, and no named third-party service is implied. Set `SOUND_LOCAL_URL` to an HTTP origin on `localhost`, `127.0.0.1`, or `host.docker.internal`, and set `SOUND_LOCAL_MODEL_REVISION` to a stable identifier for its model and settings. Docker deployments need the host address; `localhost` inside the container refers to that container. The service must accept `POST /generate` with JSON `{ "prompt": "...", "duration": 3.0, "seed": 0 }` and return uncompressed mono or stereo PCM WAV bytes over an uncompressed HTTP response within 180 seconds, no larger than 25 MB, and within 0.5 seconds of the requested duration. The service must be independently installed and configured. Changing the model or generation settings requires changing the revision. The application does not test connectivity when reporting configuration status.

The sound library can request a sample and save its provenance. A selected cue can then request a new seed variation: the job snapshots its provider settings, prompt, duration, and seed, stores completed audio locally, and reuses it on retry. The episode timing manifest records generation provenance without the service URL. Imported sounds cannot be regenerated. A cross-process lock prevents duplicate submissions for the same cache key. If a submission's outcome is unknown, its marker prevents resubmission even on job retry; review the service and select a different seed or create a new job. Cached local sounds receive a checksum on first use; if a recorded sound later changes or disappears, review the cache and choose a different seed. The first checksum cannot establish the original integrity of a legacy entry. A configured local service must not forward requests to a paid provider: NovelStudio cannot enforce the service's downstream billing, and downstream billing is outside the application’s control. The adapter has simulated tests only; its compatibility and output quality with a real local service have not been verified.

### Scene overlaps

The scene editor offers an experimental animated-lighting option: a gentle,
time-varying brightness adjustment on still illustrations. It can be combined
with the local particle overlay and visual cuts. Scenes with local visual
effects use the economy still-image path even if animation was allocated. The
filter and its interactions have simulated tests only; actual appearance and
FFmpeg compatibility require deferred live verification.

Episode plans can set an audio-and-visual crossfade of 0.1–2 seconds to the next scene. It shortens the master timeline and moves subsequent subtitle, cue and music-clip timestamps with the scene. Add enough trailing silence to the outgoing scene and leading silence to the incoming scene: the worker rejects speech in either side of the overlap after measuring audio, and rejects transitions that exceed scene lengths or overlap each other. Effects may fade during the overlap. True overlaps cannot be combined with the older visual-only crossfade in the same episode; existing plans default to no true overlap. The scene sound-effects track has a gain control in addition to cue gain. Existing speech, music and normalization controls remain available. The new transition path and placeholder-music ducking have only simulated tests so far: actual FFmpeg output, loudness, codec padding, subtitle synchronization and player behavior must be verified before publication.

### Chapter-scoped aliases and entity review

Character aliases can have a known-from chapter. Existing aliases migrate with an unknown chapter to avoid assuming historical knowledge; set the chapter in Character Studio before using an alias in an episode plan. Alias matching and proposal entity suggestions respect this boundary. Proposal reviewers can inspect chapter-valid ranked candidates and explicitly select an entity when accepting a fact. Suggestions are deterministic name matches, not semantic proof; different entities are never automatically merged.

### Provider attempts and usage accounting

Settings can store optional user-entered planning rates for language tokens,
voice characters, images, video seconds and sound seconds. The episode studio
uses the saved plan's speech characters and estimated image count; language,
video and sound quantities must be entered as assumptions. Missing rates or
quantities remain unknown. The displayed subtotal excludes infrastructure and
is neither a provider invoice nor a spending cap. These planning rates do not
alter provider reservations or authorize paid generation.

The backend has a durable multi-category attempt ledger for language, voice, image, video and sound integrations. Episode intents are tied to a job, stable item key, input hash, approved estimate identity, estimated amount and reserved amount. Standalone paid Director and voice-preview requests have separate durable records and contribute to monthly exposure. A new billable intent must fit both the job's saved cap and the current monthly cap. Once an intent exists, it does not authorize a repeated submission: a known remote ID can be polled; an unknown outcome requires reconciliation. Existing Runpod image intents are represented without counting their legacy reservations twice. The non-resumable OpenAI image adapter also blocks automatic resubmission after an uncertain attempt. These adapters require explicit opt-in and per-job confirmation for paid generation.

Settings shows estimates, conservative reserved exposure, known confirmed charges, and the count of charges whose amount is unknown. The known amount is a subtotal, not a complete invoice; monthly reporting uses UTC and retains unresolved exposure from earlier months. Reservations are retained even when a provider confirms a smaller amount, and a confirmed charge above its reservation is recorded rather than hidden and increases exposure. Only trusted internal provider adapters may record a charge with provider-receipt or invoice evidence; no public API can mark an amount confirmed. Provider remote IDs, receipt identifiers and approval tokens are not exposed by the usage endpoint. Invoice reconciliation is not implemented. RunPod Hailuo may return an exact charge in its response; other charges remain unknown without trusted receipts. The generalized ledger is a foundation for future provider adapters and does not itself send requests or verify that provider pricing and approved inputs match an external invoice.

Unresolved reservations carry into subsequent months rather than disappearing at a calendar boundary. In Settings, after checking the provider and its billing, you can mark an inactive request as reviewed. A reviewed prior-month estimate stops counting against the current monthly reservation; a reviewed current-month estimate remains reserved through that month. Review is a user acknowledgement, not a confirmed charge or invoice reconciliation. New provider activity clears that acknowledgement. This internal accounting does not establish a provider-enforced invoice cap; actual provider charges may exceed the reservation.

Paid generation is disabled by default. OpenAI states that hard-limit enforcement is not instantaneous ([spend-limit documentation](https://developers.openai.com/api/docs/guides/spend-limits)); Runpod documents account-wide hourly limits and billing for worker startup, idle time and storage ([Serverless pricing](https://docs.runpod.io/serverless/pricing)). These published controls do not establish a strict per-episode or monthly invoice ceiling. An account's credentials or prepaid balance alone are not proof of an enforceable cap.

### Optional local Director and voice services

Settings can persist non-secret Director, voice, image, local animation and
lip-sync provider choices, plus local sound and other local URLs/model names,
or defer each value to its backend environment default. Piper model files and
all credentials remain backend-configured. Saving validates configuration without making a
provider request. The choice is not a successful generation or connectivity
check; existing jobs keep their saved provider snapshots. Paid providers can be selected here, but requests remain disabled until backend opt-in and require separate cost approval.
Ollama URL/model values also apply to the optional Ollama continuity extractor.
Provider choices and planning rates detect conflicting edits made in another
studio session. A conflict keeps the current draft visible until the user
chooses to discard and reload it. API clients should send the returned revision
as `expected_revision`; older clients that omit it can still overwrite edits.

`DIRECTOR_PROVIDER=local_chat` uses a separately installed local OpenAI-compatible
chat server at `LOCAL_CHAT_URL`, with `LOCAL_CHAT_MODEL` and
`LOCAL_CHAT_TIMEOUT_SECONDS`. The server must support JSON-object responses at
`/v1/chat/completions`. NovelStudio retains its own source segments and asks the
model only for indexed annotations; review all attribution and descriptions. If the model omits a segment or excerpt, the retained source is marked for review in the episode editor; confirming the review and saving clears the marker.
Only one paid RunPod analysis per chapter can be in progress at a time. After an interrupted analysis, check its request and provider billing before approving a new attempt. If it remains in progress, review its exposure in Settings after 24 hours to permit another attempt. Validated completed batches from the same chapter revision and endpoint are reused, while the uncertain batch may be billed again; the estimate reserves the full analysis cost. Later intentional analyses use a new revision and do not reuse the previous completed plan.

Indexed local, OpenAI, Anthropic and RunPod Directors may also propose up to 25 continuity facts during analysis, without a separate generation request. Suggestions must include a unique exact excerpt from the supplied scene and a grounded subject. Open **Story timeline**, select the chapter, and review or reject them; they enter chapter-indexed memory only after approval. Model suggestions can still be wrong.

Abridged mode is a deterministic excerpt, not an AI summary.

`VOICE_PROVIDER=local_http` uses a separately installed local service at
`VOICE_LOCAL_URL`. It must accept `POST /synthesize` with JSON `text`,
`voice_id`, and `speed`, and return uncompressed PCM WAV. It must support the
voice IDs listed in the application. Set `VOICE_LOCAL_MODEL_REVISION` whenever
the model changes to invalidate cached speech. Optionally list only supported
controls in `VOICE_LOCAL_EMOTIONS` (comma-separated); unsupported emotions are
not inserted into spoken text. Voice provider settings are snapshotted per job.
Both endpoints accept only local HTTP origins. They are integration contracts,
not bundled models, and availability or output quality has not been verified
against any real service. Configure only services you trust not to forward
requests to billable providers. Licensed music catalogs are not included. Authorized music uploads remain available.

`VOICE_PROVIDER=elevenlabs` selects paid episode speech (or choose ElevenLabs per character in Character Studio). Configure a licensed voice ID for each of the six shared application voice slots, the model, a conservative per-1,000-character rate, a monthly reservation limit and the backend-only API key as shown in `.env.example`. For more distinct characters, enter an existing licensed or original synthetic ElevenLabs voice ID directly in each character’s settings; it persists across episodes. Restart the API and worker after editing `.env`. In Episode Studio, review the combined image and voice estimate, set an episode limit and confirm before queueing. Paid generation also requires `NOVELSTUDIO_ENABLE_PAID_GENERATION=true`. Estimates are not invoices; use provider-side spending controls. A lost response is never automatically resubmitted by the same job. In Character Studio, review the separate preview estimate and confirm before generating a paid preview. The browser keeps a recovery ID; if the result is uncertain, check request status and provider billing before dismissing it or starting another. Character Studio can also locate a matching voice in a previously completed episode without a new request; that clip may include effects and may use different model or speed settings. The adapter has simulated tests only: live compatibility, quality and supported model behavior are unverified. Emotional labels are not inserted into the spoken text, and per-emotion control is not claimed.

`VOICE_PROVIDER=openai_realtime` selects OpenAI Realtime speech for episode segments and separately approved character previews. Set `OPENAI_API_KEY`, `OPENAI_REALTIME_MAX_COST_USD` (a conservative estimated cost per segment), `MONTHLY_BUDGET_USD`, and `NOVELSTUDIO_ENABLE_PAID_GENERATION=true` in the backend `.env`; restart both the API and worker. Select OpenAI Realtime in Settings or for an individual character. The six shared voice slots map to distinct built-in voices by default; use `OPENAI_REALTIME_VOICE_MAP` to change the mapping, or select a built-in voice directly for each character in Character Studio. With OpenAI selected as the default and configured, newly discovered characters receive unused built-in voices where possible (up to nine distinct characters in addition to the narrator); existing assignments are never changed automatically. After changing providers, review any characters assigned direct OpenAI voices and choose compatible voice slots if necessary. Review the combined episode estimate and explicitly approve it. Actual provider billing can exceed estimates. OpenAI generates speech rather than guaranteeing verbatim TTS: the adapter rejects a returned transcript that differs from the supplied text, but the transcript is not independent verification of the audible output. Listen and review before publishing, and disclose to listeners that the voice is AI-generated. An interrupted request may have been billed and is never automatically resubmitted; check provider billing before retrying. This integration uses simulated responses only; live interoperability, delivery quality, and playback remain unverified. See [OpenAI Realtime conversations](https://developers.openai.com/api/docs/guides/realtime-conversations).

`VOICE_PROVIDER=runpod_voice` selects RunPod MiniMax Speech 02 HD for paid episode narration and dialogue. Configure `RUNPOD_VOICE_MAP`, a conservative per-1,000-character rate, `RUNPOD_API_KEY`, and the monthly budget as shown in `.env.example`, enable paid generation, and restart the API and worker. Each character can use a shared slot or an existing licensed or original synthetic MiniMax voice ID; no voice cloning is performed. The adapter maps anger, fear, sadness, excitement and surprise to provider-supported emotions; other labels use neutral delivery. Approve the combined episode estimate before generation. Known remote IDs are polled on retry; an unknown submission is not automatically repeated. Character Studio can request a separately approved paid preview with a supported delivery choice or find a matching clip from an existing completed episode. If a preview fails after submission and has a saved RunPod job ID and request snapshot, choose **Check request status** and then **Retrieve existing preview** to poll the same job without a new generation submission. After a process interruption, a still-in-progress request becomes eligible for retrieval after 30 minutes. Older requests without snapshots and requests with unknown job IDs cannot be retrieved this way; check the provider and billing before deciding on a new request. Retrieval can still incur infrastructure charges. If RunPod returns a valid cost for the preview, the spending view records it separately from the estimate; other charges may still be absent. This integration and local MP3-to-WAV conversion have synthetic tests only; live provider compatibility, supported voices, actual rates and playback have not been verified. Provider charges may exceed configured estimates. See [RunPod’s MiniMax speech documentation](https://docs.runpod.io/model-apis/models/minimax-speech).

`VOICE_PROVIDER=piper` optionally runs a separately installed [Piper CLI](https://github.com/OHF-Voice/piper1-gpl/blob/main/docs/CLI.md) locally. Install a compatible Piper executable in **both** the API and worker environments; the default Docker image does not include it. For Compose, place licensed `.onnx` voice models and their matching `.onnx.json` files in `./models/piper` (or set `PIPER_HOST_MODEL_DIR`). Map all six application voice IDs to model filenames in Settings, or set `PIPER_VOICE_MAP` in `.env` as shown in `.env.example`. Distinct characters require distinct suitable models; using the same model for multiple IDs produces the same voice. The adapter passes speech as stdin and uses Piper's speed control, but does not claim emotional delivery. Executable and model hashes are saved with each job; changing a file invalidates the queued snapshot, so requeue the job after changing models. Executables and models, including their licenses, are separately obtained and are not bundled. This integration has offline contract tests only; synthesis with a real Piper installation has not been verified.

To opt into the provided Compose build recipe, set `NOVELSTUDIO_INSTALL_PIPER=true`, `VOICE_PROVIDER=piper`, and `PIPER_EXECUTABLE=novelstudio-piper` in your local `.env`, configure the model directory and mapping, and rebuild both backend images with `docker compose build api worker` before starting them. The build installs the GPL-licensed `piper-tts==1.9.2` package into a separate virtual environment; its transitive dependencies are resolved during the build, so this is not a fully locked supply chain. Review Piper's license and the license of each voice before use or distribution. Voice models are not downloaded by the build. Some Piper voices may require additional models and may attempt a download at synthesis time; review their requirements before choosing them. The supplied launcher hashes as an executable snapshot, but a change to the Python environment behind that launcher is not detected by that hash. Set the Piper engine revision in Settings or `PIPER_ENGINE_REVISION` to the same descriptive value in the API and worker, change it when the Piper installation or dependencies change, and requeue affected jobs. The Settings value takes precedence over the backend environment value; the worker and preview compare the saved job revision with the current effective setting. This revision is user-managed, not an automated integrity check. Provider status only checks files and configuration, not successful synthesis. The optional image build and real audio synthesis have not been verified by this project's offline tests.

### Animation planning and unavailable providers

The Episode Studio can estimate a priority-ordered animation allocation against a
saved plan. Local-service planning uses a user-entered duration limit, budget, and
hypothetical price per second; zero is only a planning assumption. RunPod uses
backend-configured fixed clip prices and requires paid approval. Scene durations are
estimates until speech is generated and measured; the preview does not approve
or initiate generation and does not report confirmed costs. Animation priority
and prompts can be edited per scene.

Economy rendering uses still-image camera effects. Optionally configure a trusted,
non-billable local service using `VIDEO_PROVIDER=local_http`, `VIDEO_LOCAL_URL`
and `VIDEO_LOCAL_MODEL_REVISION`. It must implement `POST /animate` as multipart
form data (`image`, `prompt`, `duration`, `request_id`) returning an MP4 of the
requested duration. This is a service contract and it has not been validated against a real server. Do not configure a service
that forwards requests to a paid provider: the application cannot control its bill.

Save the plan, estimate a zero-price local allocation, explicitly approve it,
and then generate. Only scenes that fit their allocation after audio is measured
and do not use visual cuts or particles are sent; others use still images. A
failed or uncertain animation submission falls back to the still and is not
resubmitted automatically, including after a later render retry. The timeline
manifest identifies the fallback; inspect it before approving the result.
Generated animation and lip-sync cache entries receive a checksum on first
use. If a recorded entry changes or disappears, the scene falls back to the
still image or original animation without resubmitting the affected request.
Create a new episode job to request new animation. A first checksum cannot
verify a legacy entry's earlier integrity, and the cache requires trusted local
storage.

Optional `LIP_SYNC_PROVIDER=local_http` uses `LIP_SYNC_LOCAL_URL` and
`LIP_SYNC_MODEL_REVISION`; `POST /synchronize` accepts multipart `video`,
`speech`, `duration`, and `request_id` and returns a duration-matched MP4. This
service is not bundled or live verified. The user must explicitly attest to
authorization for the voices and visuals. It is applied only to eligible
single-speaker dialogue scenes without sound or music cues; otherwise the
original animation is retained. Configure only trusted non-billable services.

To use the built-in ComfyUI Stable Video Diffusion workflow instead, set
`VIDEO_PROVIDER=comfyui_svd`, `VIDEO_LOCAL_URL` to the local ComfyUI server,
`VIDEO_COMFY_CHECKPOINT` to an installed SVD checkpoint filename, and
`VIDEO_LOCAL_MODEL_REVISION` to a stable revision label. This fixed workflow
uses standard ComfyUI nodes and is image-conditioned: it does **not** use the
scene animation text prompt. It generates at most 25 source frames and loops
them for longer scenes. It has only been tested using simulated responses,
not against a real ComfyUI instance; GPU requirements and output quality are
unverified. The ComfyUI server must be trusted and non-billable.

### Creation recovery for API clients

Project creation, pasted chapter creation, single- or multi-file chapter
imports, reference-sheet job creation, reference-job retry, episode-job retry, and
recurring-series creation accept an
optional `Idempotency-Key` UUID header. Reusing the same key with the same validated content returns the existing records with the same IDs
(their current data may have changed); using it with different content or a
different operation returns a conflict. Query
`GET /api/creation-receipts/{uuid}` to check a committed operation. A 404 does
not establish that an operation failed: it may still be processing. Receipt
records and created data commit together. Migrations 0064–0069 bind newly
keyed records, reference jobs, their latest retry, recurring series, and episode retries to their operation; a removed record or reused numeric ID fails closed.
Receipts created before 0064 cannot be verified automatically. The studio
refreshes the relevant list and offers an explicit release after manual review;
releasing can permit a duplicate if the original record already exists.
Downgrading 0069, 0067, 0066, 0065 or 0064 removes the corresponding bindings, and downgrading
0063 deletes the receipts; neither downgrade preserves the recovery guarantee.
Legacy clients without a key retain their earlier behavior. Keep receipt and
tombstone history in database backups; removing it weakens duplicate prevention.
The studio saves operation IDs and scopes in browser local storage before
dispatch; it does not store project titles or chapter text there. On a lost response or reload, use
the refresh control to check the receipt and updated library, chapter list or
reference job, episode retry or recurring series. A retry receipt describes the latest keyed retry; a later retry
can make an older retry receipt unverifiable and require manual review.
Character Studio can load older reference jobs for review; older history
entries are view-only in the studio.
If no receipt exists, the request might still be processing. The cancel-pending
control reserves the operation key atomically on the backend so a delayed
request using that key cannot create records; if it already committed,
cancellation is rejected and the records must be refreshed. This requires the
local proxy to preserve the `Idempotency-Key` header. Creation requires working
browser local storage and `crypto.randomUUID`; a storage failure before
dispatch prevents the request. Clearing browser storage or using multiple tabs
can lose or race the recovery state; concurrent tabs are not supported for
creation recovery. The workflow has only simulated coverage, not browser
acceptance.

### Worker recovery and scheduling

Recurring production can be created in Settings from a future scheduled job.
It repeats the immutable approved snapshot at fixed UTC-hour intervals, with a
maximum occurrence count and an approval expiration after the last occurrence.
Missed intervals are skipped, local zero-budget image providers are required,
and paid providers are not supported for recurring series. Studio pause, resume, and cancel requests
include a series revision so delayed requests cannot override a newer state.
API clients should supply `expected_revision`; legacy requests without it do
not receive this stale-request protection. Pause or cancel a series to prevent its
future scheduled occurrences; a job already queued or running is managed
separately. A recurring occurrence can be retried only with its unchanged
approved snapshot and image-attempt limit while its series is active or naturally
exhausted; paused series must be resumed first, and cancelled, failed or expired
series require a new approved job. Create a new approved job to change the limit. A cancelled future-scheduled job cannot be retried before its
scheduled time; create a new job to start immediately. Browser and long-running
restart behavior remain unverified.

Run only one worker against a local storage volume. The worker holds an operating
system file lock on `storage/.worker.lock` (or `.worker.lock` in the configured
`NOVELSTUDIO_STORAGE` directory) before it recovers interrupted jobs. A second
worker exits without resetting active jobs. The lock is released on process exit;
do not remove the lock file while a worker is running. Multi-host or network-file-
system operation and multiple worker supervisor processes are not supported.
Within one supervisor, `NOVELSTUDIO_WORKER_CONCURRENCY` allows 1–4 jobs; start
with 1 and increase only if local CPU, GPU, memory, and storage capacity permit.
Each attempt has a persisted owner and heartbeat. Expired heartbeats are not
automatically stolen from a live supervisor; restart recovery begins only after
the OS lock is obtained. Configurable provider-category slots and minimum start
intervals coordinate API and worker operation starts on the same local volume.
Internal status polling may issue additional read requests, so these settings are
not a strict per-HTTP-request quota. Set identical limits for all processes. The default is one concurrent call per
category and no minimum interval. ComfyUI image and SVD video share a category.
Only idempotent status reads use automatic exponential backoff; generation
submissions with uncertain outcomes are not blindly retried.

An episode can be scheduled from Episode Studio, and multiple chapters can be scheduled from the Novel workspace. The application saves the plan,
provider settings, asset references, and approved limits at scheduling time. The
browser displays the local time and resulting UTC instant; review the UTC instant
around daylight-saving transitions. Scheduled jobs can be paused, resumed, or
cancelled. Optionally set an approval expiration; the job is blocked if it has
not started by then and must be recreated with a new approval. When the worker is running, due jobs are queued once their chapter has
no active job; past-due work resumes on the next worker poll after restart. Paid
providers remain disabled. Local generation services must be trusted and
non-billable; the application cannot control their billing.

The offline CI workflow runs simulated tests and a frontend build. It does not
verify Docker startup, real FFmpeg output, browser interaction, third-party model
compatibility, or audiovisual quality. See the development roadmap for remaining
release acceptance work. Back up the database and the entire storage directory
together while the application is stopped, and restore both together before
starting a new worker. SQLite data in a Docker named volume requires a volume
backup; the project source directory alone does not contain that data.

In Settings, **Check referenced files** checks up to 5,000 database references to
image assets, sound assets, novel music, and completed jobs’ primary output files.
It reports up to 100 missing or unsafe paths without opening media. This is a
presence check, not an integrity, completeness, or playback test; other job
artifacts and references beyond the limit are not checked.

For a native installation using `storage/novelstudio.db`, an offline archive tool
can snapshot the database and storage files into an unencrypted ZIP. Stop the API,
worker, and any other process writing the storage directory first. The tool takes
the worker lock, but it cannot detect an active API or external writers. From the
project root, using the Python environment with the application dependencies:

```sh
python -m scripts.storage_archive backup storage "$HOME/novelstudio.novelstudio-backup.zip"
python -m scripts.storage_archive restore "$HOME/novelstudio.novelstudio-backup.zip" "$HOME/novelstudio-restored-storage"
```

The backup must be outside the storage directory and must not already exist. Its
destination filesystem must support hard links for no-overwrite publication. The
restore destination must be a new directory; existing files are never replaced.
The tool rejects symlinks, Windows junctions, nonportable or conflicting names,
and invalid archive paths. Each archive is limited to 20,000 files, 4 GB per file
and 20 GB total. It checks file hashes and core NovelStudio tables and runs SQLite's
quick check. It does not verify the full database schema or that every database
reference has a matching asset. File permissions, timestamps and empty directories
are not preserved.

An interrupted backup can leave a private temporary file named
`.novelstudio-backup-*` in the destination directory and a
`novelstudio-backup-*` temporary directory containing a database snapshot in the
system temporary folder. An interrupted or invalid restore may leave a partial
new destination directory. An incomplete restore is marked so the application
refuses to use it. After confirming the tool is no longer running, inspect and
remove those incomplete files before retrying. Review the restored data before
configuring the application to use it. The archive is unencrypted and
unauthenticated: file hashes detect corruption, not malicious changes to the
archive and manifest. Store it privately and restore only
trusted archives. It uses the version 1 uncompressed ZIP format; do not recompress
it before using this restore tool. It does not include external databases,
environment variables, model files outside storage, or other Docker volumes. A Docker named volume must
first be made accessible as a stopped, local directory; this workflow has offline
synthetic-data tests only and is not yet a verified Docker volume restore.


Storage usage can be measured in Settings. Finished job outputs can be removed
from Episode Studio after confirmation; this removes the episode directory while
retaining job and usage history. Download any files you need first. Failed or
interrupted removal can be retried from the archived job.

### Authorized voice cloning

Character Studio can send one to three authorized MP3/WAV speech samples to ElevenLabs Instant Voice Cloning. Only clone a voice with the voice owner's authorization for cloning and the intended use. Use isolated speech without background music. Set `ELEVENLABS_API_KEY`, a positive `ELEVENLABS_CLONE_ESTIMATE_USD`, `MONTHLY_BUDGET_USD`, and `NOVELSTUDIO_ENABLE_PAID_GENERATION=true` in the backend environment. To synthesize speech afterward, configure the ElevenLabs model, voice map and speech rate as described above. Restart the API and worker. For the native LAN services started in this session, those services read the project `.env`; after editing it, run `launchctl kickstart -k gui/$(id -u)/ai.novelstudio.lan.api` and `launchctl kickstart -k gui/$(id -u)/ai.novelstudio.lan.worker`. Select **Clone an authorized voice**, upload samples, confirm authorization, review the estimated reservation and explicitly confirm the provider request. ElevenLabs account eligibility, provider verification and actual charges may differ from the estimate. Samples are sent to ElevenLabs and are not retained by NovelStudio after the request; uploads may be temporarily spooled to disk during processing. A successful clone is assigned to the character if its settings have not changed and its speech speed is compatible; otherwise assign the returned ID manually after review. If ElevenLabs requires verification, complete it with ElevenLabs first. An uncertain request is never automatically repeated; inspect the clone history, ElevenLabs account and billing before marking it reviewed. Reviewing any clone cost does not confirm the charge; the current month remains reserved, while reviewed prior-month estimates no longer count toward the current reservation. The implementation has offline simulated tests only and has not been tested against a live provider. See [ElevenLabs Instant Voice Cloning API](https://elevenlabs.io/docs/api-reference/voices/ivc/create).

### Paid ElevenLabs sound effects

Configure `ELEVENLABS_API_KEY`, a positive `ELEVENLABS_SOUND_ESTIMATE_PER_REQUEST_USD`, `MONTHLY_BUDGET_USD`, and `NOVELSTUDIO_ENABLE_PAID_GENERATION=true` in the backend environment and restart the application. In the novel workspace, open **Create sound effects**, enter a name, effect description and duration under ElevenLabs, review the estimate, then explicitly confirm. A completed effect is saved to the novel sound library and can be assigned to a scene. Prepare a variation from an existing effect or directly from a scene cue, then explicitly apply it to the cue after generation. Only one paid sound request per novel can be in progress at a time; after checking an abandoned request and its billing, review its exposure in Settings after 24 hours to permit another. The configured amount is an estimate, not an invoice ceiling. Requests with uncertain outcomes are not automatically resubmitted; check the request history and provider billing before dismissing them. The v3 adapter has synthetic tests only; live interoperability, provider terms, actual charges and playback remain unverified. See [ElevenLabs sound effects API](https://elevenlabs.io/docs/api-reference/text-to-sound-effects/convert).

### Production Studio (in progress)

Open a novel and chapter, or choose **Open in Production Studio** from an Autopilot run. Select a scene in the browser or timeline to inspect and edit its plan; save before using the existing episode-generation and export controls below the workspace. A rendered preview can represent an older plan revision, which is labeled. Planned timing is approximate until a matching render exists.

In Character Studio, upload an illustration, add it to the character's reference library, approve its chapter range, then select **Set as primary appearance**. **Find affected scenes** lists potential changes without changing previous productions. Compatible providers can use one reference image per scene; identity consistency is not guaranteed. You can instead upload a completed scene illustration directly in Production Studio. To regenerate a scene’s animation, select it in the inspector, save changes, then obtain an animation allocation that includes that scene and approve the episode estimate. The estimate reserves for all allocated clips; compatible unchanged clips can be reused, but cache misses may require generation. Character references can prepare selected affected scenes across chapters in one operation. Then start Autopilot for the existing project and review its estimates and authorization. The scene inspector can request a review-only creative proposal from a configured Ollama or local-chat Director; paid Directors are not used for that action. Uploaded replacement scene images can be previewed before applying them; completed rendered-scene clips can be reviewed from the selected job; see [Production Studio status](PRODUCTION_STUDIO_STATUS.md).

To reassemble a completed Autopilot production, open its run, expand **Reassemble selected chapter revisions**, explicitly choose one completed episode per chapter, and queue assembly. Episodes must use the same resolution, aspect ratio and video encoder. The original production remains available; packaging does not call AI providers. Actual assembly and playback require live verification.

For a standalone scene illustration, select a scene in Production Studio, save the plan, and choose **Generate local candidate** with local ComfyUI configured. Preview the result and select **Apply replacement illustration**, then save the plan. The mock provider produces a labeled placeholder. For OpenAI or RunPod, first request the candidate estimate and explicitly authorize it. A paid intent is reserved before dispatch; uncertain requests are never automatically repeated. Provider invoices may exceed estimates. If a request is interrupted, check its saved recovery record and image library before clearing it.

The standalone paid illustration candidate feature requires database migrations through `0088`; apply the normal migrations before restarting the upgraded app. The active production database was not migrated during development.

If an approved RunPod illustration candidate times out after receiving a remote job ID, use **Check candidate status**, then **Retrieve existing RunPod result**. Retrieval polls the recorded job; it does not submit a new generation request. OpenAI requests without a recoverable job ID remain uncertain and require provider review.

To review a standalone RunPod animation, assign and save a scene illustration and animation direction, select the animation track, choose six or ten seconds, and request its estimate. After explicit approval, preview the candidate and apply it to the plan. Save the plan and approve an episode allocation that includes the candidate clip. The selected clip is reused without a new generation submission; other clips may still require authorized generation. If a recorded RunPod job times out, check its status and use the retrieval action; that action polls the existing job rather than resubmitting it. This workflow requires migration `0088` and remains unverified with live providers or real playback.

### Production Studio creative suggestions

Save a scene plan, open Creative direction in the scene inspector, and enter the desired change. Ollama and local-chat Directors propose changes locally. With OpenAI, Anthropic or RunPod selected, estimate the request, review the reservation and explicitly authorize it; then review and apply the suggestion. The request status can be recovered after a browser interruption. An uncertain request is not automatically repeated. The scope panel displays selected image, speech and allocated-animation subtotals as well as the conservative episode estimate used for authorization. Local-service sound costs and some cache reuse are not included in those subtotals. An advisory cache projection accounts for verified matching speech and artwork, including eligible reference-conditioned images; the authorization estimate stays conservative, and provider invoices may differ. Migration `0089` is required; back up the database before upgrading.

### Cinematic live-action animation

Choose **Live-action fantasy** for a new project or Autopilot run, select Full Animation, and review the animation allocation and paid estimate before authorizing generation. The Director supplies editable, source-anchored motion takes when supported; timing within a speech segment is approximate. Existing chapters can use **Production Studio → animation track → Suggest cinematic direction** or **Suggest for chapter**, then save the draft and use the existing regeneration and approval controls. The same inspector can add the live-action treatment to unassigned scene or chapter artwork prompts; original prompt text and pinned illustrations are retained. Existing artwork and saved outputs are retained.

In **Settings → Provider choices → RunPod endpoints and models**, choose Hailuo **Quality (fast mode off)** for future estimates and jobs, or retain Fast/backend default. Configure conservative backend clip prices and budgets for the chosen mode; estimates are not provider invoice guarantees. The backend default can also be set with `RUNPOD_VIDEO_GO_FAST=false`. Existing job snapshots do not change.

A scene may have partial coverage when its authorized animation is shorter than its narration or a later clip fails; review the coverage and warnings. ComfyUI SVD is image-conditioned and loops a short animation for longer scenes; it does not follow text motion directions. The local timing, source matching and frame checks are approximations, not guarantees of character consistency, physical choreography, exact synchronization or artistic quality. Live provider compatibility and rendered playback must be verified separately.
