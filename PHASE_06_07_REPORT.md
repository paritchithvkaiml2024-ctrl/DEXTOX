# DEXTROX Phases 06–07 implementation and verification

Verified locally on 2026-12-20, Windows, Python 3.14.2, at http://127.0.0.1:8015/.
This report distinguishes working bounded implementations from unmeasured model/device capabilities.

## Result and preservation

- Extended the existing encrypted payment reviews and message inbox; did not rebuild memory, facial recognition, guidance, choices or authentication.
- SQLite `PRAGMA user_version` remains **6**; `PRAGMA integrity_check` returned **ok**. No SQL migration or patient-data deletion was required. New optional fields live in the existing encrypted JSON records; old records remain readable.
- Existing token digests, expiry/revocation/rotation, patient scope and caregiver assignments remain in force. No production credentials, authentication bypass, payment execution or external message delivery was introduced.
- The development database remains `.dev-demo/database/records.sqlite3`. Keys and local access credentials remain in the existing private, ignored development directory, not this report.

## Files

| Area | New files | Modified existing files |
|---|---|---|
| Payment pipeline | [payment_ocr.py](./payment_ocr.py), [payment_understanding.py](./payment_understanding.py), [requirements-payments.txt](./requirements-payments.txt) | [payments.py](./payments.py), [dev_server.py](./dev_server.py), [.env.example](./.env.example), [web/payments.js](./web/payments.js) |
| Communication | [communication.py](./communication.py) | [intelligence.py](./intelligence.py), [web/intelligence.js](./web/intelligence.js) |
| Shared integration | — | [app.py](./app.py), [memory.py](./memory.py), [web/index.html](./web/index.html), [web/style.css](./web/style.css), [VS Code task](../.vscode/tasks.json) |
| Tests/evaluation | [test_payment_companion.py](./tests/test_payment_companion.py), [test_payment_ui.cjs](./tests/test_payment_ui.cjs), [payment_fixtures.py](./tests/payment_fixtures.py), [benchmark_payments.py](./tests/benchmark_payments.py), [test_communication.py](./tests/test_communication.py), [benchmark_communication.py](./tests/benchmark_communication.py), [payment results](./payment_evaluation.json), [communication results](./communication_evaluation.json) | [test_payments.py](./tests/test_payments.py) now verifies prepare-help then explicit send; [test_voice.cjs](./tests/test_voice.cjs) now explicitly checks microphone permission failure and empty recognition |
| Documentation | This report | [README.md](./README.md), [ARCHITECTURE_PLAN.md](./ARCHITECTURE_PLAN.md) current authorization supersedes historical restrictions |

## Phase 06: advisory payment companion

### Architecture and pipeline

Visible file selection or explicit capture consent → preview → explicit scan → validated PNG/JPEG/WebP decode → bounded resize, grayscale, median denoise and contrast enhancement → local OCR → allowlisted parsing/classification → explainable warnings → deterministic English/Tamil explanation → encrypted review.

RapidOCR 1.4.4 with ONNX Runtime 1.32.0 was installed in the existing isolated environment and exercised with real raster images. Models are local; initialization is cached and inference is serialized with bounded ONNX thread counts. The existing Tesseract TSV adapter remains supported. `--ocr none` or missing optional packages leaves manual entry available.

Uploads are limited to 1.5 MB / 4 megapixels; malformed files are rejected. Camera/screen capture requires both an explicit app confirmation and browser permission, shows a preview, and captures only on a separate click. Tracks stop after capture/cancellation/logout/page exit. No background screen monitoring exists. Images and raw OCR are not stored or sent to the LLM. Browser object URLs are released and selected image data cleared after processing. Original files on the user's device are not deleted.

Amounts use exact decimal validation. Only explicit labels produce merchant, amount, currency, reference and purpose. Classification distinguishes send/receive/request/refund/unknown, action labels, and claimed successful/failed/pending status. A screenshot's claimed status is never independently verified settlement. Missing or blurred information stays unknown. Image quality checks are heuristics, not calibrated probabilities.

### Risk and privacy behavior

Rules cover missing/unrecognized recipients, amount thresholds, conflicting labels/amounts, repeated reviews, money requests, low-confidence OCR, poor image quality and instruction-like text. Advisory labels are **No specific warning detected**, **Review recommended**, or **Additional verification required**. None guarantees safety or confirms fraud.

