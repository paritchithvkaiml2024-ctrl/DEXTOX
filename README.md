# Dextox

## License

This project is licensed under the [MIT License](./LICENSE).

## Phase 05 — Digital Payment Companion (development-safe)

### Scope and implementation

Payment understanding/review is now authorized; previous roadmap prohibitions are historical. This module cannot execute, approve, verify or schedule a payment. No banking/UPI integration, PIN, OTP, password or full-card collection is provided. Risk indicators are not confirmed fraud. Existing Memory, Guidance, Smart Choice, patient/caregiver scopes and schema **6** are preserved. The actual pre-edit baseline was **63 passing Python tests**, and both existing development credentials returned 200 from the running `/api/session` before development. Credentials were not rotated by this feature.

`payments.py` reuses existing encrypted/versioned record and audit primitives, role dependencies, image validation, scoped SQLite transactions and optional structured Groq adapter. `web/payments.js` and the existing page add patient/caregiver controls; existing speech routing supplies reviewed commands. New encrypted record kinds are `payment_review` and `payment_policy`; no new table, schema migration, service or Python dependency is required. `tests/test_payments.py` provides synthetic acceptance coverage. Existing module regression tests remain intact. Only optional native Tesseract is needed for real local image OCR.

```mermaid
flowchart LR
  Input[Manual fields / reviewed speech / chosen image] --> Validate[Auth + size/type/secret screening]
  Validate --> Extract[Labelled deterministic parser / local OCR]
  Extract --> Facts[Validated known fields or explicit missing values]
  Facts --> Risk[Scoped policy + uncertainty + recent-review indicators]
  Risk --> Store[Encrypted SQLite review / expiry / version]
  Store --> Patient[Patient reviews / acknowledges / cancels / asks for help]
  Patient --> Caregiver[Assigned caregiver resolves a requested review]
```

### Input and extraction contract

Manual fields: merchant/recipient, positive decimal amount, explicit INR/USD/EUR/GBP, optional reference and purpose. Currency is never inferred from locale or converted. Supported labelled text examples:

```text
Merchant: Fictional Grocery
Amount: INR 250.00
Reference: SYNTHETIC-ABC
Purpose: Groceries
```

Supported labels include merchant/recipient/paid to/to, amount/total/paid/transaction amount, currency, reference/transaction ref/UTR and purpose/description. Natural unlabelled dictation is not guaranteed to parse: review the transcript and fill manual fields. Missing facts remain null; multiple explicit totals/currencies or conflict with a manual amount produce an inconsistency flag. All stored monetary amounts use bounded exact Decimal parsing, not floating point; malformed grouping, negatives, zero, excess precision and amounts over one billion are rejected. No model fills absent facts.

Uploads are base64 JSON images, validated as actual PNG/JPEG/WebP, under roughly 1.5 MB encoded-input allowance and four megapixels. Browser prechecks are not the security boundary; backend validation runs independently. Optional local OCR runs Tesseract with PNG bytes on stdin and TSV on stdout, without a shell or temporary frame files, with a 12-second timeout. Configure `DEXTOX_TESSERACT` to an installed executable, or place `tesseract` on PATH before starting the server. No executable/model is silently downloaded. If unavailable/failing, the review explicitly reports `ocr_unavailable`/`ocr_failed` and `EXTRACTION_FAILED`; typed entry remains usable. Tesseract's mean reported word confidence is returned as an engine signal only; manual input is `null`/not measured, never an invented percentage.

Known sensitive labels (PIN/OTP/password/CVV/bank-account/card-number) and full-card-length digit strings are rejected in typed fields before storage or inference. Detected sensitive OCR is discarded, with no raw OCR or image persisted or sent to a model. This is conservative pattern screening, not a guarantee of recognizing every secret in an arbitrary image. Users must crop/remove all such data before upload. Policy names and thresholds use the same screening. Logs/audit contain IDs/actions/actors/outcomes only, not amounts, recipients, references, images or transcripts; normal encrypted payloads intentionally contain the reviewed transaction fields.

Optional `use_llm` reuses existing bounded structured extraction verification: only the already parsed non-secret field JSON is sent, never images or raw OCR. The output must preserve that JSON verbatim with a supported intent. Unsupported, malformed, unavailable or fabricated output cannot replace fields and falls back to deterministic extraction. This is conservative validation, not unconstrained generative receipt understanding. The configured adapter has a 15-second timeout and no automatic retries. No live provider accuracy claim is implied.

### Risk indicators and review state

Caregivers configure exact case-insensitive approved recipient names and per-currency amount thresholds. Defaults have **no invented amount limit** and an empty recipient list; all unknown names are transparently flagged. Flags include missing recipient, missing amount/currency, unrecognized recipient, amount above the configured threshold, potential duplicate review, amount/currency inconsistency and low/unavailable OCR confidence (<0.75). A potential duplicate means another scoped recent review of the same recipient/amount/currency, not evidence of an actual duplicate payment. Checks inspect up to 1,000 recent retained reviews within 24 hours, ignoring cancelled/failed and inactive expired reviews; acknowledged reviews count through that window. Recent dashboard history is bounded to 100 records. No fraud probability or safe-to-pay verdict is returned.

```mermaid
stateDiagram-v2
  [*] --> CREATED
  CREATED --> EXTRACTED: known extracted/manual fields
  EXTRACTED --> REVIEW_REQUIRED
  CREATED --> EXTRACTION_FAILED: no validated fields
  REVIEW_REQUIRED --> ACKNOWLEDGED: patient explicit current acknowledgement
  REVIEW_REQUIRED --> CAREGIVER_REVIEW_REQUESTED: patient requests help
  EXTRACTION_FAILED --> CAREGIVER_REVIEW_REQUESTED: patient requests help
  CAREGIVER_REVIEW_REQUESTED --> REVIEW_REQUIRED: caregiver reviewed
  CAREGIVER_REVIEW_REQUESTED --> EXTRACTION_FAILED: correction needed
  REVIEW_REQUIRED --> CANCELLED
  CAREGIVER_REVIEW_REQUESTED --> CANCELLED
  REVIEW_REQUIRED --> EXPIRED
  CAREGIVER_REVIEW_REQUESTED --> EXPIRED
```

Lifecycle history is encrypted in each record. CREATED commits before bounded extraction; EXTRACTED and REVIEW_REQUIRED are stored with separate version/audit transitions in the extraction-completion transaction. An interrupted CREATED record cannot acknowledge; cancel it and create a new request because no image is retained for replay. Fifteen-minute expiry is computed on reads and persisted on an attempted mutation; expired actions return the explicit EXPIRED state without acknowledgement. The same request UUID/payload is idempotent; conflicting reuse returns 409. Concurrent/retried acknowledgement with the original version commits once, returns the same terminal review and emits one acknowledgement audit event. No “paid” status exists; `payment_executed` is always false.

All actions recheck patient scope, expected version, lifecycle and expiry inside `BEGIN IMMEDIATE`. Acknowledgement additionally needs merchant/amount/currency and the current `risk_digest`; changed policy or newly discovered duplicate indicators force refresh/review rather than silent acknowledgement. Caregivers may only resolve requested help (`reviewed` or `needs_correction`), not acknowledge on a patient's behalf. A caregiver resolution is not a payment approval or fraud/safety verdict. Correcting details creates a new review instead of overwriting an acknowledged history entry. Cancellation and expiry never acknowledge.

### API

Existing bearer headers and assignment scope apply. Prefix: `/api/payments`.

| Endpoint | Role and contract |
| --- | --- |
| `GET /policy`, `PUT /policy` | Caregiver; `{thresholds:{INR:"1000.00"},recipients:["Fictional Grocery"]}`. No bank credentials or execution configuration. |
| `POST /reviews` | Patient; `{request_id:UUID?,merchant?,amount?,currency?,reference?,purpose?,text?,image?:base64,image_kind:"screenshot" or "receipt",use_llm:false}`. Never send secrets. |
| `GET /reviews` | Either scoped role; last 100 encrypted-history reviews, current indicators and effective expiry. |
| `GET /reviews/{id}` | Either scoped role; current review, version, fields, indicators, risk digest, confidence/provenance and explanation. |
| `POST /reviews/{id}/actions` | `{version,action:"read|acknowledge|cancel|help|resolve",risk_digest?,resolution?}` or exactly one reviewed `utterance` instead of action. Acknowledgement requires current risk_digest. |
| `GET /audit` | Caregiver-only minimal scoped payment events, without raw financial fields. |

Example: `POST /reviews` with `{merchant:"Fictional Grocery",amount:"250.00",currency:"INR"}`; inspect returned fields/indicators, then send `{version:<returned>,action:"acknowledge",risk_digest:<returned>}`. This acknowledges **reviewed details only**, not a financial transaction. A mismatched/stale version or risk digest returns 409; cross-scope IDs return 404; wrong role returns 403; bad credentials remain 401.

### Dashboards and voice

Patient: upload a cropped screenshot/receipt or enter labelled/manual details, review large amount/recipient text, inspect indicators, read/repeat/stop explanation, acknowledge, cancel or ask caregiver. Missing extraction has an explicit manual-entry path. Caregiver: manage amount thresholds and approved recipients, see review/help history, resolve requested reviews, inspect explanations and minimal audit history. No mock payment success, external messaging, bank login or transfer button is present.

Existing browser STT fills reviewed payment detail/command fields only. Exact commands: **read payment details**, **repeat payment explanation**, **cancel payment review**, **acknowledge transaction details**, **request payment help**. The patient must review and send; every command uses the selected review's expected version and backend checks. Read-aloud refreshes state through the same API. Unsupported recognition or synthesis retains typed/buttons fallback. Acknowledgement is an explicit labelled action whose text says no payment is performed.

### Verification boundary

Actual implementation verification: baseline **63 passed**; the final expanded full suite reported **75 passed, 0 failed, 0 skipped** in 66.663 seconds (an earlier full run passed in 72.118 seconds). Payment-focused tests were additionally rerun after the final parser refinement: **12 passed** in 3.985 seconds; these are part of the 75, not additional distinct tests. JavaScript syntax, reviewed-payment voice adapter checks and editor diagnostics passed. Real browser checks on port 8015 passed caregiver thresholds/recipient settings, manual fictional INR 250 review with threshold explanation, patient help request, caregiver resolution without an acknowledgement control, patient read/stop/acknowledgement, and mobile layout at 390px. The API returned ACKNOWLEDGED with `payment_executed:false`. The existing credentials/key/data are reused when loading the final server code on 8015.

**Native OCR installation blocker:** Tesseract was not installed. A read-only Windows Package Manager lookup found the package, but both user- and machine-scope installation attempts returned **“No applicable installer found.”** No OCR installation succeeded, and no real OCR accuracy result is claimed. The authenticated `/api/payments/capabilities` endpoint reports this accurately; the UI clearly offers manual entry rather than pretending an image was read. To enable real image extraction, an operator must install a compatible Tesseract executable and set `DEXTOX_TESSERACT` before restarting the app. No raw screenshots were sent to a hosted OCR service as a workaround.

