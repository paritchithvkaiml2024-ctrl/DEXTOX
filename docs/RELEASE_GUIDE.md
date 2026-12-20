# DEXTROX 0.10.1-preview — final release-candidate guide

## Verdict: NOT READY for full-system acceptance or non-local deployment

This is an executable prototype source release, not a declaration that all requested phases passed. Native facial recognition/object evaluation, live speech WER, complete end-to-end acceptance, dependency advisory verification and WCAG conformance remain open. Preserve these blockers in any academic or demonstration presentation. See [Phase 08–09 evidence](../PHASE_08_09_STATUS.md) and [Phase 06–07 implementation](../PHASE_06_07_REPORT.md).

## Abstract and contribution

DEXTROX explores patient-controlled assistance for personal recall, daily workflows, everyday choices, payment-screen understanding and communication with an assigned caregiver. A FastAPI service combines approved information and deterministic state machines with optional pretrained perception/OCR and opt-in external language assistance. Sensitive payloads are encrypted in SQLite; role-specific access, explicit confirmation, concurrency checks and conservative uncertainty handling constrain consequential actions. The contribution is this integration and its tested application contracts—not independent model training, medical efficacy, novel cryptography or autonomous financial execution.

## Installation and supported runtime

Actually tested: Windows 11, Python 3.14.2, existing isolated `.venv`. A portable minimum/maximum Python support range has not been certified. Optional FaceNet dependencies may require a separately compatible interpreter and native wheels; do not claim the Python 3.14 demo enables them.

```powershell
py -3.14 -m venv .venv
& '.\.venv\Scripts\python.exe' -m pip install -r requirements.txt -r requirements-payments.txt
# Exact observed environment snapshot, not a certified universal resolver lock:
# .venv/Scripts/python.exe -m pip install -r requirements-tested-windows.txt
./start_demo.ps1
```

A subsequent independent audit created a clean Windows Python 3.14.2 environment, installed all 35 pinned distributions and passed 126 tests. See ../evidence/DEPLOYMENT_VERIFICATION.md. This validates core/OCR dependencies, not absent optional native vision/semantic integrations or other platforms. Do not install conflicting optional vision dependencies blindly into the verified OCR environment.

The PowerShell script validates core imports and starts the existing Uvicorn launcher on loopback port 8015, with a separate `.release-demo` private directory and synthetic seed records. It never resets `.dev-demo` or deployment data. It does not pretend to download or initialize unavailable native face models. Local OCR initializes lazily; absent optional OCR leaves manual entry available. Database schema initialization and migration happen in `Store.__init__`; current schema is 6. There is no separate fabricated migration command. Back up before allowing a new application version to open a deployment database.

## Access and user manual

Open http://127.0.0.1:8015/ in separate patient/caregiver tabs. Obtain development credentials **only in a private terminal**:

```powershell
& '.\.venv\Scripts\python.exe' -B dev_server.py --directory .release-demo --provision-only --show-tokens
```

Enter the appropriate token in each tab. Do not publish token screenshots or private credential files. Normal startup prints locations, not credential values. Existing `.dev-demo` startup remains:

```powershell
& '.\.venv\Scripts\python.exe' -B dev_server.py --port 8015 --ocr rapidocr
```

Only one process may bind port 8015. Stop the existing process intentionally before choosing the separate release demo. Do not delete its database. Logout revokes that role's credential; local owner recovery uses the existing `--recover` mechanism and rotates credentials rather than removing revocation history.

Patient: home → choose module → review one instruction/choice/message → explicitly confirm where applicable. Recognition is tentative and unavailable models must be reported honestly. Payment acknowledgement is not payment authorization. Communication only delivers to the internal assigned-caregiver inbox. Caregiver: manage approved memories, contacts, activities and preferences; review shared requests and confirmed messages; explicitly confirm replies. Assignment management is authorized provisioning, not caregiver self-assignment.

## Feature acceptance matrix

