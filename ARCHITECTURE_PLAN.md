# DEXTOX architecture and phased build plan

## Current scope: Phase 05 Smart Choice and Personalized Decision Support

The latest user request authorizes closure of verified Smart Choice gaps only. Preserve authentication, encrypted schema-6 data, memory, guidance and existing payment functionality. Do not implement or expand Digital Payment Companion in this phase. Older phase/scope sections below are historical records, not current authorization. Deterministic approved-candidate ranking, explicit feedback/confirmation, durable preferences, private assistance drafts and verifiable session recovery are authoritative; see the current Smart Choice contract in README.md.


## Historical implementation: Digital Payment Companion

The user's explicit Phase 05 request supersedes earlier “do not start payments” scope notes below. Implement payment **understanding and review only**, reusing FastAPI, existing bearer authorization/assignments, encrypted schema-6 records, patient/caregiver dashboards and reviewed speech. Preserve all prior modules. There is no payment execution, banking integration, credential collection, fraud verdict or automatic financial authorization.

The new `payments.py` module adds labelled manual/text extraction, optional local in-memory Tesseract OCR, strict field validation, optional constrained Groq verification with deterministic fallback, explainable policy/recipient/duplicate/inconsistency/uncertainty indicators, encrypted expiring review state, assigned-caregiver settings/help resolution and privacy-aware audit. The UI exposes upload, correction through a new review, explanation/audio, acknowledgement, cancellation, help and caregiver history. All mutations are transactional and version checked; acknowledgement also validates the current risk/policy digest. Images and raw OCR text are not persisted. Schema remains 6 and no payment execution endpoint exists.

OCR requires a local Tesseract executable; unavailable or failed extraction must remain explicitly failed/uncertain with manual entry available. Engine-confidence signals are not calibrated extraction accuracy. Real provider/device/OCR verification is distinct from simulated adapter tests. See the current README section for contracts, evidence and limitations.

Phase 05 evidence: baseline 63 tests; full suite **75 passed, 0 failed, 0 skipped**, with 12 payment tests reverified after the final parser refinement. JavaScript/voice checks and diagnostics pass. Browser checks confirm caregiver policy, manual review/threshold indicator, help/resolution, patient acknowledgement with `payment_executed:false`, and 390px layout. Schema remains 6, credentials unchanged. Native Tesseract installation is an external blocker: Windows Package Manager reported “No applicable installer found” for both user and machine scopes. Real image OCR is therefore not accepted/complete on this machine; UI capability reporting and manual fallback are explicit. Live model/device acceptance remains unverified. No payment execution was added.

## Latest closure scope — 2026-12-18

The latest supplied master prompt authorizes audit and closure of Smart Choice only. Existing Memory/Guidance and communication primitives are preserved. No Digital Payment Companion or new Personal Communication Bridge work is included.

Verified pre-edit baseline: 52 tests. This slice adds dashboard review-before-confirmation, confirmed-only learning, idempotent confirmation retry, go-back/cancel, per-option rejection and noncycling alternatives, explicit simplification/help, structured reason provenance and score components, restriction/preference conflict counts, assigned-caregiver preference correction/reset/disable/history and bounded recent management views. Schema remains 6; encrypted records and existing indexes are reused. Older explicit-confirm API clients remain compatible; new dashboard sessions require review. Scope/expiry/context/source/preference checks run in SQLite transactions. A review-stage audit defect discovered by new tests was fixed rather than waived.

Current full suite: 60 passed, 0 failed, 0 skipped. New closure tests cover review/no learning, confirm/retry concurrency, rejection tracking, scoped caregiver corrections, stale revision after reset, revoked definitions and rollback. JavaScript/voice-adapter checks and editor diagnostics pass. Browser evidence verifies candidate creation/correction, mobile two-card review/back/rejection/keyboard confirmation, honest network failure/recovery and cancellation. The separate fresh demo uses port 8016; no earlier preview process was intentionally stopped.