Acknowledgements preserve the risk flags and policy version actually reviewed, in addition to current indicators displayed by later reads. The existing development tokens and encrypted database key were reused, not rotated or replaced. Credentials still authenticate both roles on 8015. Missing native OCR is an external acceptance blocker for image-only use; the manual/text review and caregiver flows are implemented and browser verified. Live Groq, real microphone recognition and actual audibility remain unverified. No payment, financial fraud verdict or clinical capability was implemented or claimed.

New synthetic tests cover exact labelled fixtures, missing/incorrect text, real image-format validation, a fake TSV binary boundary, low confidence, timeout/unavailable OCR, malformed amounts, threshold/recipient/duplicate flags, secret rejection, role/scope/credential gates, stale voice, policy/risk changes, concurrent acknowledgement, idempotency and encrypted restart/schema preservation. Fake OCR subprocess output is **not** measured live OCR accuracy. Device microphone/audio and live Groq remain separate manual acceptance checks. No financial advice or payment execution was introduced.

## Verified manual development login and restart — 2026-12-18

The renewed manual-login investigation found that the existing task already named port 8015; the screenshot's 8014 configuration was stale. The old page showed connection-refused polling because its backend had stopped. The task has now been changed to a native VS Code **process** task with separately quoted arguments rather than PowerShell shell syntax, and uses port 8015 consistently. `.env.example` now leads with the isolated development launcher and hashed-role configuration instead of misleading plaintext-token examples. This does not establish which credential caused a historical 401 in a stopped instance; it fixes a repeatable current launch/credential workflow without weakening authentication.

Two new independent random development credentials were issued using existing `Store.rotate` and explicitly printed in the local terminal at the user's request. Their digests were verified in the active SQLite `credentials` table for patient/caregiver in the `local-development` scope; expiry remains enforced through the existing persisted account configuration, and the assignment exists in `assignments`. The raw values remain in protected `.dev-demo/access.json` and are not recorded in repository documentation. Use the current freshly issued values, not old short `demo-patient` / `demo-caregiver` strings, configuration SHA-256 digests or an encryption key.

Actual frontend verification: both newly issued credentials opened their respective dashboards **before and after a real server restart**, using the unchanged raw strings. The tested backend PID changed from 53156 to 52548; its startup output identifies the same absolute `.dev-demo/database/records.sqlite3` path. Audit event count persisted from 25 to 30 during verification. Both token digests remained correct and unexpired; schema stayed **6**. Patient access to the caregiver endpoint returned 403; caregiver access returned 200. Final regressions: **63 passed, 0 failed, 0 skipped** in 127.202 seconds, including the prior 62 and a new registered-token/two-lifecycle persistence test. JavaScript syntax, voice checks and editor diagnostics passed. Existing patient databases, encryption keys, revocation entries and application security were not deleted or bypassed.

### Exact manual startup (PowerShell)

The server is already started by this verification. Do not launch a second process on the same port. To start it later, after stopping the existing development instance, keep this terminal open:

```powershell
Set-Location -LiteralPath 'C:\Users\DELL\Downloads\dextox-workflow(4)\dextox'
& '.\.venv\Scripts\python.exe' '.\dev_server.py' --port 8015 --show-tokens
```

`--show-tokens` is an explicit development-only disclosure option: it prints the current patient and caregiver values in your local terminal for copying. Keep that terminal private. Normal restarts reuse valid credentials; do **not** use `--recover` for an ordinary restart. Sign out intentionally revokes that role's token. To deliberately reissue both development tokens after revocation/expiry, stop this instance first and run the same command with `--recover`; previously issued values will then become invalid. No production tokens are hardcoded.

Both dashboards use `http://127.0.0.1:8015/`: paste the patient value to open Memory companion, or the caregiver value to open Caregiver dashboard. Paste only the value, without quotes or `Bearer `. Use a fresh page/tab to switch roles without revoking the other role's token. Closing/reloading a tab is not Sign out. The raw development values were supplied directly to the user as requested; do not share them or reuse them outside this local development instance.

## Development login recovery — 2026-12-18

### Findings, without guessing the historical 401

The initial browser request to `http://127.0.0.1:8015/` returned **connection refused**, and no listening process was found on 8015. The saved VS Code task targeted **8014**, not the requested port. The previous temporary demo process/database could therefore not be interrogated. Its historical “Enter a valid access token” cannot honestly be attributed specifically to revocation, rotation or a mistyped credential without that instance's state.

The exact message originates in `authorize()` after `GET /api/session` cannot match the bearer against the configured credential or its SQLite rotated override. The frontend trims the token and sends `Authorization: Bearer <raw-token>`; it does not hash the input or provision accounts. Normal-mode matching is constant-time SHA-256 digest comparison, persisted rotated digests override configured digests, expiry is checked, and revocation is checked. The existing Sign out route permanently revokes that bearer; it is not merely local UI logout. Rotation makes the previous token fail authentication. These behaviors are covered by original regression tests and the new hashed development provisioning/recovery tests. They have **not** been bypassed or disabled.

### Restored instance and data boundary

`dev_server.py --port 8015` now starts a loopback-only, persistent **development** instance through the existing normal-mode hashed account configuration, not hardcoded demo/production credentials or legacy plaintext-token mode. It generates independent random 32-byte patient/caregiver bearer values and a Fernet key on first use, then reuses them. Startup rotates revoked/expired local development tokens using existing `Store.rotate`; `--recover` explicitly rotates both. Revocation entries remain intact. The two roles are assigned to the isolated `local-development` scope. This is a new empty development workspace, not a claim to recover the previous temporary demo dataset.

- Active database: `.dev-demo/database/records.sqlite3`, absolute path printed by the launcher; verified schema **6**, one assignment, both configured SHA-256 roles unexpired.
- Private encryption/account configuration: `.dev-demo/configuration.json`. Raw development access values: `.dev-demo/access.json`.
- Development tokens expire after seven days. Files live outside `web/`, are excluded from version control, and the directory's Windows ACL was verified restricted to the current owner/user plus Windows administrative/system principals. No secrets are printed on startup or in this report.
- The launcher configures only its own process: `DEXTOX_DEMO=0`, absolute isolated `DEXTOX_DATA`, generated key and hashed account configuration, lexical memory and optional vision off. It does not edit `.env`, existing deployment configuration, previous temporary stores, or other patient databases. It never clears/rebuilds a patient database or revocation table.
- The VS Code task now consistently launches this helper on **8015**, replacing the stale 8014 ephemeral-demo target. Existing modules and schema remain unchanged.

### Access both dashboards securely

Open `http://127.0.0.1:8015/`. On your own machine, privately open `.dev-demo/access.json` and copy the **value** of `patient` for the patient dashboard, or `caregiver` for the caregiver dashboard. Paste only the raw value into Access token and select Continue. Do not paste the field name, quotes, a SHA-256 digest, an encryption key, or the `Bearer ` prefix. Do not share the file or paste tokens into chat/issues/logs.

From PowerShell in this project directory, you may copy the appropriate raw value directly to your local clipboard:

```powershell
(Get-Content -LiteralPath .\.dev-demo\access.json -Raw | ConvertFrom-Json).patient | Set-Clipboard
# For the caregiver dashboard instead:
(Get-Content -LiteralPath .\.dev-demo\access.json -Raw | ConvertFrom-Json).caregiver | Set-Clipboard
```

Use separate tabs for the two roles. **Sign out revokes that token**; the UI now explicitly tells you to obtain fresh credentials. To recover after sign-out/expiry, stop this development server, then run:

```powershell
& '.\.venv\Scripts\python.exe' dev_server.py --recover --port 8015
```

Reopen the private access file and copy the new values. The helper refuses incomplete/mismatched credential files rather than overwriting an independently rotated credential; use the established authorized rotation workflow if credentials were changed elsewhere. Keep the configuration/key backed up separately for any data worth preserving. This helper is for local development, not production credential distribution or deployment.

### Verification

Both patient and caregiver dashboard logins were verified in the actual browser on port 8015 using freshly provisioned raw credentials, without printing them. An intentionally invalid token remained rejected with 401. New tests exercise SHA-256 provisioning, role separation, sign-out revocation, expired-token recovery, existing rotation, old-token denial, encrypted-store record preservation, restart recovery and schema 6. Full regression result: **62 passed, 0 failed, 0 skipped** in 106.346 seconds. JavaScript syntax, voice-adapter checks and editor diagnostics passed. No authentication bypass or security exception was added.

| Browser API check | Patient | Caregiver |
| --- | --- | --- |
| `/api/session` | 200 | 200 |
| `/api/reminders` | 200 | 200 |
| `/api/activities` | 200 | 200 |
| `/api/intelligence/catalog` | 200 | 200 |
| `/api/caregiver` | 403 | 200 |
| `/api/metrics` | 403 | 200 |
| `/api/intelligence/choice-management` | 403 | 200 |

## Smart Choice closure audit — 2026-12-18

This latest scope supersedes older completion notes below. It closes reproducible integration gaps in Smart Choice only; the existing communication primitive is reused for unsent assistance drafts, not developed as a new module. No payment work is included. Pre-edit verification: **52 passed**. Final current verification: **60 passed, 0 failed, 0 skipped** in 109.731 seconds (an earlier full run also passed in 92.904 seconds). JavaScript syntax/voice-adapter checks and editor diagnostics passed. A reproducible review-audit defect discovered by the new tests was fixed: entering review no longer emits a confirmed-selection event or invalidates its own context. A 390px caregiver-layout overflow discovered in browser inspection was fixed by wrapping bounded history/inspection panels.

### Coverage and risk matrix

