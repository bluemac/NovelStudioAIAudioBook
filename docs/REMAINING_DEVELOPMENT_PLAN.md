# Remaining development plan

**22 work packages, estimated 1,495–3,315 engineering hours** for the complete originally requested product, excluding procurement, model training, provider-account approvals, license fees, GPU acquisition, long provider negotiations and calendar delays. This is a coarse range, not a quote. It assumes an experienced small team, access to suitable local GPU hardware and models, an existing codebase that remains stable, and no major redesign. Packages are deliberately non-overlapping at the primary-owner level; regression and release QA are centralized in R18. Work can run in parallel only after dependencies are satisfied. A qualifying paid provider may not exist, so R14 has **no bounded completion date** and this range cannot guarantee a 100%-complete product.

P0 means a blocker for the intended customer outcome or safe release; P1 is needed for the full stated specification or a professional product. **Block** means: Yes = blocks a credible production release of the stated product; Full = blocks the complete original feature promise, though a narrower explicitly labeled local-only release could omit it. All live/paid/provider/render tests below require separate future authorization; the current task authorized documentation navigation only.

| ID / phase | Remaining task and affected components | Priority / complexity | Estimate | Dependencies | Done when | Block |
|---|---|---|---:|---|---|---|
| R01 Foundation | Establish target Mac environment and a documented real end-to-end acceptance baseline: Compose, UI, worker, asset providers and local storage. | P0 / M | 60–140 h | Hardware, permitted live testing | A clean target installation persists data and produces, plays and exports an independently inspected episode. | Yes |
| R02 Director | Select, integrate and evaluate a capable local Director model and improve structured scene planning (`providers/director.py`, agents, schemas). | P0 / L | 70–150 h | R01, suitable model/GPU | Representative chapters produce validated, useful scenes, prompts, emotion, locations and effects without unsupported inventions. | Yes |
| R03 Narrative fidelity | Improve dialogue attribution, thought recognition, source preservation and editorial checks; include the observed Rowan misattribution. | P0 / L | 50–100 h | R02 | An agreed annotated corpus meets explicit attribution/coverage and preservation thresholds; uncertain cases are surfaced. | Yes |
| R04 Import | Support dependable whole-novel chapter splitting and review for EPUB/PDF/TXT, rather than treating each file as one chapter; retain bounded/DRM-safe parsing. | P1 / M | 35–75 h | None | Users can review and reorder detected chapters; malformed and oversized files fail safely. | Full |
| R05 Continuity | Validate and improve bounded chapter-indexed retrieval, character/relationship/injury/ability state, review and conflict resolution over long novels. | P0 / L | 50–110 h | R02–R03 | Multi-chapter fixtures show relevant continuity and no future-fact leakage; manual corrections persist. | Yes |
| R06 Voices | Deliver suitable licensed/original multi-character speech, stable assignments, supported delivery controls and real preview/interoperability (`voice.py`, Character Studio). | P0 / L | 70–160 h | R01; R13–R14 for paid providers | Multiple characters have perceptibly distinct, stable voices; unsupported emotions are not spoken as instructions. | Yes |
| R07 Artwork | Validate and improve in-app cinematic art, reference-sheet approval, reference conditioning and visual identity across episodes (`image.py`, references, worker). | P0 / XL | 100–220 h | R01, suitable image model | Multiple distinct scene images and reviewed characters remain recognizably consistent in representative episodes. | Yes |
| R08 Generative animation | Complete and verify selected-scene/full-mode local or authorized provider workflows for reactions, creatures and battle sequences. | P1 / XL | 120–260 h | R07, suitable service; R14 if paid | Approved duration limits are honored and real clips integrate with fallback and timing; quality is reviewed. | Full |
| R09 Lip sync | Complete optional opt-in authorization, provider integration and measured-speech alignment for supported scenes. | P1 / L | 50–120 h | R06, R08 | A real compatible service demonstrates synchronized output and a safe fallback. | Full |
| R10 Sound and music | Deliver an authorized sound-generation integration and/or licensed catalog, ambience and per-cue regeneration; preserve upload rights metadata. | P1 / L | 60–140 h | Licensed service; R14 if paid | Sources and rights are clear; selected effects and music are reusable and work in a real mix. | Full |
| R11 Media pipeline | Verify/fix actual FFmpeg graphs, audio timing, transitions, subtitles, normalization, clipping, aspect ratios and exports. | P0 / XL | 80–180 h | R01, representative assets | Independently decoded MP4/MP3/SRT meet agreed timing, loudness and playback tolerances; implement M4A if retained in scope. | Yes |
| R12 Episode editor | Complete required numeric draft behavior, accessible multitrack editing, preview, clear measured/estimated timings and conflict recovery. | P0 / L | 70–150 h | R11 | Browser tests cover scene/track edit, reorder, preview, save/reload, invalid input and stale revisions without data loss. | Yes |
| R13 Provider coverage | Implement requested OpenAI/Anthropic Director, OpenAI TTS/ElevenLabs and other selected adapters only where authorized and supportable; retain clear unavailable states. | P1 / XL | 100–220 h | Contracts/credentials; R14 for billable use | Supported adapters pass fake-contract and separately authorized live interoperability tests; credentials remain backend-only. | Full |
| R14 Cost guarantee | Find a qualifying provider/account or redesign billing to enforce episode and monthly invoice ceilings, including startup/idle/storage/failures; add trusted reconciliation. | P0 / XL | 120–300 h | Provider-side enforceable controls, contractual evidence | Concurrent and uncertain requests cannot exceed approved caps; confirmed charges reconcile. If impossible, keep paid calls disabled and narrow product claims. | Yes for paid promise |
| R15 Job recovery | Extend idempotent handling to all externally significant job/control paths; validate retry, cancellation, rate limits, crash recovery and storage failures. | P0 / L | 60–130 h | R01 | Interrupted and uncertain work recovers without duplicate paid submissions or lost completed assets. | Yes |
| R16 Security | Threat-model local deployment, secrets, prompt injection, imports, local-service trust and any network exposure; add authentication/authorization if remote/multi-user hosting is required. | P0 / XL | 80–180 h | Deployment scope | Independent security review and targeted abuse tests pass for the documented trust boundary. | Yes |
| R17 Persistence | Backup and restore database plus volume, verify upgrades/downgrades, corrupt/missing assets and long-library performance. | P0 / L | 45–100 h | R01 | A populated project is restored on a clean target host and history/assets remain intact. | Yes |
| R18 QA | Build independent end-to-end, accessibility, performance, cross-platform-as-needed and failure-injection test suites; quantify coverage and fix discovered defects. | P0 / XL | 120–220 h | R02–R17 | Release criteria pass on intended environment with evidence; mocks are clearly distinguished from real tests. | Yes |
| R19 Packaging | Harden Mac Compose/install/start/upgrade path, pin/review dependencies, replace development-serving assumptions and document operational support; test Windows/Linux only if they are target platforms. | P0 / L | 60–140 h | R01, R16–R18 | A clean-machine installation, upgrade, restart and recovery are repeatable on each chosen target. | Yes |
| R20 Usability/docs | Resolve long scrolling, terminology, required-field interaction, accessibility and novice onboarding; reconcile historical checklists with actual status. | P1 / L | 40–100 h | R12, R18 | Representative new users complete documented tasks and the guide matches the tested release. | Yes for customer release |
| R21 Rights and policy | Establish source-text, image, voice and music licensing/consent workflow and product disclosures. | P1 / M | 30–70 h | Legal/licensor input | Users can identify rights obligations; examples and bundled assets have documented permissions. | Yes for distribution |
| R22 Operations | Add actionable diagnostics, bounded logs/retention, support procedures, monitoring and incident/upgrade playbooks. | P1 / L | 50–110 h | R15–R19 | Operators can identify failed stages, recover, restore and support a running installation without exposing secrets. | Yes for supported release |