| Feature | Status | Evidence / exact limitation |
|---|---|---|
| Patient/caregiver authentication, roles, assignment boundaries | VERIFIED in regression | Native loopback browser login previously verified; no public deployment acceptance |
| Encrypted sensitive records, token digests, audit events | VERIFIED application contracts | Live SQLite metadata is not fully encrypted; keys are separately managed |
| Personal memory CRUD and scoped lexical retrieval | VERIFIED regression | Approved facts only; native semantic backend not evaluated in current runtime |
| Facial registration, matching, unknown handling | PARTIALLY IMPLEMENTED | Adapter/threshold tests exist; real consented enrollment and native accuracy acceptance absent |
| YOLO contextual object guidance | PARTIALLY IMPLEMENTED | Deterministic adapter behavior verified; no labeled native mAP dataset |
| Guided activity state machine / persistence | VERIFIED regression | Full new release-browser completion demo still open |
| Smart choices / preference corrections | VERIFIED regression | Deterministic approved candidate constraints; independent relevance assessment absent |
| Payment screenshots, OCR, warnings, help draft | VERIFIED synthetic subset | Twelve fictional English screens; not general bank-layout/Tamil OCR validation |
| Communication and caregiver reply | VERIFIED bounded subset | Curated bilingual phrases, edits, clarification, explicit internal send; not general translation |
| STT/TTS | PARTIALLY IMPLEMENTED | Browser adapters, errors and routing verified; live WER and audible output unmeasured |
| Unified dashboard / accessibility | PARTIALLY IMPLEMENTED | Role-aware navigation and basic responsive checks; no full WCAG audit |
| Backup and recovery | VERIFIED disposable exercise | Operator library, not managed scheduled backups; restore hardening remains open |
| Non-local HTTPS production deployment | NOT IMPLEMENTED | Loopback demo only; release must not be internet-exposed |
| Clinical effectiveness / emergency response / payment execution | NOT IMPLEMENTED by design | No such claim or capability is authorized |

## Architecture and database

```mermaid
flowchart TD
  UI[Static patient / caregiver browser] --> Auth[FastAPI bearer authorization]
  Auth --> Memory[Memory / context retrieval]
  Auth --> Workflow[Guidance and choice engines]
  Auth --> Payment[Advisory OCR pipeline]
  Auth --> Bridge[Communication and internal inbox]
  Memory --> Store[Scoped Store / transactions / Fernet payloads]
  Workflow --> Store
  Payment --> Store
  Bridge --> Store
  Store --> SQLite[(SQLite schema 6)]
  Payment --> OCR[Optional local RapidOCR or Tesseract]
  Memory --> Vision[Optional FaceNet / YOLO]
  Bridge -. opt-in validated echo .-> LLM[Configured Groq service]
```

```mermaid
erDiagram
  PATIENT_SCOPE ||--o{ RECORDS : owns
  PATIENT_SCOPE ||--o{ CREDENTIALS : authorizes
  PATIENT_SCOPE ||--o{ AUDIT_EVENTS : records
  RECORDS ||--o{ RECORD_VERSIONS : retains
  PATIENT_SCOPE ||--o{ ACTIVITY_SESSIONS : progresses
  PATIENT_SCOPE ||--o{ ASSISTANCE_PREFERENCES : configures
```

This is a logical relationship diagram; patient scope is not a claimed SQL patient master table or foreign-key declaration. Actual SQL tables and indexes are created in `memory.py`: generic encrypted records/versions, credentials, revoked token digests, assignment fingerprints, audit metadata, reminders, feedback, activity sessions and assistance preferences. No Phase 10 SQL schema change was required.

```mermaid
sequenceDiagram
  participant P as Patient
  participant API as Scoped FastAPI
  participant DB as SQLite
  participant C as Caregiver inbox
  P->>API: Reviewed words and selected contact
  API->>DB: Encrypted unsent draft
  API-->>P: Message / uncertainty / recipient preview
  P->>API: Explicit confirm with version
  API->>DB: Atomic contact, expiry and context validation
  API->>DB: Record internal delivery once
  API-->>C: Confirmed message visible to assigned role
```

API contracts: [Phase 06–07 report](../PHASE_06_07_REPORT.md), actual route declarations in `app.py`, `intelligence.py`, `communication.py`, `payments.py`, `context_engine.py`. Public OpenAPI is intentionally disabled. `GET /healthz` now exposes only `ready`/`unavailable`; it probes SQLite without disclosing configuration or patient data. Protected `/api/session` remains the authenticated capability/session check.

## AI engineering reference