| Feature | Frontend | Backend / encrypted database | Evidence | Initial gap / risk | Current status / files |
| --- | --- | --- | --- | --- | --- |
| Approved choices, categories, restrictions, pictures | Existing caregiver editor | Existing scoped/versioned `choice` records | Original regressions + category/filter tests | Unverified media devices; public images must be non-sensitive | Complete bounded implementation; `intelligence.py`, `web/intelligence.js` |
| Review then explicit confirmation | New review/back/confirm screen; reviewed voice commands use same API | New review stage on `choice_run`; atomic confirm + duplicate retry handling | Closure review/no-learning, cancel/back, concurrency tests | Previously dashboard selected and committed in one action | Complete for dashboard; legacy explicit-confirm API preserved; `choice_support.py` |
| Rejection / alternatives / simplify | Connected buttons and explanations | Rejected and seen IDs tracked per run; exhausted pool offers help | Rejected choices never return test | Previously alternatives cycled through shown choices | Complete; no fabricated alternatives |
| Caregiver preference controls | New correction/reset/disable/history section | Same preference service, caregiver actor audit, scoped management endpoint | Assigned-caregiver and foreign-scope tests | Previously patient-only preference UI/API | Complete; caregivers cannot enable patient personalization |
| Structured reasons and conflicts | Short explanations; caregiver inspection | Meaningful reason codes, score components, restricted-preference conflict count | Structured score/reason test | Reasons previously only free text + scores | Complete bounded deterministic explanations |
| Reset/stale context/concurrent confirmation | Version/revision-bearing requests | Existing SQLite transactions + expected revision + context digest | Old and new stale/reset/concurrent/rollback tests | Review audit bug; stale correction race | Complete for versioned clients; legacy compatibility noted below |
| Expiry/network recovery | Deadline timer, no false success on fetch failure, refresh/retry | Five-minute expiry; confirm retry idempotency | API expiry tests and browser checks | Stale cards remained visible indefinitely | Complete bounded handling |
| Voice / audio / accessibility | Text/buttons, reviewed dictation, fresh-state TTS | Same authorization/action validation | Adapter tests, browser/manual checklist | Actual microphone/hearing cannot be verified automatically | Partial: real-device acceptance unverified |
| Groq reliability | Optional opt-in with fallback | Existing structured/extractive adapter; no model authority over eligibility | Mocked malformed/invalid/unavailable output tests | Live credentials/provider behavior not established | Fallback complete; live model unverified |
| Analytics/performance | Caregiver audit/reasons from real records | Real timing counters, limited management/history reads | Scale benchmark below | Small 20-candidate-only measurement | Synthetic scale verified, production throughput unverified |

Existing authentication, credential expiry/revocation/rotation, encrypted personal memories, consented profile gates, schema migration compatibility, persistent guidance, reminders, relationships and interruption recovery remain covered by the preserved regressions. No service, dependency or schema migration was added: **schema 6** persists additive encrypted session/preference fields. Management and selection history read at most 100 recent runs through a parameterized SQL LIMIT; these are recent windows, not a complete historical archive. Broader context and preference learning still grow with retained data; production pagination/materialized preference state remain technical debt.

### Actual architecture and interaction

```mermaid
flowchart LR
  Patient[Patient text / reviewed voice] --> API[FastAPI auth + validation]
  Caregiver[Assigned caregiver dashboard] --> API
  API --> Context[Existing scoped context repository]
  Context --> Engine[Hard filter + explainable rank]
  Engine --> Store[Encrypted SQLite schema 6]
  Store --> Review[Two cards → review → confirm]
  Review --> API
  API --> Learning[Confirmed explicit feedback only]
  Groq[Optional bounded Groq] -.validated intent or fallback.-> API
```

```mermaid
sequenceDiagram
  Patient->>API: Request approved choices
  API->>SQLite: Validate scope, context, definitions, preferences
  API-->>Patient: At most two distinct options + version + expiry
  Patient->>API: Select for review (no learning)
  API-->>Patient: Review label + current version
  Patient->>API: Explicit confirm
  API->>SQLite: Revalidate + atomically commit once
  API-->>Patient: Confirmed choice (no external action)
```

```mermaid
sequenceDiagram
  Caregiver->>API: Authenticate assigned scope
  API-->>Caregiver: Approved catalog, reasons, audit, choice help drafts
  Caregiver->>API: Correction/reset/disable + expected revision
  API->>SQLite: Validate role/scope/revision, persist encrypted change + actor audit
  API-->>Caregiver: Updated history
  Note over API,SQLite: No caregiver selection confirmation or automatic draft sending
```

```mermaid
stateDiagram-v2
  [*] --> pending
  pending --> review: select for review
  review --> pending: go back
  review --> selected: explicit valid confirmation
  pending --> pending: repeat / explain / simplify / alternatives / reject one
  pending --> rejected: reject both
  pending --> cancelled: cancel
  review --> cancelled: cancel
  pending --> expired: deadline
  review --> expired: deadline
```

Expired is a computed validity condition, not an automatic database mutation. Cancel remains available after expiry. Confirmation retries with the original reviewed version return the committed result without another learning/audit event. Legacy `/select` is retained as an **explicit confirmation endpoint** for existing API callers. New dashboard sessions request `review_required:true`, so `/select` or first/second commands stage a review rather than commit. `/select` additionally accepts `review_only:true` for explicit staging. Learning is only from terminal confirmed selection plus optional like/dislike feedback, never from review, cancellation, alternatives, AI guesses or abandonment.

### API closure changes

Existing paths remain under `/api/intelligence`. New action names: `confirm`, `back`, `reject_first`, `reject_second`, `simpler`. Review confirmation example: start `{choice_id:"<approved-id>",review_required:true}`; stage `/choices/{id}/select` with `{version:1,option:0,feedback:"like",review_only:true}`; then `/choices/{id}/actions` with `{version:2,action:"confirm"}`. Use returned versions rather than assuming these illustrative numbers. Both review and confirmation revalidate source approval, expiry, preferences and context in the transaction.

`GET /choice-management` is assigned-caregiver only: recent recommendation explanations, only choice-template assistance drafts/requests (not unrelated personal drafts), and minimal relevant audit events. `GET/POST /choice-preferences` now support the same assigned caregiver for correction/reset/disable; enabling personalization remains patient-only. `GET /choice-history` permits the assigned caregiver to inspect the same scoped terminal history. Preference mutations accept `expected_revision` (including explicit null for a first revision). New UIs send it to reject stale/reset-racing updates. Legacy clients omitting it retain serialized last-write behavior; they should upgrade before multi-editor use. No API key, raw prompt or transcript is stored in these audit records.

New/extended files: `choice_support.py`, `intelligence.py`, `memory.py` (optional SQL limit), `web/index.html`, `web/intelligence.js`, `web/style.css` (mobile history wrapping), `tests/test_choice_closure.py`, `tests/benchmark_choice_scale.py`, this README and architecture plan. Existing Groq/speech/guidance/memory infrastructure is preserved rather than duplicated. Scoring remains approved priority + 2 per context match + bounded voluntary preference adjustment, with stable index ties and duplicate display labels removed. Reason codes distinguish explicit request, approved routine and patient-reported environmental matches rather than attributing all context to the patient. Full sorting is retained because interactive alternatives need the ranked pool: filtering O(N), sorting O(N log N), session storage O(N). Reconstructing learned weights from H retained sessions may require O(HN) decoding; this, serialization and SQLite write serialization dominate large-catalog concurrent results. It is not an O(1)-space top-two-only algorithm.

### Scale benchmark (actual synthetic run)

Environment: Python 3.14.2, Windows 11 build 26200, Intel64 Family 6 Model 186 Stepping 3 (GenuineIntel), encrypted temporary SQLite, in-process FastAPI TestClient. Per size: one catalog with deterministic allowed/availability exclusions, two warmups, 12 sequential recommendations, then eight requests at concurrency four. Core deterministic request includes authorization, SQL, decryption/context, ranking, encryption/audit/commit and response serialization. External LLM disabled: live LLM latency **not measured**. Other local work was running; conditions are not directly comparable to the prior 50-request 63.486 ms mean / 84.829 ms p95 run. Small samples mean nearest-rank p95 and p99 equal the maximum; these are not production SLOs.

| Candidates | Mean ms | Median ms | p95 ms | p99 ms | Concurrent mean ms | Concurrent p95/p99 ms | Errors / requests |
| --- | --- | --- | --- | --- | --- | --- | --- |
| 20 | 101.184 | 98.457 | 131.986 | 131.986 | 379.416 | 404.634 | 0 / 20 |
| 100 | 151.083 | 124.908 | 401.115 | 401.115 | 1075.074 | 1570.560 | 0 / 20 |
| 500 | 255.418 | 211.895 | 537.562 | 537.562 | 1253.789 | 1383.238 | 0 / 20 |
| 1000 | 330.169 | 314.436 | 520.451 | 520.451 | 2739.867 | 3547.882 | 0 / 20 |

| Candidates | Source/context mean ms | Candidate filter mean ms | Ranking mean ms | Source lookup SQL mean ms |
| --- | --- | --- | --- | --- |
| 20 | 12.680 | 0.228 | 0.031 | 3.081 |
| 100 | 41.533 | 1.464 | 0.225 | 3.600 |
| 500 | 100.053 | 12.162 | 1.176 | 5.370 |
| 1000 | 168.625 | 11.004 | 1.352 | 8.986 |

Stage timers overlap: source lookup SQL measures instrumented definition/session SELECT lookups, not all SQLite queries or commits; source/context includes decryption and learned-weight reads. Do not add overlapping timings. The benchmark script prints stage median/p95/p99 and parallel distributions too. No deterministic failures or fallbacks occurred (0/80 total measured requests; zero model requests). Model-failure fallback is covered separately by simulated tests, not a fabricated live error rate. Reproduce with `python tests/benchmark_choice_scale.py` in the configured environment.

### Remaining external verification and manual checklist

Browser checks on the fresh `http://127.0.0.1:8016/` demo verified caregiver creation/correction/history, two-card presentation, review before commit, go-back, rejecting one option, keyboard confirmation, no horizontal overflow at 390px, an aborted recommendation request with honest recovery, and cancelling an unconfirmed review. Example data are fictional; demo data resets on server restart. Existing preview processes were not deliberately stopped. A configuration-only probe returned `groq_configured:false` without exposing any secret: a missing Groq key is the specific blocker for live provider verification, not a failed or fabricated live inference result.

| Closure gate | Evidence / status |
| --- | --- |
| Architecture/repository audit | Coverage matrix and traced sequence above; passed |
| Patient dashboard | Real browser review/back/reject/confirm/cancel/error-recovery flows passed |
| Caregiver dashboard | Real browser catalog/correction/history and API role/scope tests passed |
| API/database contracts | Schema 6, encrypted transactions and compatibility tests passed |
| Context recommendations | Scoped/context-stale/source tests passed |
| Explainable ranking | Reason provenance and score sum tests passed |
| Adaptive assistance | Repeat/explain/simplify/reject/help actions connected; device acceptance remains separate |
| Consent learning | Review/cancel do not learn; confirmed optional feedback tests passed |
| Authorization | Existing credential lifecycle/isolation + assigned-caregiver closure tests passed |
| Voice/accessibility | Adapter/keyboard/mobile checks passed; physical microphone, audibility and screen-reader user acceptance unverified |
| LLM fallback | Simulated unavailable/invalid output tests passed; live provider blocked by missing configuration |
| Concurrency/rollback | Confirm once, stale reset/source and rollback tests passed |
| Full regressions | 60 passed, zero failed/skipped |
| Browser E2E | Caregiver catalog → patient review/confirm → caregiver history verified |
| Performance | Actual 20–1000-candidate and concurrency-four synthetic measurements above |
| Documentation/demo | Updated architecture, APIs, state machine, limitations and runnable preview; production certification not claimed |