Benchmarks executed at 20/100/500/1000 candidates with deterministic filtering/ranking/source SQL timing, full API distributions and concurrency four. At 1000 candidates the measured mean was 330.169 ms sequential and 2739.867 ms concurrent; concurrent p95 was 3547.882 ms. Zero errors in 80 measured requests. See README.md for all distributions, dataset/hardware/sample limitations and algorithmic costs; these are not production SLOs. Groq configuration was checked without printing secrets: no API key is configured, so live inference is blocked/unverified. Real microphone/audibility/accessibility-user acceptance are also unverified with manual steps documented. Module closure is a verified prototype, not production certification. Next work is external/device acceptance and retained-history performance hardening, not automatic payment development.

## Latest scope: finish the existing Smart Choice Simplifier

The latest supplied prompt authorizes completing the existing Smart Choice Simplifier without duplication. It supersedes the earlier stop-at-04A instruction for this bounded feature only. No Digital Payment Companion work is authorized by this slice.

The existing choice engine is extended with two-choice defaults, explicit category/availability filters, approved simple labels/pictures, rotating alternatives, repeat/explain/reject/cancel and reviewed voice commands, five-minute session expiry, preference consent/disable/reset/correction/history and caregiver help-request drafts. ContextRepository is reused within the choice transaction so concurrent context/source/preference changes cannot slip between validation and selection. All outcomes still require patient action; ask-caregiver only creates an unsent draft requiring the existing message confirmation flow. Optional structured Groq intent validation falls back to deterministic choices and cannot supply candidates or alter constraints. No new dependency, service or database migration; schema remains 6 and existing encrypted records/version history are preserved. See README.md for full audit, contracts, implementation files and remaining limitations.

Verification: pre-edit baseline 43 passing tests; current suite **52 passed, 0 failed, 0 skipped**. JavaScript syntax, reviewed voice routing and editor diagnostics pass. Local browser flows verify two-card presentation, alternatives/repeat/explain, selection/rejection/cancellation, preference disable/reset/history and unsent caregiver drafts. Synthetic 20-candidate/50-request recommendation benchmark: mean 63.486 ms, p95 84.829 ms, maximum 124.773 ms; hardware/transport/dataset and unverified real-device/provider limits are in README.md. Local demo uses port 8015. Stop after this milestone; do not start payments.

## Latest scope: Phase 04A Context Collection Engine

The newly supplied development prompt authorizes a deterministic Context Collection Engine and explicitly requires stopping after Phase 04A. This narrower slice takes precedence over the historical roadmap. Existing Phase 03 and the previously built decision/communication foundation remain intact; do not replace them or introduce another stack. Phase 04B intent recognition, 04C decisions and 04D response routing are not implemented by this slice.

The context API combines UTC server time, currently authorized activity/session state, last confirmed/current steps, paused tasks, explicit saved preferences, approved memory inventory, valid pending reminders and minimal recent patient event summaries. It reuses schema-6 encrypted storage, reads sources in one SQLite transaction, and emits privacy-aware ID-free audit events. Encrypted 60-second snapshot tokens support freshness revalidation, not action authorization. Multiple active tasks require explicit session selection. No new LLM, camera, network integration, infrastructure or medical scoring is added. See the Phase 04A section in README.md for inspection findings, contracts, evaluation results and limitations.

Phase 04A verification: **43 tests passed, 0 failed, 0 skipped**; JavaScript syntax/voice checks and editor diagnostics passed. Local synthetic context API benchmark (22 approved memories, 10 active sessions, 50 reads): average 46.298 ms, p95 60.266 ms, maximum 68.865 ms. Dataset, hardware, transport and limitations are documented in README.md. Phase 04A is complete at this bounded API foundation; stop before Phase 04B implementation.

## Current execution scope — 2026-12-17