Sensitive financial identifiers, standalone PIN/OTP/password labels and account-like text are rejected in manual input. Sensitive OCR causes conservative whole-result abstention: raw content is discarded before persistence or optional provider use. This intentionally sacrifices non-sensitive fields in that screen; upload a cropped replacement. OCR may miss sensitive text, so users must still crop identifiers before upload. Pattern redaction is not a universal financial-data detector.

New summaries are patient-private by default; explicit sharing or explicitly confirmed in-app help makes them visible to the assigned caregiver. Legacy summaries preserve their previous sharing contract. Help first creates an unsent draft; `confirm_help` is a separate action. Corrections create linked new reviews, preserving original history. Configurable retention is 1–90 days for new summaries. Reads hide expired retained data immediately; startup/hourly purge performs logical deletion. No forensic erasure claim is made for encrypted database pages/backups.

The existing versioned, atomic review state machine is preserved. Acknowledge only records review, never payment authorization. Caregivers resolve requested reviews but cannot acknowledge on the patient's behalf.

## Phase 07: Personal Communication Bridge

### Architecture and AI/speech pipeline

Browser speech recognition or typed words → editable transcript → explicit recipient/language/context selection → deterministic bilingual phrase reconstruction → optional validated extractive LLM check → encrypted private draft → ambiguity resolution / patient edit → recipient/message preview → explicit confirmation → existing atomic in-app caregiver inbox → separately confirmed caregiver reply.

The structured representation validates original transcript, detected language, suggested message, alternative interpretation, uncertainty indicators, clarification requirement, translation status and output language. Unicode-aware detection distinguishes English, Tamil, mixed and unknown text. Curated equivalents cover water, calling a son, appointment questions, help, repetition and rest. Unknown wording remains verbatim; unsupported translation requires clarification rather than a fabricated translation. A doctor's appointment question never becomes an asserted appointment.

The configured LLM is optional and opt-in. It can only return an exact validated suggestion using the existing structured contract; unsupported facts, recipients and alternate spans are rejected. Timeout/unavailable/invalid responses fall back locally. There is deliberately no unbounded generative translation or automatic personal-memory inference.

Patients may explicitly select up to five currently approved/visible/active memories and a confirmed message from the preceding 24 hours. Context is displayed separately, not silently added to the message. Scope and source versions are checked again at confirmation; changed/revoked context prevents sending. Contact approval, visibility, activity and version are also revalidated. No recipient is inferred from words like “son.” All configured contact routes remain the internal assigned-caregiver inbox, not a telephone/SMS destination.

Browser STT preserves the existing permission/error/unclear-speech fallback and sends no recording to this backend. The recognized transcript is editable before generation. TTS uses English/Tamil voice language hints; actual installed voices and recognizer language support are device/browser dependent. DEXTROX stores no raw voice recordings; browser speech providers may process audio under their own permissions.

### Persistent workflow and safety

Existing `message` records and lowercase legacy status values are retained for compatibility. New bridge records additionally carry `workflow_state`, transition history, generation metadata, encrypted revisions, selected context, replies, expiry and retention deadlines:

```mermaid
flowchart LR
  DRAFT --> TRANSCRIBED
  DRAFT --> GENERATED
  TRANSCRIBED --> GENERATED
  GENERATED --> NEEDS_CLARIFICATION
  GENERATED --> READY_FOR_REVIEW
  NEEDS_CLARIFICATION --> READY_FOR_REVIEW
  READY_FOR_REVIEW --> CONFIRMED
  CONFIRMED --> DELIVERED
```

Cancellation is available before delivery. Pending expiry is derived from the persisted five-minute deadline and blocks confirmation/editing. `CONFIRMED` and internal `DELIVERED` are recorded in one SQLite transaction: delivery means available in the internal inbox, not an external receipt. Invalid input is rejected without delivery; provider errors use fallback rather than a misleading delivered or failed message. There is no external delivery/failure/retry transport state.

Session creation has request-UUID idempotency; changed payload reuse is rejected. Edits use version checks and require the patient's explicit meaning confirmation. Editing never renews expired drafts. Unsubmitted edits disable the UI send control. Atomic confirmation and unique message identity prevent duplicate inbox entries, including through the legacy confirmation route. Draft text and cancelled messages are hidden from caregivers.