- Real microphone: in a supported browser on localhost/HTTPS, grant permission, dictate “select first option”, verify only the reviewed command field changes, send it, verify the review screen, then explicitly confirm. Repeat with permission denied, Stop listening, late results, unknown phrases, unsupported browser and logout. These device tests remain unverified here; no microphone recording was supplied.
- Audio: read approved choices, stop, change/revoke the source and verify stale audio cannot start. Verify no choice is selected by playback. Actual audibility and screen-reader/mobile user acceptance remain unverified.
- Groq: existing configured adapter uses bounded JSON output, a 15-second timeout and no retries; disabled/unreachable/malformed/invalid output falls back. The model cannot return candidates or execute tools. Live inference was not established; do not claim a real provider test. Use only synthetic minimal text and existing legitimate credentials when performing a manual live probe; never paste keys into logs or screenshots.
- Network/expiry: abort a recommendation request and verify an honest error, recover, select for review, cancel without learning, allow another session to expire, and verify no confirmation succeeds. If confirmation acknowledgement is lost, retry the same reviewed version instead of inventing a success state.
- Production remains unverified: no rate-limit/deployment hardening, private media service, materialized preference aggregation, production load or clinical effectiveness evidence. Optional weather is absent and never blocks a choice; patient-reported environment is labelled as such. No medical/cognitive scoring or autonomous external action.

Closure is an integrated **prototype implementation**, not production certification. Required code/security/regression gates are covered; device/live-provider acceptance gates remain explicitly unverified. Recommended next work is real-device/accessibility evaluation and preference-history performance hardening before separately authorizing another module. Do not start payments automatically.

## Latest milestone: completed Smart Choice Simplifier extension

The latest supplied prompt supersedes the earlier stop-at-04A scope only for completing Smart Choice Simplifier. The Digital Payment Companion remains out of scope. This extends the existing choice/communication and context modules; it does not recreate them.

### Repository audit

Actual pre-edit baseline: **43 tests passed** on the configured Python 3.14.2 environment. FastAPI, SQLite schema 6, Fernet encryption, scoped patient/caregiver credentials and assignments, token expiry/revocation/rotation, approved memories, relationship retrieval, audited versions, reminders/feedback, persistent guidance, source validation, stale/concurrent confirmation protection and communication drafts/inbox are implemented. The frontend is plain HTML/CSS/JavaScript; no React rewrite is needed. Existing optional integrations are Groq, lexical or FastEmbed/Qdrant retrieval, YOLO/FaceNet and browser speech. Tests use fictional records and fake model responses; optional packages/live weights are not installed or verified by these tests.

Before this extension, choice support was partial: up to three ranked choices and one selection endpoint, with no short-lived interaction lifecycle or preference reset UI. This slice adds those missing flows. Missing/future work includes payment/OCR, verified live weather, external message delivery, calibrated vision, multilingual offline speech and production deployment controls. Technical debt includes large orchestration/UI modules, deprecated HTTPX test-client usage, no request rate limiting, no pagination for growing context/history, public static picture deployment rather than scoped private media, and no real-device accessibility/user acceptance. Older GAP_ANALYSIS.md is historical, not a current completion checklist.

### Architecture and database

`patient request → existing authorization → context + approved candidate filtering → deterministic ranking → encrypted two-choice session → explicit versioned selection/action → optional consented preference feedback`.

`choice_support.py` owns the extended lifecycle and preference policy while reusing `Intelligence` storage/audit primitives. `ContextRepository.collect` now optionally uses the caller's transaction. Recommendations and selections read current context, definitions and preferences inside the same `BEGIN IMMEDIATE` transaction as their state change, preventing a concurrent write between context validation and selection. No new service, dependency, table or migration: schema remains **6**. Existing encrypted `choice`, `choice_run`, and `message` records are reused; additive `choice_preference_event` records hold consent/reset/correction history. Definition version history and retention remain intact. Older definitions default to general category, available options and no image. Legacy pending runs without expiry/context metadata require fresh recommendations, not destructive migration.

### Behavior and consent

Supported categories: general, clothing, entertainment, activity, food and communication. The caregiver supplies all options, restrictions, availability, priority, explanation, optional approved simple label and picture. A category is organizational, not a claim that the app validates food or medical suitability. Allowed **and** available options only are ranked. Score = approved priority + two per matching context tag + bounded [-5,5] voluntary preference weight; ties use definition order. Context tags come from the patient's words/reported environment and authorized active-routine titles. Current UTC date/time, scoped approved facts and routines are collected through the existing context repository, not inferred weather. Facts are an authorized inventory, not unverified semantic claims.

Two choices are shown by default. Zero and one candidate have explicit messages and never create fictional alternatives. Patients can select first/second, rotate alternatives, repeat, explain, reject, cancel or ask caregiver. A session expires after five minutes; alternatives/repeat do not extend expiry. Definitions, context and preference changes invalidate selection. Every interactive action requires the displayed session version. The legacy selection endpoint accepts an omitted version only for an untouched version-1 session; later displays require a version. Duplicate/concurrent submissions for a run produce one selection and a 409 for stale retries. Selection records a decision; it does not buy, cook, send or otherwise act for the patient.

Only explicit like/dislike feedback contributes learning; selection without feedback does not. This explicit-feedback behavior is preserved for backward compatibility. The personalization setting defaults enabled for voluntarily supplied feedback, not passive observation. Patients can disable weights, reset prior learning, make manual bounded corrections for allowed options, and inspect preference/selection history. Disablement prevents new sessions' feedback from later being used for learning even if reenabled. Reset stops applying earlier feedback/corrections; it does not silently delete history. A definition edit isolates old weights by version. No medical capacity, decline or independence scores are inferred.

Ask caregiver creates exactly one **unsent draft** per choice session using the selected currently approved contact. The patient must still review and explicitly confirm it through the existing five-minute message flow. No automatic contact selection, external message delivery or emergency call is implied.

### Language, pictures, voice and UI

Optional `use_llm` reuses the existing structured Groq adapter to classify the entered context text. Returned text must preserve the request verbatim and intent must be supported; missing configuration, model failure or invalid output falls back to deterministic ranking. The model never supplies candidates, ranking weights, restrictions or actions. Display simplification uses the caregiver's approved `simple_label`, otherwise the original label, not unconstrained model rewriting. Live provider quality has not been validated.

The existing interface adds high-contrast large choice cards, optional installed approved pictures with alt text, repeat/explain/alternative/cancel controls, preference history/reset/correction controls, and reviewed voice commands. Read-aloud revalidates the pending session before reading approved labels/reasons. Stop audio never selects anything. Speech only fills a command field; unsupported browsers retain typed controls. Dictation phrases: select first option, select second option, show another option, repeat options, explain recommendation, reject both options, cancel choices, ask caregiver.

Caregiver option editor columns now are `label | reason | context tags | priority | allowed yes/no | available yes/no | simple label | picture path | alt text`. Pictures must already exist at allowlisted `/assets/pictures/name.png`, `.jpg` or `.webp` paths. Public static pictures must be non-sensitive; use new filenames and reapproval to replace them. No private-media hosting or picture-generation claim is made.

### API additions and changes

All routes retain the `/api/intelligence` prefix and existing role/scope checks.

| Route | Contract |
| --- | --- |
| `POST /choice`, `PUT /choice/{id}` | Caregiver. Optional category; 0–20 options, including additive available/simple_label/image/image_alt fields. Existing flags and provenance preserved. |
| `POST /recommend` | Patient: `{choice_id,context?,environment?,use_llm?}`. Returns exactly up to two eligible options, context summary, version, five-minute expires_at, source/version and model/fallback status. |
| `GET /choices/{run_id}` | Patient. Fresh authorized view or 404/409; no raw hidden candidate pool. |
| `POST /choices/{run_id}/select` | Patient: `{version,option:index or null,feedback:"like" or "dislike" or null}`. Index is an API identifier, not display order; null rejects. |
| `POST /choices/{run_id}/actions` | Patient: `{version,action:"first|second|another|repeat|explain|reject|cancel|caregiver",contact_id?}` or `{version,utterance,contact_id?}`; exactly one action/utterance. Caregiver action needs an approved contact. |
| `GET /choice-preferences` | Patient: enabled/reset/revision and scoped preference event history. |
| `POST /choice-preferences` | Patient: `{action:"consent",enabled:false}`, `{action:"reset"}`, or `{action:"set",choice_id,option,weight:-5..5}`. |
| `GET /choice-history` | Patient: scoped terminal selection/rejection/cancellation history with version and consent metadata. |

Cancel remains available after expiry or source changes, but not after terminal selection. No step progression occurs through these endpoints. Audit payloads contain IDs/actions only, not raw context, patient words or candidate labels. Example: create an approved clothing definition, request `{choice_id:"<id>",context:"indoors"}`, then select `{version:1,option:0,feedback:null}` or cancel `{version:1,action:"cancel"}`. Use the returned current version after alternatives/repeat.

### Verification and demo

Actual run: **52 passed, 0 failed, 0 skipped** in 30.085 seconds (43 preserved baseline cases plus nine new choice tests). JavaScript syntax/voice checks and editor diagnostics passed. Browser verification passed for caregiver choice/contact creation, exactly two cards, rotating alternatives, repeat/explain, cancellation, unsent help drafts, disabling/resetting preferences and history, reviewed typed voice-command routing, model-unavailable fallback, and rejection. Real microphone recognition, audible output, live Groq quality, accessibility and clinical/user acceptance remain unverified.

Measured deterministic recommendation benchmark: **63.486 ms average**, **62.530 ms median**, **84.829 ms p95** (nearest rank), **124.773 ms maximum**. Dataset: one approved 20-candidate choice set and two demo memories; five warmups, 50 persisted recommendations. Environment: Python 3.14.2, Windows 11 build 26200, Intel64 Family 6 Model 186 Stepping 3 (GenuineIntel), local temporary encrypted SQLite, in-process FastAPI TestClient. Timing includes authorization, context collection, filtering/ranking, encryption, audit writes and serialization; no external provider or network latency. This is a synthetic local measurement, not production throughput.

Files added: [choice_support.py](choice_support.py), [choice tests](tests/test_choices.py), [choice benchmark](tests/benchmark_choices.py). Files extended: [intelligence.py](intelligence.py), [context_engine.py](context_engine.py), [interface](web/index.html), [choice UI](web/intelligence.js), [voice routing](web/app.js), [styles](web/style.css), [voice tests](tests/test_voice.cjs), this README and [architecture plan](ARCHITECTURE_PLAN.md). No database migration file is needed. The original read-only attachment is unchanged.

The added `tests/test_choices.py` covers categories, filtering, zero/single candidates, alternatives/repeat/explain/voice, stale/expired/context-changed actions, cancellation, concurrent duplicate selection, consent disable/reset/correction/history, unsent caregiver drafts, invalid/unavailable model fallback, scope/roles, encrypted restart and schema preservation. Existing regressions remain unchanged apart from added reviewed-choice voice adapter assertions. `tests/benchmark_choices.py` measures 20 fictional candidates, five warmups and 50 deterministic in-process API recommendations, with no network/model latency. Demo: `http://127.0.0.1:8015/` (fictional demo tokens `demo-patient` / `demo-caregiver`; data resets on server restart). No production or clinical acceptance claim is made.