The user explicitly authorized **Phase 04: Personal Decision and Communication Intelligence**. This section supersedes conflicting phase assignments and next-step instructions below. Features 7 (Smart Choice Simplifier), 9 (Personal Communication Bridge), and 13 (Adaptive Information Simplifier) belong to this authorized Phase 04. Phase 03 remains intact. Other future features remain out of scope; feature 18 remains unassigned. No reminders or automations are rescheduled.

Implemented foundation: encrypted approved choice/contact definitions; context and bounded voluntary-feedback ranking restricted to approved allowed options; explicit patient selection/reject-all; reviewed typed/voice drafts; opt-in structured extractive LLM intent classification with invalid-output rejection; expiring, cancellable, transactional confirm-before-send to the in-app caregiver inbox; saved larger text, fresh-state step read-aloud and optional approved installed pictures through existing guidance. No external message delivery or arbitrary-document generative simplification is implemented.

Schema remains 6; no new services or dependencies. New records reuse existing scoped encrypted storage and retention. See README.md for current contracts and evaluation limits. The historical catalog and roadmap below are retained as design history, not current implementation instructions or acceptance claims.

Verification on 2026-12-17: **36 Python tests passed** (31 unchanged regressions plus 5 Phase 04 acceptance tests). Both JavaScript files pass syntax checks; voice adapter checks, including reviewed message dictation, pass; editor diagnostics report no errors. Local browser checks passed for caregiver choice/contact creation, patient choice selection/reject-all, draft preview/confirmation, caregiver inbox receipt, activity creation, saved concise/larger-text presentation and audio-control non-progression. These checks do not establish live provider quality, actual audible output/microphone performance, accessibility acceptance or external delivery.

## Historical 18-feature reference (current scope above takes precedence)

This historical catalog records the supplied feature vision. The explicitly authorized Phase 04 scope above supersedes its old assignments for features 7, 9 and 13. It does not schedule work, change reminder dates, or claim all 18 features are complete. Feature 18 remains unassigned. All other unimplemented features remain out of scope.

Status: **Foundation** means a bounded implementation with automated evidence, not real-world acceptance; **Partial** identifies a reusable primitive but missing feature behavior; **Planned** means the feature is not implemented. No model accuracy, independence score or clinical capability is implied.