Caregivers can create approved phrase templates, use existing approved-contact management, configure language/retention preferences, see explicitly delivered messages and send a separately confirmed, clearly attributed reply. Patients can delete a conversation and its replies. New messages have configurable 1–90 day retention (default 30), with immediate read filtering and scheduled logical purge; existing deadlines are unchanged. Audit events contain actions/IDs, not transcript bodies. This is not an emergency-response service.

## API documentation

All endpoints require the existing bearer authentication and patient scope. Bodies reject extra fields. `version` is required for edits/actions. The API is documented here because the existing application intentionally disables public OpenAPI routes.

| API | Role | Contract |
|---|---|---|
| `GET /api/communication/capabilities` | Both | Honest browser-STT, bounded translation and internal-only delivery capabilities |
| `GET/PUT /api/communication/preferences` | Both | `language: original/en/ta`, `retention_days: 1..90`; applies to new messages |
| `GET /api/communication/templates` | Both | Curated phrases plus approved custom templates; caregiver also sees unapproved custom templates |
| `POST /api/communication/templates` | Caregiver | `label`, `text`, `approved`; never sends a message |
| `GET /api/communication/context` | Patient | Scoped approved memory choices and retained recently confirmed conversations |
| `POST /api/communication/sessions` | Patient | `request_id`, `text`, optional `contact_id`, `target_language`, `input_mode: typed/reviewed_speech`, `use_llm`, `memory_ids`, `context_message_id`; generates an unsent draft |
| `GET /api/communication/sessions[/{id}]` | Both | Patients see their retained drafts/history; caregivers only delivered messages |
| `PUT /api/communication/sessions/{id}` | Patient | `version`, `text`, `contact_id`, `meaning_confirmed`; edits/clarifies without sending |
| `POST /api/communication/sessions/{id}/actions` | Patient | `version`, `action: confirm/cancel`; revalidates all sources/recipient/expiry |
| `POST /api/communication/sessions/{id}/replies` | Caregiver | `request_id`, `text`, `confirm: true`; idempotent internal reply |
| `DELETE /api/communication/sessions/{id}` | Patient | Deletes message/revisions/replies; preserves content-free audit |
| `GET /api/payments/capabilities` | Both | Configured OCR availability, no execution/image retention |
| `GET/PUT /api/payments/policy` | Caregiver | Currency threshold map, approved recipient list, `retention_days` |
| `POST /api/payments/reviews` | Patient | Existing manual/image fields plus `language`, `share_with_caregiver`, `correction_of`, request UUID |
| `GET /api/payments/reviews[/{id}]` | Both | Retained patient-private/shared review filtering |
| `POST /api/payments/reviews/{id}/actions` | Scoped role | `version`, `action` or reviewed supported `utterance`, current `risk_digest` for acknowledgement; help uses `help` then `confirm_help` or `cancel_help`; caregiver `resolve` requires resolution |
| `GET /api/payments/audit` | Caregiver | Scoped content-free payment event history |

Translation and generation are one conservative session-creation operation, not fake independent translation/transcription services. Regeneration creates another unsent draft; patient editing corrects/clarifies an existing one. Actual STT is supplied by the browser, not a nonexistent server model.

## Actual verification

- Full regression: **121 Python tests passed**, 35.855 seconds. An additional focused run of the 12 legacy payment tests passed after adding preprocessing to the retained Tesseract adapter.
- JavaScript syntax checks passed for all three application scripts. Existing Node voice-adapter and authentication-UI checks passed. New payment-capture adapter checks passed for explicit consent, competing permission results, cancellation and track cleanup. These are simulated permission results, not physical camera tests. Editor diagnostics reported no errors in edited application modules.
- Coverage includes real synthetic raster OCR, blur/corruption/missing fields, redaction, suspicious input, classification, thresholds, duplicate reviews, encrypted retention, draft privacy, explicit help, translation fallback, ambiguity, invalid LLM responses, cross-patient/role denial, expired/revoked credentials, context revocation, cancellation/expiry, edit history, restart persistence, concurrent confirmation and duplicate caregiver replies.
- Fixed a demo-lifespan race revealed by fast tests: periodic purge now waits until the next interval and joins any in-flight SQLite cleanup worker before deleting temporary demo storage.
- Existing Starlette/httpx test-client deprecation warning remains; it did not fail tests.