## Phase 04A: Context Collection Engine

### Repository inspection and reuse

The current repository is a FastAPI/SQLite modular monolith, not the proposed React/FAISS/Ollama stack in the pasted roadmap. Before edits, the actual suite passed **36 tests**, comprising the original 31 regressions plus five previously added decision/communication cases. Schema 6, encrypted/versioned scoped records, authentication and token lifecycle, memory approval/source gates, optional simulated multimodal paths, persistent guidance, rollback and concurrent/stale confirmation protections are present and tested. No completed module was rebuilt. Optional vision/model tests do not prove hardware accuracy or live provider quality. The supplied attachment was read only and was not edited.

### Architecture and implementation

`authorize → ContextService → ContextRepository → single SQLite read snapshot → existing Guidance views + approved records/reminders + minimal event summaries → typed ContextSnapshot`.

New `context_engine.py` defines the Pydantic snapshot/validation models, repository, service, source filtering, snapshot freshness and API router. `app.py` registers it through the existing authorization dependency. New `tests/test_context.py` exercises API security, missing context, interruption/restart, concurrent confirmations, source revocation/expiry, preference changes, reminder source gates, sanitized database failure and tampered/expired/cross-scope snapshot tokens. `tests/benchmark_context.py` is a reproducible synthetic benchmark. This README and the architecture plan document the slice. No frontend change, new dependency, external request, new table or schema migration is needed; existing encrypted data, credentials, assignments, versions and schema 6 are preserved.

Collection reads UTC server time, authorized active/paused sessions, last confirmed/current steps, saved explicit preferences, approved personal memories, currently valid pending reminders, and up to 20 allowlisted patient action/time summaries from the last 24 hours. It does not return raw transcripts, contact/message content, embeddings, caregiver-only pending facts, credentials or audit targets. Face-linked memories require a current consented profile. Expired or revoked activity definitions suppress their instructions. Unavailable sessions expose only IDs/version/status/reason, not old titles or instruction text. No active task is guessed when multiple are active; callers select a session. Completed/dismissed tasks are not automatically resumed.

All source reads share a SQLite snapshot. A concurrent update may commit after collection; that is why any downstream use must revalidate freshness and still use the existing action API's version, authorization and confirmation gates. Collection does not advance sessions, create reminders, change preferences or generate suggestions. Minimal `context_read`, `context_validated` and `context_stale` audit events contain no context payload or snapshot token. Request/latency counters retain the existing instrumentation behavior.

### API examples

Both patient and assigned caregiver use existing scoped bearer authorization. Context always uses patient-visible source gates, including for caregiver callers.

```http
GET /api/context
Authorization: Bearer <existing-token>
```

Optional query parameters: `session_id=<id>&expected_version=1`. A missing foreign session returns 404; a changed version returns 409; an expected version without a session returns 422. No session and multiple active tasks returns `selection_required:true` with `active_task:null`.

Example response shape (illustrative values, not a benchmark):

```json
{
  "account_scope": "demo",
  "current_time_utc": "2026-12-17T10:00:00+00:00",
  "generated_at": 1797501600,
  "valid_until": 1797501660,
  "snapshot_token": "<opaque-encrypted-token>",
  "selected_session_id": null,
  "selection_required": false,
  "active_task": null,
  "active_tasks": [],
  "paused_tasks": [],
  "unavailable_sessions": [],
  "preferences": {"level":"standard","large_text":false},
  "approved_information": [],
  "scheduled_activities": [],
  "recent_interactions": [],
  "limitations": ["Actual responses include explicit source and selection limitations."]
}
```

```http
POST /api/context/validate
Authorization: Bearer <existing-token>
Content-Type: application/json

{"snapshot_token":"<token-from-GET>"}
```

Success: `{"valid":true,"valid_until":1797501660,"action_authorized":false}`. Encrypted snapshot tokens expire after 60 seconds and are scoped to the patient and selected session. Revalidation recomputes a canonical digest of the authorized context. Source/session/preference/schedule/recent-action changes invalidate the digest. Tampered, cross-scope, expired or changed context returns 409. A now-missing selected session can return 404. Invalid credentials return 401 before collection/validation. Database/decryption failures in collection return a sanitized 503. Tokens and context are never persisted or included in audit logs. Context audit events themselves do not invalidate snapshots.

### Verification, performance and Phase 04B readiness

Actual verification on 2026-12-17: **43 passed, 0 failed, 0 skipped**, full suite in 29.695 seconds (36 existing cases plus seven context cases). JavaScript syntax and reviewed voice-adapter checks passed; editor diagnostics reported no errors. The existing HTTPX/Starlette test-client deprecation warning remains; no dependency migration was made in this slice.

Standalone benchmark: Python 3.14.2, Windows 11 build 26200, Intel64 Family 6 Model 186 Stepping 3 (GenuineIntel), local encrypted temporary SQLite, in-process FastAPI TestClient. With the dataset below: average **46.298 ms**, median **45.165 ms**, p95 nearest-rank **60.266 ms**, maximum **68.865 ms**. These are one local synthetic run, not production throughput or model accuracy. A separate earlier run concurrent with regression testing averaged 69.618 ms; it is not the standalone baseline. Restart any already-running non-reload server to load the new context routes.

Run `python -m unittest discover -s tests -v`, the existing JavaScript syntax/voice checks, and `python tests/benchmark_context.py` from the project directory using its configured environment. The benchmark seeds 20 fictional approved memories plus two demo memories and 10 two-step active sessions, then performs five warmups and 50 in-process API reads, including authorization, decryption, audit writes and response serialization. No model inference or network latency is measured.

Phase 04B can consume this typed context and validation contract, but has not been implemented here. Next work must define deterministic intent rules and ambiguity tests, preserve action-specific confirmation/version checks, and avoid treating context validation as permission to act. Limitations: no preferred-language/timezone inference, semantic relevance ranking, raw conversation history, scheduled recurrence, automatic resumption or clinical capacity scoring. Approved information is a scoped inventory; larger data volumes need pagination/selection benchmarks. No production throughput, browser accessibility or model-accuracy claim is made. Stop at verified Phase 04A.

## Phase 04: Personal Decision and Communication Intelligence

Phase 03 and schema **6** are preserved; no new dependencies or services. The current scope supersedes older phase assignments in the architecture reference.

### Choices

In **Choices and communication**, caregivers create/edit/revoke approved, visible, active choice sets and contacts. Options have approved explanations, context tags, priority (0–10) and an allowed constraint. Ranking = priority + 2 per matching explicit context word + voluntary feedback adjustment bounded to [-5,5]. Tags match case-insensitively; weather and context are not inferred or fetched. Disallowed options never participate. At most three are offered; fewer than two is explicitly reported. Nothing is selected automatically. Patients select one option, optionally like/dislike it, or reject all. Feedback only ranks eligible options in that definition version; it cannot modify caregiver constraints. Changed definitions invalidate outstanding selections. Selection records a decision, not an executed action.

### Communication

Contacts route only to **the same account's in-app caregiver inbox**. Names do not establish separate inbox permissions or verify identity. Type or dictate into a reviewable field, create a draft, inspect the full text, recipient, channel and five-minute deadline, then explicitly confirm or cancel. Edit the input and create a new draft to change wording; cancel unwanted drafts. Confirmation rechecks contact approval/version and expiry atomically. Concurrent/retried confirmation delivers a given draft at most once. Separate drafts represent separate messages. Inbox refresh is manual; no external delivery integration is implemented.

Local drafting preserves patient words. Optional structured drafting explicitly sends the words to Groq using existing `GROQ_API_KEY` / `GROQ_MODEL`. The returned JSON must contain exactly `intent` (`request`, `update`, `message`) and `spans` (one string preserving all patient words). Paraphrases, omissions, invented text and unsupported output fail closed. The model cannot choose recipients or send. Missing configuration returns 503; network/model/validation failure returns 502; local drafting remains available. This conservative extractive contract supports intent extraction, not general-purpose generative rewriting. Live provider behavior has not been validated.

### Information presentation

Caregivers convert complex information into approved ordered main/simple/help variants using the existing activity editor. Patients see one instruction, select larger text and assistance level, listen/stop, request help and explicitly confirm progression. Saved larger text is patient-scoped; omitting it on preference updates preserves it. Audio refreshes current authorization/state before speaking. Typed presentation remains available without speech support. Browser speech services may process audio remotely according to browser configuration.

Activity steps additionally accept `image` and `image_alt`. Deploy non-sensitive PNG/JPG/WebP files under `web/pictures/`, then enter `/assets/pictures/name.png` and alternative text in the editor's fourth/fifth pipe-separated columns. The backend requires an installed allowlisted local file and alt text. No pictures ship by default. This directory is public static content: do not put private images there. Use a new filename and reapprove the activity to replace a picture; do not overwrite approved files in place. Approval covers the picture and instruction. No arbitrary-document OCR or unapproved model simplification is implied.

### API contracts

Prefix `/api/intelligence`; all routes reuse existing bearer authorization and patient scope.

| Route | Contract |
| --- | --- |
| `GET /catalog` | Both roles; `{choice:[],contact:[]}`. Patient receives only approved/visible/active/unexpired definitions. |
| `POST /choice`, `PUT /choice/{id}` | Caregiver: `{title,source,approved,visible,active,options:[{label,reason,contexts:[],priority,allowed}]}`. 2–20 option definitions. |
| `POST /contact`, `PUT /contact/{id}` | Caregiver: `{name,source,approved,visible,active,channel:"caregiver_inbox"}`. |
| `POST /recommend` | Patient: `{choice_id,context}` → persisted options, reasons, scores, exact source version. |
| `POST /choices/{run_id}/select` | Patient: `{option:index or null,feedback:"like" or "dislike" or null}`. Null rejects all; stale/unsupported selections fail. |
| `POST /drafts` | Patient: `{contact_id,text,use_llm:false}` → immutable draft snapshot, version, recipient and expiry. |
| `POST /messages/{id}/actions` | Patient: `{version,action:"confirm" or "cancel"}`. Only explicit unexpired confirmation enters inbox. |
| `GET /messages` | Patient sees own draft/status records; caregiver sees confirmed inbox entries only. |

New operational records reuse encrypted scoped storage and retention purge. Audit events contain IDs/actions, not message text or context. Historical sent entries remain in the scoped inbox after contact revocation until retention purge; they cannot authorize new sends. No database migration is required. Existing guidance adds image/presentation metadata; `PUT /api/assistance-preference` additionally accepts optional `large_text`.

Verification: unittest discovery, `node --check web/app.js`, `node --check web/intelligence.js`, and `node tests/test_voice.cjs`. New fictional acceptance tests cover ranking/constraints/feedback/staleness, send concurrency/idempotency/cancellation/expiry, role/scope/revocation, encrypted restart recovery, invalid structured output and approved guidance presentation. Deterministic tests do not establish real microphone, model, device, accessibility, usability or clinical acceptance.

## Phase 03: guided assistance foundation