## Suggested execution phases

1. **Baseline and fidelity:** R01–R05, plus model/hardware selection. Establish real evidence before expanding claims.
2. **Core production:** R06–R07, R11–R12, R15; deliver a reliable reviewed still-image episode first.
3. **Advanced media:** R08–R10 and R13; keep unsupported providers explicitly unavailable. R14 is an external feasibility gate, not a task that can safely be bypassed.
4. **Release:** R16–R22, including backup/restore, independent real-media and browser QA, licensing and target-platform deployment.

**Critical blockers now:** no demonstrated strict paid invoice cap; no demonstrated reliable Director on representative material; no verified production-quality in-app visual/voice continuity; no current complete browser-to-playable-export acceptance; no formal local security/operations release assessment. The current audit cannot resolve the live gates under the instruction not to call providers or render media.

## Development since the audit

The table and effort range above are the original audit estimates, not a new
completion measurement. Subsequent offline development has added a source-text
comparison in Episode Studio, additional explicit offline speech and thought tags with bounded quote parsing, reviewable EPUB/TXT/PDF import candidates, PDF
missing-text page warnings, protection for unsaved import previews, and a native
SQLite/storage backup and restore command. PDF chapter grouping is heuristic;
source comparison cannot verify attribution or meaning. The archive command
requires stopped writers, is unencrypted, excludes external databases and models,
and has only synthetic local tests. These changes advance R03, R04, R12 and R17;
none of those packages has met all of its stated acceptance criteria. In
particular, browser acceptance, Docker volume restore and audiovisual output
remain unverified under the current testing restrictions.

A bounded Settings check now reports unavailable references to primary image,
sound, music and completed-episode files without opening them. It does not
validate contents, check every artifact or replace the required clean-host
restore and real-media verification.