### Measured evaluation, not production accuracy

Raw per-sample results and exact methodology: [payment_evaluation.json](./payment_evaluation.json), [communication_evaluation.json](./communication_evaluation.json).

| Measurement | Actual result | Dataset / limitation |
|---|---|---|
| OCR merchant/amount/currency exact extraction | 27/27 fields | Nine readable, complete, non-sensitive synthetic English labeled screens |
| Transaction type classification | 11/11 | Twelve total screens, blurred case excluded from type scoring; unknown/sensitive abstention included |
| Warning precision / recall | 87.5% / 100% | Micro-averaged flags: TP 14, FP 2, FN 0; two extra conservative warnings on blurred input |
| OCR / explanation API median latency | 1370.34 / 1440.43 ms | Twelve local real-OCR samples; first includes initialization; not a production SLO |
| Expected communication wording | 12/12 exact matches | Manually labeled fictional transcripts, including ambiguous/unsupported cases; same-template evaluation, not an independent semantic benchmark |
| Supported translation exact wording | 6/6 | Curated bilingual equivalents only; no general translation-quality claim |
| Message generation / API median latency | 0.069 / 12.17 ms | Local deterministic generation and TestClient API; excludes microphone, TTS and external inference/network latency |
| Duplicate delivery prevention | Eight concurrent confirmations → one delivery event | All retries returned the same internal message |
| Speech recognition WER | **Not measured** | No recorded audio corpus or live microphone samples were available; typed transcripts are not speech-recognition results |

No real banking information was used. Small synthetic datasets do not establish performance on arbitrary UPI layouts, Tamil OCR, camera lighting, real users, dialects or clinical scenarios. Native microphone/camera permissions, audible TTS and general translation quality require device/user validation. Optional face/YOLO models were not newly evaluated by this phase. CPU inference is serialized; production rate limiting, worker isolation and realistic concurrency/load benchmarking remain deployment work.

### Browser workflows verified on the actual local frontend

- Patient login and independent caregiver login through the access-token form; both authenticated dashboard APIs worked after application restart.
- Real OCR of the fictional ₹150 screen, ₹5,000 request warnings, unrecognized recipient, blurred-screen abstention, sensitive-screen rejection and image-preview release.
- Payment help remained a visible unsent draft until separately confirmed; caregiver saw and resolved only the shared review and had no patient acknowledgement button.
- Water request generation, explicit internal send, family-call request preview/cancellation, Tamil-to-English conversion and unavailable-LLM deterministic fallback.
- Ambiguous “call them” disabled confirmation; the patient edited the suggestion, explicitly confirmed meaning, then cancelled it before delivery.
- Caregiver inbox received the confirmed water message but not unconfirmed/cancelled family messages; a separately confirmed caregiver reply appeared in the patient dashboard.
- Caregiver phrase-template creation and payment-policy update worked. Template/message/reply persistence survived an actual server-process restart. Explicitly selected recent confirmed conversation context was displayed separately in a new unsent draft.

Browser verification used fictional records in the existing development scope. Existing memories, workflows, choices and audit records were preserved. No payment was made and no external message was claimed.

## Reproduce and access

From this repository directory:

```powershell
& '.\.venv\Scripts\python.exe' -B dev_server.py --port 8015 --ocr rapidocr
# Separate private terminal, only when you need to copy existing development tokens:
& '.\.venv\Scripts\python.exe' -B dev_server.py --provision-only --show-tokens

& '.\.venv\Scripts\python.exe' -B -m unittest discover -s tests -q
node tests/test_voice.cjs
node tests/test_auth_ui.cjs
node tests/test_payment_ui.cjs
& '.\.venv\Scripts\python.exe' -B tests/benchmark_payments.py payment_evaluation.json
& '.\.venv\Scripts\python.exe' -B tests/benchmark_communication.py communication_evaluation.json
```

Open http://127.0.0.1:8015/ in separate tabs and enter the corresponding local patient/caregiver token. Normal startup never prints tokens. Credentials persist across restart unless expired, revoked or explicitly recovered/rotated. Use existing approved contact management before preparing a message; explicitly choose a recipient for every new message. Do not reuse development credentials for deployment.

No system-wide integration or further feature phase was started. The bounded language/device limitations above remain explicit acceptance limitations, not fabricated completed capabilities.