Schema **6** adds encrypted `activity_sessions` and `assistance_preferences`. Caregiver definitions reuse the existing encrypted/versioned `records` table with kind `activity`; existing reminders, feedback and suggestions are preserved. Back up the database/key before upgrading. There are no new dependencies or services. Schema-5 records and credentials are preserved; schema checks reject opening a newer database with an older application.

Caregivers author ordered steps, including optional approved `simple` and `help` variants, with explicit approval, visibility and active flags. The UI supports create/edit/revoke through those flags. Patients choose `concise`, `standard` (default), or `guided`. Concise uses the approved simpler variant, guided uses the approved help variant, and either falls back to the approved main text when absent. Help/simpler actions change presentation for the current step only; confirmation clears the temporary override. No interaction scoring, diagnosis, inferred capacity, automatic persistent-setting changes, or LLM is involved.

### Guidance API

| Route | Contract |
| --- | --- |
| `GET /api/activities` | Own scoped definitions; patient sees only approved/visible/active/unexpired records. |
| `POST /api/activities` | Caregiver: `{title,source,steps:[{text,simple?,help?}],approved,visible,active}`. 1–30 steps, up to 500 characters per variant. Returns definition ID/version. |
| `PUT /api/activities/{id}` | Caregiver edits or revokes own definition; old encrypted versions remain in existing history storage. |
| `GET` / `PUT /api/assistance-preference` | Patient-only; PUT body `{level:"concise"|"standard"|"guided"}` persists explicit preference. |
| `GET /api/activity-sessions` | Patient-only saved progress and current authorized instruction/provenance. Polling never advances progress. |
| `POST /api/activity-sessions` | Patient: `{activity_id}`. Starts at zero confirmed steps or returns the existing unfinished session. |
| `POST /api/activity-sessions/{id}/actions` | Patient: `{version,action}` or `{version,utterance}`; never both. Returns updated session, current approved instruction, definition source/version, confirmed count and presentation reason. |

Actions: `confirm`, `help`, `repeat`, `simpler`, `pause`, `resume`, `complete`, `restart`, `dismiss`. Exact spoken phrases (case/whitespace normalized): **confirm step**, **help**, **repeat**, **simpler explanation**, **pause activity**, **resume activity**, **complete activity**, **restart activity**, **dismiss activity**. Other utterances return 422 without state changes. No free-form transcript is retained. Speech goes into the command field only when the patient selects command mode; the patient reviews and sends it. The backend authorizes every action, not the browser or an LLM.

Only `confirm` advances by one step. Completion requires every step confirmed; pause preserves progress and hides the active instruction until explicit resume. Restart explicitly resets progress. Help and repeat cannot advance. Atomic SQLite transactions plus mandatory expected session versions prevent duplicate/stale confirmations. Interrupted sessions persist in normal mode; after reopening, select saved progress and resume if paused. No timeout auto-completes a step. If a definition expires/is hidden/revoked, sessions return no instructions; if its version changes, explicit restart is required before further progress. Source provenance names the exact current approved definition/version. Audit events contain IDs/actions/outcomes, not step text or voice transcripts.

The existing reminders/feedback/suggestions remain available alongside activities, using the same encryption, scope and audit infrastructure. Activities do not silently create reminders, change memories, or infer future needs. Demo mode is intentionally temporary; restart persistence requires normal mode and the same database/key.

Fictional API example: create an approved book-sorting definition, start it, send `{version:1,utterance:"help"}` to display the caregiver's help variant without changing `confirmed_steps`, then send `{version:2,action:"confirm"}` to advance exactly once. A repeated request with version 2 returns 409.

Guided-assistance evaluation limits: deterministic API and voice-adapter tests do not establish usability, comprehension, real microphone behavior, clinical suitability or safe real-world task selection. Caregivers must supply appropriate instructions; there is no safety-sensitive instruction generator. Real-device, accessibility and user evaluation remain required. Phase 04 has not started.

## Phase 03: persistent in-app assistance

Schema **5** adds `reminders` and `item_feedback`, keyed by patient and record/target ID. The existing Fernet key encrypts reminder titles, dates, statuses, and feedback payloads. Startup upgrades schema 4 additively and preserves existing records, credentials, assignments, and version history. Back up SQLite and the separately held key before upgrading; older application versions must not open schema 5.

Caregivers create and edit reminders. Patients and their assigned caregiver can complete available reminders; only caregivers cancel, edit or delete. Completion/cancellation is serialized with `BEGIN IMMEDIATE`; repeated completion is idempotent and emits one completion event. No reminder scheduler, push, email, audio alarm, or external delivery service is implemented. Signed-in users see the same stable in-app list, refreshed every 30 seconds or manually. Polling is read-only and does not create a delivery or duplicate record. Pending overdue items survive restart and are not removed by the memory-retention purge. Demo mode still uses temporary data that resets at startup; use persistent mode to test real restart recovery.

### API contracts

| Method and route | Request / response |
| --- | --- |
| `POST /api/reminders` | Caregiver JSON: `title`, timezone-aware ISO `due_at`, optional `expires_at`, `approved`, `visible`, `active`, optional authorized `source_memory_id`. Returns encrypted-at-rest item metadata and content, with `id`, `status`, `creator`, `version`, `created`, `updated`, `due_timestamp`. |
| `GET /api/reminders` | `{reminders:[...]}` with computed `overdue`. Caregiver sees own scope's management records; patient sees only approved, visible, active, unexpired items with valid linked sources. |
| `PUT /api/reminders/{id}` | Caregiver replaces editable fields on a pending reminder; increments version. Naive datetimes are rejected; offsets are preserved. |
| `POST /api/reminders/{id}/complete` | Patient or caregiver; no body. Returns completed item. |
| `POST /api/reminders/{id}/cancel` | Caregiver; no body. Returns cancelled item. |
| `DELETE /api/reminders/{id}` | Caregiver; removes item and associated feedback; returns 204. |
| `GET /api/suggestions` | `{suggestions:[...]}` with stable ID, reminder ID/version, title, plain-language reason and supporting source IDs. Only current authorized pending reminders due within 24 hours or overdue qualify. |
| `POST /api/feedback` | `{reminder_id,version,kind:"reminder" or "suggestion",value:"helpful" or "not_helpful" or "incorrect" or "dismissed"}`. Dismissal applies only to suggestions. Returns persisted actor, timestamp and target reference. |
| `GET /api/feedback` | Caregiver-only scoped review. Caregiver can correct a pending reminder through the existing edit route. |

Example creation: `{"title":"Fictional library visit","due_at":"2026-12-12T10:00:00+05:30","approved":true,"visible":true}`. The UI converts device-local date/time to an offset-aware UTC instant and displays dates in the viewer's device timezone. No location or timezone is inferred from personal information.

Suggestions are optional rule-based views, not clinical guidance or predictions. Each is grounded in an approved reminder and, when linked, a currently authorized memory. Hidden, unapproved, expired, inactive or deleted source memories suppress patient access and suggestions. Feedback never changes approved memory content. One vote per role/item version is upserted, so the caller can correct their vote; edits create a new target version. A dismissed suggestion stays dismissed for that role/version. Stale or unauthorized targets are rejected. Feedback does not accept free text. Audit actions store only record IDs, role, outcome and timestamps, not titles or feedback content.

Known limits: no recurrence, snooze, push delivery, or automatic reminder creation; no background notification guarantee while signed out. Operational reminder data is retained until caregiver deletion (not silently expired by the unrelated memory-retention setting). Review a deployment-specific retention policy and evaluate real-device accessibility/user experience before real use. Suggestions may reappear after an edit because they refer to a new version.

## Phase 02 multimodal behavior

Verified against the local schema-4 source and its 18-test Phase 01 regression gate. This downloaded folder has no Git metadata; no commit revision is available.

The existing `POST /api/turn` inputs are unchanged. Memory-backed answers now include `sources` with exact memory IDs, version, caregiver source, account scope, creation and retention expiry. Camera answers add `observations` (generic model labels, not personal facts), `face_status`, and `needs_clarification`. Embeddings, frame bytes, and private profile details are never returned. Visible approved memories and consented profiles are patient-scoped and revalidated after inference before a personal answer is returned. Camera turns never use Groq. Frames and enrollment photos are processed only in memory; DEXTOX does not retain audio.

YOLO object confidence remains 0.45; face detections require 0.95. Face embeddings use normalized cosine similarity >=0.80 and separation >=0.12 from the runner-up. Multiple detected faces are rejected even if only one is high quality. Unmatched/competing/poor-quality faces do not receive a guessed identity. Thresholds are engineering defaults, not calibrated accuracy claims. Real-device tests and consented calibration remain required. Optional model packages/weights are not installed by the base requirements; Pillow is included for image validation. The Python 3.14 test environment validates deterministic fake inference, not compatibility of the optional PyTorch stack.

Browser speech has visible listening/cancel and read-aloud/stop controls; unsupported or declined speech leaves typed input available. Logout and page exit cancel recording, playback and camera tracks. Browser speech recognition may send audio to its browser-provider service; DEXTOX does not add a cloud speech provider. Microphone/camera permissions, screen-reader behavior and mobile-device compatibility still require manual validation.

Run `python -m unittest discover -s tests -v`, `node --check web/app.js`, and `node tests/test_voice.cjs`. Fake models and fictional data verify contracts, privacy gates and cancellation, not real-world recognition accuracy. No database migration is required for Phase 02.

## Phase 01B security notes

### Runtime rotation and operational metrics

`POST /api/token/rotate` requires the current bearer and takes no account/role selector. It returns `{"token":"<new bearer>"}` once. Schema version 4 stores a SHA-256 replacement digest keyed by the existing patient/role assignment; that digest takes precedence over environment bootstrap credentials. Rotation and old-token revocation are atomic. Existing configuration expiry still applies to replacements. Logout revokes a rotated token too.

Bootstrap a patient/role through hashed `DEXTOX_ACCOUNTS` configuration as before. Preserve the database across restarts. For lost-token recovery, stop the application, back up SQLite, replace the environment digest with a fresh independently generated token's digest, and remove only that patient's/role's row from `credentials` using a parameterized administrative SQLite operation. Do not clear `revoked_tokens`: old credentials must remain invalid. Restart and distribute the new bearer securely. There is no unauthenticated recovery endpoint.

Assignment/removal/change events are reconciled from the existing caregiver configuration at startup. There is no runtime assignment API; removing a patient entry removes all access for that space. Credential fingerprints are never included in audit responses.

Request successes/errors, turn counts, total turn latency, and scoped SQLite failures are measured in process since startup with locked counters. `retrieval_latency_ms` is mean complete `/api/turn` request time, including authentication, database access and response handling, not isolated vector search time. Requests without identifiable credentials and unscoped maintenance failures cannot be attributed to a patient and are not exposed in another patient's metrics. Before the first turn, mean latency is `null`. Retained-event counts are limited to the most recent 50 events. Expiry is audited when the startup/hourly purge physically removes a record; retrieval excludes it immediately. Metrics contain no content or tokens.

