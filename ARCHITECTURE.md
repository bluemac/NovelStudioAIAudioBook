# NovelStudio AI architecture

NovelStudio is a local, single-user application. FastAPI exposes the API, and a
React/TypeScript client connects through Vite's local proxy. SQLite stores
novels, chapters, characters, plans, assets, approvals and jobs; Alembic owns
schema changes. FFmpeg and FFprobe assemble and measure media. The API binds to
localhost in the provided Compose configuration; it has no multi-user access
control and must not be exposed to an untrusted network. HTTP and job WebSocket
requests require a loopback Host header, and requests with a browser Origin
must also have a loopback origin. These checks do not authenticate local users.
PDF and EPUB parsing uses time-limited disposable subprocesses with a bounded
concurrency; Unix CPU and Linux address-space limits are best-effort resource
controls, not a parser sandbox.

Project and chapter creation, reference-sheet job creation and reference-job
retry can carry a UUID operation key. SQLite commits
an operation receipt, a fingerprint of validated input, and created record
IDs in the same transaction; an identical keyed request reuses those IDs and
a mismatched request is rejected. Keyed records carry an internal operation
marker, so a deleted record or reused numeric ID is not accepted as the
original. Pre-marker receipts cannot be verified and fail closed. Pending operations can be cancelled by
atomically reserving a tombstone under the same write lock. A missing receipt
alone is not evidence of failure. The studio saves only keys and operation
scopes in browser local storage and checks receipts on recovery. Lost browser
storage, concurrent tabs, unkeyed clients, proxies that strip the header, and
receipt-table downgrade are outside this guarantee. No automatic resubmission
of an uncertain creation is performed.

A single worker supervisor holds an OS advisory lock on the shared local volume.
It runs 1–4 job threads and periodically promotes due schedules. Bounded recurring
series repeat immutable job snapshots at UTC-hour intervals, skip missed slots,
require a finite approval covering all occurrences, and reject paid providers.
SQLite serializes occurrence creation and promotion. SQLite
atomically claims jobs and stores attempt owners and heartbeats. Recovery occurs
after the supervisor obtains the OS lock; an expired heartbeat alone does not
permit work to be stolen from a live supervisor. Owner-fenced checkpoints and
completion prevent stale attempts from changing job status. Each supervised
attempt writes media in its own directory and publishes final files only after a
conditional completion update. Shared asset cache writes use keyed locks.
Marked render-attempt directories are removed on exit or on a later locked
startup. Procedural silence and particle overlays are scoped to each attempt;
older unmarked attempt directories are retained for manual review.
Provider operations use cross-process file locks and configurable start spacing;
internal polling reads are not individually throttled. All API and worker
processes sharing storage must use consistent limit settings.
Local sound generation additionally locks each novel/cache key across API and
worker processes. A durable pending marker prevents silent resubmission if a
sound request's outcome is unknown; a completed validated cache clears it.
Local sound cache entries also receive a checksum baseline on first use. A
missing or changed recorded entry fails without another submission; recovery
requires a different seed. Legacy entries cannot be verified before baselining.
This design is for one host and a local filesystem, not distributed workers or
network filesystems. SQLite remains a bottleneck as concurrency grows.

Jobs snapshot the reviewed plan revision, voice assignments and configuration,
image settings, selected references, animation settings, audio asset paths,
render options and limits. The scheduler supports optional UTC approval expiry;
an expired job fails before it starts. Cancellation is checked around stages,
provider calls and FFmpeg processes. Cached assets and per-attempt records support
recovery, while uncertain external animation submissions are not automatically
repeated. Only idempotent provider status reads receive automatic exponential
backoff; a failed generation submission is never blindly retried. Paid calls
remain disabled because the application cannot guarantee a strict provider
invoice ceiling.

Character voice, provider, speed and description edits use optimistic revision
checks in the studio. The API retains an optional revision for compatibility;
clients omitting it can overwrite concurrent changes and should migrate to
revision-aware writes. Preview playback uses saved settings.
Plan persistence serializes speaker identity resolution with alias creation;
Director calls occur before the SQLite write lock is acquired.