| # | Feature: problem → solution | Main input | Output | Core component | Phase | Current evidence / remaining gap |
| --- | --- | --- | --- | --- | --- | --- |
| 1 | **Adaptive Task Guidance:** forgotten next step → one approved step at a time | Selected activity, approved steps, explicit action | Next step, approved help/simpler text, completion | Persistent workflow state machine | 03 | **Foundation:** [guidance tests](tests/test_guidance.py) verify explicit confirmation, help/repeat without advancement and completion gates. Spoken `done` is not a supported alias; use `confirm step`. |
| 2 | **Visual Task State:** forgotten readiness → compare visible objects with an approved checklist | Camera frame, approved checklist, patient confirmations | Observed and remaining checklist items | Vision adapter plus task state | 04 | **Planned:** generic object detection exists, but does not inspect or advance activity checklist state. Require uncertainty handling and explicit patient confirmation. |
| 3 | **Interruption Recovery:** unfinished activity → offer saved progress | Persisted session, last confirmed step, confirmation | Resume, restart or dismiss | Persistent activity sessions | 03 | **Foundation:** [guidance tests](tests/test_guidance.py) verify pause/resume, restart persistence and stale/concurrent confirmation rejection. No automatic progression after interruption. |
| 4 | **Personalized Assistance Level:** fixed help → patient-selected support | Explicit level and help requests; any future interaction signal must have a transparent rule | Concise, standard or guided approved presentation | Assistance policy tied to session state | 03 | **Foundation:** explicit preference persists; help/simpler temporarily changes this step only. No capacity scoring or silent care-setting changes. |
| 5 | **Forgotten Item Recovery:** misplaced object → last confirmed observation | Object observation, patient-confirmed location, timestamp | “Last confirmed at…” with source/time | Personal object observation history | 04 | **Planned:** no confirmed observation-history model. A detected object class cannot establish location, identity or ownership. |
| 6 | **Voice-to-Action:** difficult navigation → validated supported intents | Transcript and selected session | Authorized action or unsupported-command message | Intent adapter and backend validator | 03 | **Partial:** nine exact activity commands are tested in [guidance tests](tests/test_guidance.py) and [voice checks](tests/test_voice.cjs). Speech requires review/send. Starting a task, generic “next step” and item search are not voice intents yet. |
| 7 | **Smart Choice Simplifier:** too many choices → small approved selection | Approved options, saved preferences, authorized context | A few optional choices with sources | Preference retrieval and choice rules | 05 | **Planned:** assistance-level preferences are not a general choice recommendation engine. Need authorized option records and deterministic selection tests. |
| 8 | **Digital Payment Companion:** confusing transaction screen → explain before a decision | User-selected transaction text/image | Merchant/amount summary for review | OCR/parser with confirmation gate | 07 | **Planned:** no OCR or payment parsing. Must not initiate payments or infer that a transaction is safe. |
| 9 | **Personal Communication Bridge:** difficulty expressing a need → reviewable draft | Patient words, approved contact/context | Editable message; sending requires explicit action | Constrained drafting | 05 | **Planned:** no drafting/contact/send workflow. Never treat a draft as authorization to send. |
| 10 | **Environmental Hazard Awareness:** missed visible obstacle → cautious advisory | Camera frame, supported hazard detections | Advisory with uncertainty | Vision classifier and conservative alert rules | 07 | **Planned:** generic YOLO labels are not validated hazard detection. Require task-specific evaluation and unknown handling. |
| 11 | **Personal Document Explainer:** difficult document → extracted, simplified details | User-selected document image | Extracted fields and sourced explanation | OCR, document parsing, constrained simplifier | 06 | **Planned:** no OCR/document pipeline. Extraction uncertainty and preservation of original meaning need tests. |
| 12 | **Personal Space Organizer:** forgotten usual storage → approved recorded location | Object, caregiver-registered place, optional confirmation | Usual storage location with provenance | Location records and retrieval | 04 | **Partial:** object/place memories and graph answers already exist in [workflow tests](tests/test_workflow.py). A dedicated registration/confirmation UI and structured location lifecycle remain future work. |
| 13 | **Adaptive Information Simplifier:** lengthy instructions → chosen format/amount | Approved text, explicit presentation preference | Short text, one step, optional audio/larger text | Constrained presentation adapter | 03 | **Partial:** approved main/simple/help variants and one-step presentation are implemented; browser read-aloud currently reads conversation answers, not a dedicated activity-step audio control. No saved large-text preference yet. |
| 14 | **Safe Outdoor Journey Companion:** difficulty following familiar route → saved journey support | Explicit location permission, approved route, live location | Simple directions or explicit approved-contact option | Location adapter and route/session state | 07 | **Planned:** no geolocation/routes. Activity sessions alone do not validate navigation safety. |
| 15 | **Clothing and Weather Assistant:** uncertain clothing → preference-based options | Wardrobe, activity, current weather | Optional clothing choices with reason | Weather adapter and preference rules | 05 | **Planned:** no weather integration or wardrobe records; no weather data is fetched or scheduled by this reference. |
| 16 | **Appliance Interaction Guide:** confusing controls → model-specific approved instructions | Appliance/model, caregiver or manufacturer source | Grounded step-by-step explanation | Identification/OCR and approved retrieval | 06 | **Planned:** activity definitions can hold approved text but do not identify appliance models or verify instructions against hardware. |
| 17 | **Personal Emergency Context Card:** difficulty explaining needs → approved card | Approved profile and contacts | Readable card and explicit contact option | Scoped profile and UI | 05 | **Planned:** no emergency card or contact workflow. No automatic emergency calls. |
| 18 | **Personal Independence Progress:** unclear support history → descriptive interactions over time | Confirmed events and explicit consent settings | Activity history and descriptive trends | Scoped, consent-controlled event summaries | Unassigned | **Planned:** audit events exist, but no consent-controlled trend dashboard. Do not infer capacity, diagnose or create an independence score. |