Persistent account configuration accepts a SHA-256 digest per role, for example `{"patient-one":{"patient":{"sha256":"<64-hex-digest>","expires_at":1798761600},"caregiver":{"sha256":"<different-digest>"}}}`. Generate each 32-byte random bearer token independently and show it to its holder once; store only its digest in `DEXTOX_ACCOUNTS`. Existing plaintext-token configuration still works for migration, but rotate each token to a new random value and replace it with its digest. `POST /api/logout` revokes the presented token by digest in SQLite; it cannot be reused. Back up the encryption key separately from the database. Demo tokens are deliberately fixed and must never be used outside localhost evaluation.

SQLite remains in its default rollback-journal mode. WAL could improve concurrent reads during writes, but this single-process local prototype has short transactions and no measured contention; WAL would introduce sidecar files that must be included in consistent backups. Re-evaluate with concurrent-load measurements before enabling it. Schema version 3 adds encrypted prior record versions; existing encrypted records are preserved. Back up the database before upgrading.

Persistent deployments now reject plaintext token entries by default. For a short migration window, set `DEXTOX_ALLOW_LEGACY_TOKENS=1`; startup emits a warning. Generate fresh high-entropy bearer tokens, compute their SHA-256 digests offline, place only digests in `DEXTOX_ACCOUNTS`, distribute each bearer once, remove the migration flag, and restart. The old values must be removed from configuration and rotated, not merely hashed in place. Revoked tokens remain denied by their stored digest.

`GET /api/metrics` exposes scoped record counts and recent retrieval-event counts. Uninstrumented metrics are returned as `null`, not fabricated. The legacy audit list remains for compatibility; `audit_events` provides event IDs, actor, scope, action, target, time, and outcome without raw prompts or tokens.

The [repository audit and phased plan](GAP_ANALYSIS.md) records implemented features, gaps, and the next development stages.

## Structured relationships (phase 1)

Caregivers can create, update, and delete encrypted relationship facts through `POST /api/relationships`, `PUT /api/relationships/{id}`, and `DELETE /api/relationships/{id}`. Each fact has `subject`, `predicate`, `object`, `source`, `approved`, `visible`, and `active` fields. The caregiver dashboard API includes these facts. A patient can request `GET /api/relationships?subject=Jill`; it returns only active, approved, visible paths of up to two directed hops. A fact's object must match another fact's subject to continue a path. Approved facts also support rule-based conversational relationship queries with provenance.

Dextox is a local assistive prototype for looking up caregiver-approved personal context through text, voice, or a camera scan. It includes a patient companion and a caregiver dashboard.

## Run the demo

Use Python 3.10–3.12. Python 3.11 is recommended for the optional vision stack. Run these commands from this directory.

```bash
python -m venv .venv
source .venv/bin/activate
python -m pip install -r requirements.txt
DEXTOX_DEMO=1 python -m uvicorn app:app --host 127.0.0.1 --port 8000
```

In Windows PowerShell use `.\.venv\Scripts\Activate.ps1` to activate the environment. Set demo mode with `$env:DEXTOX_DEMO = "1"` and then run the same Uvicorn command without the leading environment assignment.

