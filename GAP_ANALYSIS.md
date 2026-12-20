# DEXTOX repository audit and phased plan

## Current implementation

| Area | Verified source behavior | Gap against the brief |
| --- | --- | --- |
| Storage/privacy | `memory.py` encrypts record payloads with Fernet; SQLite keys records by patient; retention purges records and audit rows. | No key rotation or database migration mechanism; metadata and audit actions remain plaintext. |
| Access | `app.py` checks separate patient/caregiver bearer tokens and scopes calls to a patient. | No token rotation, rate limiting, HTTPS deployment configuration, or delegated caregiver accounts. |
| Memory | Caregiver CRUD, approval/visibility gates, aliases, source, lexical retrieval, optional FastEmbed/Qdrant. | No explicit correction history, fact-level provenance, relevance measurement, or ambiguity evaluation dataset. |
| Relationships | Previously only free-text `relationship` on a memory. | Phase 1 adds encrypted relationship facts and conservative two-hop traversal, but natural-language graph questions and richer contradiction rules remain. |
| Vision | Optional YOLO11 object labels and FaceNet embedding comparison; raw frames are not persisted. | No calibration results, detection metrics, or consent workflow beyond a caregiver checkbox. |
| Conversation | Browser text/speech, grounded template response, optional Groq format choice. | No server-side conversational context or explicit source display in the patient UI. |
| Reminders/prediction | A `reminder` memory category is searchable. | No due times, recurrence, scheduler, delivery, completion, snooze, or explainable suggestions. |
| UI | Patient and caregiver screens backed by APIs. | No relationship editor, reminder workflow, correction history, or privacy console. |
| Validation | Existing workflow/storage tests use fictional data and simulated camera. | No actual retrieval/vision benchmarks or end-to-end browser accessibility validation. |

## Implementation sequence

1. **Structured facts (this phase):** encrypted, patient-scoped relationship records; caregiver CRUD; approval/visibility gates; conservative two-hop patient read API; duplicate subject/predicate protection; focused test.
2. **Retrieval integration:** connect approved graph facts to intent-aware answers, surface source and uncertainty, and evaluate on a fictional question set before tuning thresholds.
3. **Reminders:** add validated due time and recurrence schema, idempotent scheduler, patient completion/snooze, caregiver approval, and delivery tests.
4. **Feedback and prediction:** immutable correction history; suggestions from approved routines with explanations and explicit acceptance.
5. **Operational hardening and UI:** integrate remaining workflows into both screens, migration/versioning, rate limits and deployment controls, accessibility checks, performance measurements with stated hardware and dataset.

Do not report unmeasured model accuracy, latency, or production readiness. Optional model dependencies require separate installation and calibration.