### Test-file reference and verification boundary

Verification on 2026-12-11 using the project's Python 3.14.2 virtual environment: current project suite **31 passed, 0 failed, 0 skipped**; external six-test reference run against the current backend **6 passed, 0 failed, 0 skipped**. These are separate runs, not 37 distinct project tests. The external file was not modified or copied over project tests.

- The supplied external `C:/Users/DELL/Downloads/test_workflow.py` is a six-test legacy snapshot: basic conversation/repeat, caregiver approval/revocation/deletion, roles, simulated camera consent, ambiguity, and encrypted storage/isolation/expiry. It is a reference only and must not replace the current project tests.
- Current [workflow/security tests](tests/test_workflow.py), [multimodal tests](tests/test_multimodal.py), [reminder/feedback tests](tests/test_assistance.py), [guidance tests](tests/test_guidance.py), and [voice checks](tests/test_voice.cjs) provide the current regression evidence. The full Python suite has 31 cases; that is not a claim of 31 implemented features or coverage of all 18 catalog entries.
- Preserve existing in-app reminders, feedback and explainable reminder suggestions as shared assistance primitives; do not reschedule or create tasks while updating this reference.
- Future acceptance must test each feature through real API/UI flows, including scope, consent, source validity, uncertainty, interruption and explicit user confirmation where applicable. Fictional/fake-model tests do not establish real-device usability, model accuracy or clinical suitability.

## Implementation status — 2026-12-11

Guided Assistance Foundation extends the verified schema-5/27-test base with schema 6: approved versioned activity definitions in the existing encrypted record store, encrypted patient sessions and preferences, atomic confirmed-only progression, interruption recovery, and backend-validated speech intents. Help/repeat/simpler presentation uses only approved text; no LLM or inferred capacity setting is used. Current verification: 31 Python tests passed, 0 failed, 0 skipped; JavaScript syntax, voice-command adapter checks and editor diagnostics passed. Existing reminders, feedback and suggestions remain intact. See README.md for API/state contracts. Phase 04 is not implemented.

Phase 02 source gate was verified with all 22 regression tests passing before Phase 03 edits. The local folder has no Git metadata. Phase 03 now adds schema 5 encrypted reminders and feedback, atomic/idempotent completion, caregiver management, 30-second in-app polling, and optional reminder-grounded suggestions. The full regression suite reports 27 passed, 0 failed, 0 skipped; JavaScript syntax and voice-adapter checks pass. API contracts and retention/delivery limitations are documented in README.md. There is no push delivery, external scheduler, clinical prediction, recurrence or automatic memory modification. Real-device/accessibility and user evaluation remain outstanding. The original roadmap below is design history, not a claim that every proposed capability is implemented.

## Design decision

Keep the existing FastAPI + SQLite + HTML/JS modular monolith. Do not introduce React, PostgreSQL, Redis, or a second service until a measured need exists. The present `app.py`, `memory.py`, `vision.py`, and `graph.py` are the starting modules, not disposable scaffolding.

## End-to-end flow

```mermaid
flowchart LR
  Patient[Patient text / voice / camera] --> UI[Browser UI]
  Caregiver[Caregiver facts / consent / corrections] --> UI
  UI --> API[FastAPI auth and validation]
  API --> Decision[Decision pipeline]
  Decision --> Retrieval[Hybrid retrieval]
  Decision --> Graph[Approved relationship graph]
  Decision --> Vision[Optional YOLO / FaceNet]
  Retrieval --> Store[Encrypted SQLite records]
  Graph --> Store
  Vision --> Decision
  Decision --> Gate[Scope, approval, freshness, ambiguity gate]
  Gate --> Answer[Source-backed answer or clarification]
  Answer --> UI
```

## Inner contracts and dashboard representation