Open [localhost:8000](http://localhost:8000). Use `demo-patient` to ask “Who is Jill?” or “What is my blue mug for?” Try “Repeat that” after an answer. In a separate tab use `demo-caregiver` to approve, edit, hide, or delete a memory and check how the next patient answer changes. Demo data is fictional and resets on restart. Keep demo mode bound to localhost.

## Workflow

1. The caregiver signs in with a scoped token, records a memory and its source, then marks it approved, active, and visible. The caregiver can optionally enroll one consenting face and link a person memory to that profile.
2. The patient signs in with their own token and enters a question, dictates it using browser speech input where supported, or submits a camera frame. The camera preview stays in the browser until the patient selects **Scan scene**.
3. For a camera scan, YOLO proposes object labels. FaceNet compares a single clear face with the current patient’s enrolled profiles. A match must meet both similarity and separation thresholds.
4. Retrieval considers only current, unexpired, active, approved, visible records in that patient’s scope. Linked records also require a valid profile. Subject and alias matches take priority, then the configured search engine ranks other questions. Close matches across different subjects lead to a clarification.
5. The app constructs the answer from approved fields and verifies the selected records again before returning the reply. If enabled and permitted for the record, Groq can choose whether to add an invitation to repeat the answer. The app constrains that choice to two formats. The avatar displays the answer and the patient can read it aloud using browser speech synthesis.
6. An immediate follow-up can reuse the last memory ID, subject to the same access rules. The caregiver can correct, deactivate, or delete a memory and remove an enrolled profile. Removing a profile disables linked memories for the patient.

## Persistent mode

1. Copy `.env.example` to `.env` and uncomment and fill in `DEXTOX_ACCOUNTS` and `DEXTOX_KEY`.
2. Generate each token independently with `python -c "import secrets; print(secrets.token_urlsafe(32))"`. Generate the encryption key with `python -c "from cryptography.fernet import Fernet; print(Fernet.generate_key().decode())"`.
3. Clear `DEXTOX_DEMO` and run `python -m uvicorn app:app --host 127.0.0.1 --port 8000`. Each account-map entry defines an isolated patient space and separate patient and caregiver credentials. Treat tokens like passwords and keep the encryption key separately backed up.
4. Set `DEXTOX_RETENTION_DAYS` to change the default 90-day retention period. Record expiry is based on its last update. Expired records are excluded immediately and removed by the startup and hourly cleanup. Audit events track access and changes without storing prompts or images.

SQLite stores encrypted record fields, face embeddings, and any persisted semantic vectors. Raw camera frames and enrollment photos are processed in memory. The database still contains operational metadata including scope identifiers, timestamps, and audit actions. Use a private data directory. Keep the service local for evaluation. Any shared evaluation requires HTTPS and deployment controls such as rate limits, token rotation, and an encrypted volume.

### Optional integrations

| Feature | Setup | Behavior |
| --- | --- | --- |
| FaceNet and YOLO | Install `requirements-vision.txt` and set `DEXTOX_VISION=1`. Restart. | First inference may need network access to download weights. Set `DEXTOX_YOLO_WEIGHTS` to a local YOLO weights file to control that model. Camera access requires localhost or HTTPS and browser permission. Even a high-scoring match is tentative. |
| FastEmbed and Qdrant | Install `requirements-memory.txt` and set `DEXTOX_MEMORY=qdrant`. Restart. | FastEmbed downloads BGE Small on first setup. The app persists newly saved eligible memory vectors in encrypted SQLite and builds a temporary local Qdrant collection from eligible records at search time. This prototype uses an embedded Qdrant index. Older records are embedded on demand. |
| Groq and Llama | Set `GROQ_API_KEY` and optionally `GROQ_MODEL`. Restart, then enable Groq for each permitted memory. | Opted-in single-record replies can send subject and description to Groq. The server does not send images, embeddings, tokens, or patient questions. If Groq fails or returns an unknown format, the local answer still works. Check model availability for your account. |
| Voice | Open the app in a browser that supports speech recognition or synthesis. | Available controls appear automatically. The browser may use a remote speech service depending on its configuration. Typed input works without speech. |

## Verify

```bash
python -m unittest discover -s tests -v
node --check web/app.js
```

The included GitHub Actions workflow runs these checks on push, pull request, or manual dispatch. The tests use fictional records and a simulated camera model. Calibration of FaceNet confidence, semantic retrieval quality, device latency, browser speech, and accessibility validation with consenting participants remain evaluation tasks. Use the prototype with fictional data until deployment controls and the consent process have been reviewed for the intended setting.

The attached project brief credits the original Masthishq concept to Krishna Koushik Padigala. Dextox is an independent implementation of that brief. [Qdrant showcase](https://qdrant.tech/blog/iit-hack-winners/)
# Authentication stabilization — December 2026

From the project directory in PowerShell, start the loopback-only development server:

```powershell
& .\.venv\Scripts\python.exe dev_server.py --port 8015
```

To provision/recover expired or revoked local development credentials and explicitly display them in a private terminal, stop the server first and run:

```powershell
& .\.venv\Scripts\python.exe dev_server.py --provision-only --show-tokens
# Optional: add --recover to deliberately rotate BOTH role credentials.
```

Then start the server again. Open http://127.0.0.1:8015/ separately for each role and paste its access token. Use a new tab opened independently (not Duplicate tab) for the other role. Sessions use per-tab sessionStorage, survive refresh, and are revalidated by the backend; they are not shared using localStorage. If browser storage is unavailable, refresh requires login again. Sign out revokes the role's bearer globally and clears the local tab. Other tabs using that same bearer are rejected on their next authenticated request. Network-failed logout clears the tab but explicitly reports that server revocation is unverified.

Normal startup and the VS Code task do not print tokens. Only the explicit local --show-tokens command reveals them. Deployment account configuration must contain SHA-256 digests, never plaintext credentials; the legacy plaintext migration switch is no longer accepted. The ignored, ACL-restricted .dev-demo/access.json is a development-only credential handoff file, not the authentication database or a deployment credential store. Keep it private. Existing encrypted records, audit history and schema version 6 are retained.

Auth UI regression check: `node tests/test_auth_ui.cjs`. Run alongside the Python regression suite and existing JavaScript checks.

# Memory/vision integration — December 2026

Schema remains 6. Memory categories now include event, relationship and routine. Patient turns accept optional exact category/source filters, applied before retrieval. The existing approved-memory, consent, tenant-scope, ambiguity and post-inference revalidation gates remain authoritative. Tamil repeat phrases reuse the previous approved memory; there is no invented translation of personal facts.

Caregivers can edit/delete relationships in the dashboard. Face registration offers new enrollment or consented re-registration of an existing scoped profile (PUT /api/profiles/{id}); linked memories keep their profile association. Correct the associated approved memory separately when identity facts change. Deleting a profile removes current and historical embeddings, retains audit metadata and makes linked memories unavailable. Re-registration is not automatic identity correction based on model output.

Very dark/overexposed frames are rejected using a conservative global luminance gate (mean grayscale outside 25–235). This is a heuristic, not calibrated face-quality detection. Matching still uses the existing cosine >=0.80 and separation >=0.12 rules. Camera-backed personal answers explicitly describe recognition as tentative. Multiple-person and poor-lighting responses request a clearer scene instead of guessing.

Patient language selection configures browser recognition and response audio as en-IN or ta-IN. Availability depends on browser/device speech services and installed voices. Typed input always remains available. Ask caregiver prepares words in the existing communication editor; approved recipient selection, drafting and explicit confirmation remain necessary.

Optional dependencies remain in requirements-vision.txt (FaceNet/MTCNN, PyTorch dependency, YOLO/OpenCV) and requirements-memory.txt (FastEmbed BGE-small-en-v1.5, Qdrant). Install these only in an isolated compatible environment after checking their Python/Pillow/PyTorch requirements. With packages and weights provisioned, launch using `dev_server.py --port 8015 --vision --memory qdrant`. Normal startup remains lexical/vision-disabled, explicitly; installing neither stack does not imply either model is operational. Missing native dependencies/weights fail explicitly rather than generating fake identities or semantic results.

Test data: tests/test_memory_integration.py uses labelled fictional memories and 2-dimensional synthetic embedding vectors for contracts only; constant-luminance synthetic images test the lighting gate. Existing multimodal tests use simulated detectors and matching vectors. None constitutes a real-person accuracy dataset. Real FaceNet/YOLO accuracy, semantic-model relevance and physical microphone/camera acceptance remain unverified until models, hardware and consented labelled evaluation data are available. No measured real recognition accuracy is claimed.

# Adaptive object-aware guidance — December 2026

This closure extends the existing activity_sessions encrypted JSON and approved activity records, not a second workflow database. Schema remains 6. Older sessions default to a 24-hour lifetime; new definitions configure 5–10080 minutes. Expired sessions hide instructions and reject progression until explicit restart. Current approval, definition version, patient scope and session version are rechecked within BEGIN IMMEDIATE, including after camera/provider work.

State mapping: approved catalog entries are READY; legacy active sessions are IN_PROGRESS, or AWAITING_CONFIRMATION after object feedback. An explicit assistance flag maps to NEEDS_ASSISTANCE. paused/completed/dismissed/cancelled map to PAUSED/COMPLETED/CANCELLED. EXPIRED is an additional unavailable state. No model causes confirmation, skip, completion or resume. Duplicate/stale confirmations return 409 rather than advancing twice. The legacy confirmed_steps field remains the step cursor for compatibility; manual_confirmations and skipped_steps distinguish confirmation from explicitly skipped optional steps. Context last_confirmed_step excludes skips.

Caregiver step editor format extends the existing pipe format:

`main instruction | approved simpler instruction | approved help | installed picture | picture description | required YOLO labels,comma separated | allow skip yes/no`

Skip defaults to no and requires explicit confirmation in the dashboard. Caregiver preferences are explicit level/large-text configuration, never inferred capacity. Sessions and recent activity audit events are scoped to the assigned caregiver; assistance flags/history do not send external messages. Completion with optional skips is labelled completed_with_skips and is not proof of physical task execution.

The current-step observe endpoint accepts a validated in-memory frame and expected version. The existing YOLO model provides up to 20 object labels/scores; required-label comparisons use scores >=0.60. Missing, wrong, low-confidence, poor-lighting and unavailable-model cases retain manual confirmation/help. Scores are detector signals, not calibrated accuracy or evidence of task completion. Observations expire for presentation after 30 seconds. Frames are never stored. Opt-in live object checks run every three seconds without overlapping requests; step controls, camera-off, pause, assistance, expiry and logout stop the loop. In-flight stale observations cannot overwrite a changed step. Simultaneous live feedback and manual actions can safely return 409 and require refresh.

Optional language assistance uses the existing structured provider contract only to verify an already caregiver-approved simpler variant. Invented/malformed output or provider failure falls back to that approved local variant. This is deliberately not free-form generation of task instructions. It never authorizes state transitions or creates medical/medication/hazardous steps. Caregivers remain responsible for the suitability of authored activities.

Verified fictional demonstration: caregiver creates Phase04 fictional book routine with required book label; patient starts, repeats/simplifies without advancement, pauses/resumes, requests assistance, recovers the request after server restart, then resumes and confirms manually. The caregiver can review the scoped request. Native camera/model and provider acceptance remain separate from simulated adapter tests.

Run `python -m unittest discover -s tests -v`, `node tests/test_voice.cjs`, `node tests/test_auth_ui.cjs`, and `python tests/benchmark_guidance.py`. The benchmark uses synthetic 64x64 PNGs and a deliberately unavailable detector: it measures API/manual-fallback overhead, not YOLO inference. Native YOLO requires the optional vision environment and weights; launch with `dev_server.py --port 8015 --vision` only after provisioning them. No native inference accuracy/latency is claimed on the current vision-disabled development server.

# Current Smart Choice contract — personalized Phase 05 closure

This phase changes choices only; existing payments are preserved, not expanded. The encrypted schema remains 6. New optional candidate fields are preferred time_periods (morning/afternoon/evening/night), required_objects (recent YOLO labels), and activity_id (an approved active/visible activity). Categories additionally support belongings and routine. Existing definitions remain readable with empty/default constraints.

Scoring is deterministic: approved priority (0–10) + two points per explicit/routine/reported-environment context-word match + bounded explicit preference adjustment (-5 to +5) + two points for a preferred time-period match. Stable candidate index breaks ties. Disallowed/unavailable options, unmet required object labels and unavailable linked activities are excluded before ranking. At most two candidates are presented as recommended/alternative; fewer are honestly reported when constraints leave fewer, never fabricated. Object availability uses only current scoped active-task observations <=30 seconds old with detector score >=0.60, never typed object claims. Detector scores are not proof that an object is safe or a task completed. Time uses server UTC plus the device offset supplied in the request; absent offset means unknown, with no time bonus. No weather provider is configured. Reported environment words are not verified weather.

Learning uses only explicit like/dislike feedback on terminal selected records carrying learning consent, never pending reviews, cancelled choices, inferred capacity or passive actions. The dashboard separately reviews and confirms; legacy explicit one-step API selection remains compatible. No-feedback confirmations are temporary decisions: stored in decision history but not learned. New dashboard requests reset feedback to No feedback. Corrections, reset and disablement are transactional; caregivers cannot enable patient personalization. Reset removes earlier influence, not audit/history records. Disabling suppresses preference use; re-enabling is an explicit patient action. The evidence score is abs(likes-dislikes)/(confirmed-feedback sample count + 3), scoped to the same approved definition/version since reset and retained decision history. This is bounded consistency strength, not calibrated probability, recommendation accuracy or clinical confidence. Explicit caregiver corrections are configuration, not additional patient evidence.

Personalization consent/reset/correction events are operational preferences: memory expiry/purge no longer deletes them or silently re-enables learning. They remain encrypted. Replay uses database commit order rather than UUID order for equal timestamps; internal SQL sequence metadata is not returned to clients. Decision records still follow configured retention. Account-erasure/export policy is separate; reset does not claim secure erasure of historical records.

GET /api/intelligence/choice-sessions exposes up to 20 current resumable pending/review sessions among the most recent 100 retained runs. Recovery revalidates source approval/version, current context, preference revision, time period and five-minute expiry before returning options. GET /choices/{id} remains the authoritative recovery read. Review confirmation is idempotent and atomic; stale or concurrent changes cannot confirm twice. Live guidance object checks are paused when requesting a decision to reduce transient context changes; concurrent changes from elsewhere can still require fresh choices.

Optional LLM assistance receives only the actual two eligible approved candidate labels/reasons after deterministic ranking. Existing structured output validation requires exact preservation; invented candidates, rewritten facts or unsupported context are rejected. Source/context/session validity is rechecked after provider work before annotating the run. This is constrained verification of approved wording, not free-form explanation generation, ranking or weather inference. Provider failure leaves deterministic options usable.

Assistance uses approved scoped contacts and creates an unsent draft. Cancelled/expired drafts can be renewed; repeated requests reuse a current draft. Caregiver assistance review and the caregiver inbox expose confirmed/sent requests, not unsent draft text. Patient confirmation is still mandatory and external delivery is not implemented.

English/Tamil voice selection configures browser recognition and choice audio. Reviewed Tamil aliases include முதல் விருப்பம், இரண்டாவது விருப்பம், உறுதி செய், மீண்டும், ரத்து செய், உதவி. Dictation is bound to the current choice version and cannot execute automatically. Native microphone/TTS availability and recognition quality remain device-dependent; no automatic translation is claimed. Optional approved picture assets are supported; no new pictures are invented or required.

Fictional browser demonstration sets: Phase05 fictional shirts, Phase05 fictional meals and Phase05 fictional activities. These contain no medical/diet advice. Regression coverage is in tests/test_personalized_choices.py plus existing choice/auth/guidance suites. Reproduce local latency using `python tests/benchmark_choices.py`; its synthetic TestClient measurements are not provider latency, clinical validation or production SLOs. Pending-session/history scans and persistent preference replay still require scalability evaluation for large deployments.

# Current payment and communication extensions (Phases 06–07)

See [the implementation and verification report](./PHASE_06_07_REPORT.md) for architecture, API contracts, modified files, reproducible evaluations and limitations. SQLite remains schema 6. Financial assistance is advisory only; communication delivery is internal only and requires explicit confirmation.

From this directory, start the installed local environment with:

```powershell
& '.\.venv\Scripts\python.exe' -B dev_server.py --port 8015 --ocr rapidocr
```

Optional OCR dependencies are in [requirements-payments.txt](./requirements-payments.txt). The VS Code development task uses port 8015 and local RapidOCR. Without the optional engine, manual review remains available. Existing private development credentials persist across restarts; use `--provision-only --show-tokens` to display them in your private terminal, not application logs. Open <http://127.0.0.1:8015/> in separate patient/caregiver tabs and enter the appropriate credential. Do not share those credentials.

# Release candidate 0.10.0-preview

Start with [the release guide](./docs/RELEASE_GUIDE.md), [50 viva questions](./docs/VIVA.md) and [open acceptance gates](./PHASE_08_09_STATUS.md). This is **NOT READY** for full-system acceptance or public deployment. Use `./start_demo.ps1` for a separate synthetic demonstration database; existing private data is not overwritten. Build the allowlisted source archive with `python prepare_release.py` from the configured isolated interpreter. No credentials, private databases or installed models are included.

# Independent master verification — 0.10.1-preview

Current evidence: [final verification](./evidence/FINAL_VERIFICATION_REPORT.md), [phase matrix](./evidence/PHASE_COMPLETION_MATRIX.md), [complete feature inventory](./evidence/FEATURE_VERIFICATION_MATRIX.md). New Windows core/OCR environment installed successfully and passed the regression suite. Native vision/semantic and full device/accessibility acceptance remain open. Verdict: **NOT READY — REMAINING BLOCKERS IDENTIFIED.** Earlier reports are historical, not current counts.

# MCP-Based-AI-Agent-for-Secure-Tool-Integration

This repository contains the existing **DEXTROX assistive AI prototype**, published under the requested repository name. Its implemented integration is a scoped FastAPI application with modular AI/tool adapters; this name does **not** imply a verified Model Context Protocol server or transport implementation. See the evidence reports for actual capabilities and remaining acceptance gates.

# Reliable local startup

Use the VS Code **DEXTOX: development demo (8015)** task or run `.venv/Scripts/python.exe -u -B dev_server.py --port 8015 --ocr rapidocr` from this repository. See [the reproduced Windows permission failure and verified repair](./docs/STARTUP_TROUBLESHOOTING.md). `--check` validates runtime/port without changing private data. The latest startup regression run passed 129 tests; older audit counts are historical.