| Component | Actual implementation and foundations | Failure/fallback and evidence |
|---|---|---|
| Face detection / embeddings | Optional facenet-pytorch MTCNN and pretrained InceptionResnetV1 `vggface2`, `vision.py` | Not independently trained; current native model metrics unavailable |
| Identity comparison | Cosine similarity ≥0.80 and nearest/runner-up margin ≥0.12 | Unknown/multiple/poor-light abstention; thresholds are application settings, not validated clinical probabilities |
| Object detection | Optional Ultralytics YOLO configured weights, bounded confidence outputs | Missing model or weak detection never proves step completion; mAP not measured |
| Lexical retrieval | Unicode token counts, cosine similarity, threshold .33, top four, `memory.py` | Empty/no reliable match abstains; not falsely described as semantic embeddings |
| Semantic retrieval | Optional FastEmbed model configured in `Retrieval.MODEL` and Qdrant cosine ranking, threshold .77 | Optional dependencies/model not certified here; no new precision@K/MRR measurement |
| Choices | Approved candidate filtering, deterministic contextual scoring, explicit bounded feedback correction, `choice_support.py` | No inferred medical/cognitive attributes; prior implementation report details formula |
| OCR | RapidOCR 1.4.4 / ONNX Runtime 1.32.0 locally measured; optional Tesseract | Preprocessing, uncertainty abstention, confidence is engine signal not verified accuracy |
| Payment classification | Allowlisted labeled-field rules and deterministic warnings, `payment_understanding.py` | No invented fields or safe-recipient guarantees; raw screen identifiers discarded |
| Communication | Curated bilingual templates plus verbatim/manual fallback, `communication.py` | Unsupported translation requires clarification; no unrestricted model paraphrase |
| LLM | Opt-in Groq configured model, exact structured extractive validation | External pretrained service; invalid/down output falls back locally |
| STT / TTS | Browser Web Speech API | Device/provider dependent; no raw recording retained by this backend; WER not measured |
| Persistent control | SQLite immediate transactions, expected versions, expiry, idempotent confirmation | Deterministic transitions, no model-driven advancement |

Exact installed package versions are in `requirements-tested-windows.txt`. Optional model packages and services not installed are not given fabricated runtime versions. Dataset sizes, methodology and per-sample measurements are in the included evaluation JSON and phase reports. No independent training dataset or model training contribution is claimed.

## Security, deployment and recovery

The app uses hashed bearer credentials, role/scope authorization and encrypted payloads. Protect the application key separately from data; tokens in terminal output are opt-in development handoff only. `.env.example` has placeholders, not usable secrets. No authenticated cookie mechanism is used; tokens remain tab-scoped, and CSP/no-store headers reduce browser exposure. This is not a completed penetration test or independent CVE audit.

Deployment here means a loopback Uvicorn prototype. HTTPS termination, managed secrets, operational logging/monitoring, rate limits, dependency advisory verification, backup scheduling and full operational acceptance are not certified. No Docker/Kubernetes configuration is invented merely to claim completeness. SQLite remains the actual architecture. Uvicorn handles graceful process shutdown through the FastAPI lifespan; do not kill a deployment process during writes as a recovery strategy.

`backup.encrypted_backup(source, backup_key)` creates an entirely encrypted consistent snapshot. `backup.restore_new(payload, backup_key, destination)` restores only to a non-existing destination after integrity/schema checks. Use disposable paths for exercises, preserve the original application key to decrypt restored records, and never store keys with archives. Credential/configuration recovery requires the matching privately retained provisioning files; no secret is bundled in the source release.

## Ten-minute demonstration and acceptance

0–1 min: problem, autonomy and prototype limits. 1–2: architecture and role-specific login. 2–3: fictional approved memory lookup; disclose unavailable native face recognition rather than simulate a successful identity. 3–4: approved two-step book workflow and explicit confirmation. 4–5: blue/white shirt choices and optional explicit feedback. 5–6: synthetic ₹150 screen and ₹5,000 request; explain OCR uncertainty and no payment execution. 6–8: water phrase, curated Tamil/English conversion, edit, explicit internal send and caregiver reply. 8–9: restart/persistence and authorization tests. 9–10: actual tests/metrics and open acceptance gates.

Do not present this script as a fully executed Scenario A–H acceptance run. A real consented face dataset, compatible model environment, live speech samples, full cross-module E2E, independent dependency/security and accessibility reviews are still required.

## Packaging and reproducibility

```powershell
& '.\.venv\Scripts\python.exe' -B -m unittest discover -s tests -q
node tests/test_auth_ui.cjs
node tests/test_voice.cjs
node tests/test_payment_ui.cjs
& '.\.venv\Scripts\python.exe' -B prepare_release.py
```

`releases/dextrox-0.10.1-preview.zip` contains explicit-allowlist source, tests, web assets, documentation, requirement files, example configuration, synthetic evaluation JSON and a versioned manifest. It excludes all private dot-directories, live databases, keys, sensitive logs, private screenshots and installed environments; only the explicitly reviewed synthetic dashboard evidence screenshot is included. ZIP CRC checking and manifest inspection are not a clean-machine installation certification. Keep the verdict NOT READY until the stated gates are closed.

Future work: calibrated consented vision datasets, native model compatibility, independent translation/speech evaluation, complete accessibility/user testing, full security audit, reliable deployment operations and realistic multi-patient inference load testing. Do not add clinical efficacy, independently trained models or production deployment to a resume based on this release.