| Component | Input | Internal stages | Output | Dashboard evidence |
| --- | --- | --- | --- | --- |
| Authentication | Bearer token | constant-time comparison → role → patient scope | authorized principal or denial | account scope, role, denied-request count |
| Memory | Caregiver fact | validate → approve → encrypt → store → audit | record ID/version | totals by category, pending approval, expiry |
| Retrieval | Question + patient scope | normalize → keyword/embedding candidates → score → ambiguity gate | ranked approved fact IDs | query count, no-match/ambiguous rate, measured latency |
| Graph | Subject + predicate | approved edges → deduplicate/contradiction check → bounded traversal | source-linked paths | fact count, pending facts, conflicts |
| Vision | Camera frame | image validation → generic detection/consented face comparison → memory association | labels, tentative match, uncertainty | enabled state, measured latency, uncertain scans; never raw frames |
| Conversation | Text or transcript | intent → retrieve → validate → compose from facts → optional speech | answer, source, clarification | grounded/no-answer counts, not raw private prompts |
| Reminder | Approved event + due time | recurrence expansion → idempotent due check → delivery → completion/snooze | reminder state | upcoming, due, completed, missed |
| Feedback | Report + target answer | submit → caregiver review → correction → reindex → audit | accepted/rejected correction | pending reviews, correction trend |
| Prediction | Approved routine history | explainable frequency rule → suggestion → approval | suggestion and reason | proposed/accepted/rejected counts |

Dashboard numbers must be computed from scoped backend records or events. Show `not measured` when a metric has no instrumentation; never fabricate confidence percentages or model accuracy.

## Delivery phases and exit gates

1. **Foundation:** strengthen token/database behavior; integrate relationship facts into retrieval; add source-backed answers, ambiguity tests, and a fictional retrieval evaluation set. Exit: scoped and revoked facts never appear in answers; baseline retrieval metrics are reproducible.
2. **Multimodal:** preserve browser voice; return structured camera detections; associate objects only with approved memories; calibrate face uncertainty on consented/synthetic test cases. Exit: unknown faces remain unknown and camera failure does not break text use.
3. **Assistance:** implement real reminder due times, recurrence, completion, snooze, idempotent scheduling; then feedback review and explainable routine suggestions. Exit: restart-safe reminders and unapproved corrections never become trusted facts.
4. **Experience:** expose each working backend flow in patient and caregiver screens; build dashboard component drill-downs and accessible mobile layouts. Exit: every visible control calls a real API and has loading/error states.
5. **Validation:** security/isolation tests, browser E2E, retrieval and vision evaluation, latency benchmarks, deployment guide. Exit: publish actual measured results with dataset/hardware details and remaining limitations.

## Historical next implementation slice (already completed)

The relationship API exists, but it is not wired into conversational answers or the UI. Finish that integration first, with fact provenance and ambiguity behavior, before starting reminders or a frontend rewrite. The current test environment also needs supported Python and installed dependencies before the integration suite can serve as a gate.
# Historical closure: adaptive object-aware guidance

The latest user request authorizes Phase 04 guided-assistance/object-aware integration only. Preserve previously implemented payments, communication, memory and authentication; historical phase labels below are not instructions to rebuild or remove them. Extend encrypted schema-6 activity/session payloads with object requirements, optional skips, expiry, explicit assistance, and mapped presentation states. Critical transitions remain deterministic and patient-controlled. See the current README section for contracts and model/device verification limitations.

## Current authorization — Phase 07 Personal Communication Bridge

The current explicit user request supersedes historical phase restrictions. Extend the existing encrypted message inbox, scoped contacts, browser speech and atomic confirmation contracts rather than rebuilding them. Preserve the Phase 06 advisory-only payment companion. No external messaging or payment execution is authorized. Bounded bilingual templates, explicit ambiguity/editing, patient-selected approved context, separately confirmed caregiver replies and retention controls are the current implementation scope. Verification and remaining device/language limitations are documented in [the implementation report](./PHASE_06_07_REPORT.md).