New jobs also store hashes of selected uploaded illustrations, visual cuts,
parallax masks and audio files used from storage. Regenerated cues do not require
the old sound file unless another track uses it. For each attempt, the worker
copies selected inputs and character references to a private temporary
directory, checks the copies against their saved hashes, and consumes the copies
for the render. Copies are bounded to 50 MB each and are removed at attempt
exit; marked directories left by a crash are removed on the next locked worker
startup. Recurring jobs retain the approved hashes. Legacy jobs without hashes
retain their previous path-only behavior for those assets. Generated image and
speech cache entries receive a checksum baseline at first use and fail if subsequently
changed; that does not verify older entries before baselining or lock caches
throughout rendering. Storage must remain trusted.

SQLite also stores optional non-secret Director, voice, image, animation and
lip-sync choices and non-secret local sound/other URLs and model names. Null values fall back to
backend environment configuration; Piper model paths and credentials remain
backend-controlled. API requests apply
one set of choices to each newly queued job or batch, whose provider settings
remain snapshotted. The UI cannot enable a paid provider through these choices.

Character-reference edits in the studio carry a revision and execute under a
SQLite write lock. A stale save or removal is rejected; legacy clients may omit
the revision for backward compatibility, but their updates still increment it.
Reference-generation jobs remain mutually exclusive through finalization. The
corresponding migration stops for preexisting conflicts instead of discarding
jobs.

The Director supports deterministic offline analysis, optional Ollama, and a
local Chat Completions-compatible contract. Indexed model modes preserve original
segments and validate structured annotations, but still require human review.
Story facts are chapter-indexed and bounded before analysis. Imported fiction is
untrusted data. Earlier live experiments found that some local models changed
source text or produced incorrect story inferences; those results are not proof
of current model quality.

Voice providers include system speech, an optional local HTTP contract, and an
optional separately installed Piper CLI. Image
providers include mock illustrations and local ComfyUI. Approved, chapter-valid
character references can condition the ComfyUI image-to-image workflow, without
any guarantee of identity consistency. A fixed local ComfyUI SVD animation
workflow and optional local HTTP animation and lip-sync contracts are implemented
but have only simulated coverage. SVD uses the source image, not the animation
text prompt. Lip sync requires an explicit authorization attestation and is limited
to eligible single-speaker dialogue. Neither ComfyUI nor a local lip-sync model
is bundled.

Characters can override the default voice provider with a local provider. Job
creation validates and snapshots the provider configuration for each speaking
character, and recurring jobs copy that snapshot. Narration uses the default;
older jobs without overrides retain their saved default. Provider-specific voice
settings participate in speech cache keys, and the timeline exposes only the
provider name and voice ID, not endpoint configuration.

Experimental still-image parallax accepts a user-supplied, novel-scoped mask of
the same dimensions as an uploaded illustration. The scene plan and job snapshot
retain its asset ID; the worker verifies dimensions and builds a two-layer
FFmpeg graph. It is limited to Economy mode without visual cuts or source-image
regeneration, does not infer depth, and may show ghosting. Only simulated graph
and worker tests have run; visual output remains unverified.

Audio and visuals are synchronized to measured media durations. Uploaded music
and sound effects require user authorization; a synthesized placeholder is not
licensed music. User-entered source, attribution and license notes are frozen in
job snapshots and included in timing manifests; they do not verify rights. The
timing manifest records asset provenance and final timing.
The usage ledger distinguishes estimates, reservations and confirmed evidence;
actual external invoice reconciliation is not implemented. The API exposes job
history, storage usage and explicit finished-output removal, preserving records
and accounting history. See `RELEASE_CHECKLIST.md` for verification boundaries.

Optional user-entered planning rates are stored separately from the paid
reservation ledger. They produce labeled estimates from saved-plan quantities
and user assumptions, but cannot authorize dispatch or enforce an invoice cap.
