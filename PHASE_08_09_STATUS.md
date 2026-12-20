# Phase 08–09 evidence and open acceptance gates

## Status: partial implementation, not deployment approval

The full Phase 08 and Phase 09 requests are **not complete**. This document records only the work and evidence actually obtained. The earlier [Phase 06–07 report](./PHASE_06_07_REPORT.md) remains historical evidence, not a substitute for rerunning every requested end-to-end scenario.

## Inspection and architecture

Existing modules share FastAPI authorization, scoped SQLite storage, Fernet-encrypted sensitive payloads, versioned workflow records and explicit confirmation. The frontend previously stacked all modules with no home navigation. Native face/YOLO activation and browser voice availability remain configuration/device dependent.

Added [web/shell.js](./web/shell.js) as a presentation-only dashboard shell, not a duplicate service. [web/index.html](./web/index.html) and [web/style.css](./web/style.css) add role-aware navigation, skip link, adjustable text size, contrast mode, visible focus, 44px targets, reduced motion and responsive navigation. [web/app.js](./web/app.js) now translates network, malformed JSON and server failures into non-sensitive recovery messages. Authentication and module action endpoints remain unchanged.

| Module | Integration | Current evidence / limitation |
|---|---|---|
| Authentication | Existing role-specific login and tab-scoped session | Existing regression coverage rerun; no bypass added |
| Face / memory | Home links existing recognition and retrieval controls | Native recognition unavailable in this launcher; no new precision/recall/FAR/FRR measurement |
| Guided assistance | Home links workflow and saved-session controls | Existing regression suite; no new complete browser task run |
| Choices | Home links approved choices | Existing regression suite; no new recommendation-quality benchmark |
| Payments | Home links existing advisory module | Navigation browser checked; previous synthetic OCR metrics remain historical |
| Communication | Home links drafting, caregiver inbox and privacy settings | Existing tests; no new live STT or translation-quality evaluation |
| Caregiver | Role-specific management links | Assignment changes remain authorized provisioning, not a self-assignment UI |
| Voice | One-shot navigation recognition, stop/audio interruption, English/Tamil aliases | Never submits a clinical, workflow, financial or communication action; comprehensive context-aware explain/cancel integration remains open |

Patient navigation: home → module → existing review/confirmation. Home navigation changes no durable state. Caregiver navigation: assigned scope → management/inbox/history. Existing module-to-module help drafts remain unchanged. This is navigation over the existing page, not a finished single-panel application redesign.

## Backup and recovery

[backup.py](./backup.py) uses SQLite's consistent backup API, serializes the snapshot in memory, and encrypts the **whole backup** with a separate caller-supplied Fernet key. Restore refuses existing destinations and unsupported schemas, decrypts and integrity-checks in memory, then restores to a newly created destination. It never overwrites the live patient database.

[tests/test_backup.py](./tests/test_backup.py) actually backed up and restored a disposable schema-6 database, decrypted a retained fictional record with its original application key, rejected the wrong backup key, and refused an existing destination. Initial Windows cleanup errors were fixed by explicitly closing SQLite handles. The focused rerun passed.

This is an operator library, not a scheduled backup system. The operator must securely escrow both the application encryption key and separate backup key, credentials/configuration and retention policy. Neither key is embedded in the encrypted snapshot. A lost key is not recoverable by this module. Crash-atomic restore staging, permissions hardening and an operational recovery CLI remain deployment work.

**The live SQLite file is not fully encrypted.** Sensitive payloads are application-encrypted; record IDs, kinds, scope metadata and audit metadata remain SQLite-readable. Backups introduced here are encrypted in their entirety. No encryption-breaking or cryptanalytic testing was performed.

## Controlled load evidence

Reproduce with `& '.\.venv\Scripts\python.exe' -B tests/benchmark_system.py`.

[system_load_results.json](./system_load_results.json) contains mean, median, P95, P99, max, throughput and errors for 100 authenticated inbox GET requests at each concurrency. Windows 11, Python 3.14.2, 12 logical CPUs. The disposable fixture has an empty inbox. This uses in-process TestClient, not live HTTP or inference, and ran alongside other local verification activity.

| Concurrent requests | Median ms | P95 ms | P99 ms | Requests/sec | HTTP errors |
|---:|---:|---:|---:|---:|---:|
| 1 | 11.46 | 32.48 | 39.24 | 56.05 | 0/100 |
| 5 | 35.20 | 58.66 | 68.60 | 126.07 | 0/100 |
| 10 | 73.24 | 106.10 | 115.73 | 125.99 | 0/100 |
| 25 | 197.32 | 248.91 | 273.85 | 111.71 | 0/100 |
| 50 | 374.47 | 512.91 | 547.94 | 100.70 | 0/100 |

This narrow test shows increased scheduling/contention latency, not the maximum safe patient count. CPU utilization and memory consumption were not measured. No backend optimization or before/after speedup is claimed. No Redis/Kubernetes infrastructure was added.

## Accessibility and browser evidence

On the actual application at http://127.0.0.1:8015/, the signed-in dashboard displayed eight role-specific module links. Selecting payment navigation moved focus to its real module. At 390px mobile and 1280px desktop widths, document overflow checks returned false. Captured [mobile screenshot](./phase08-mobile.png) and [desktop screenshot](./phase08-desktop.png) are actual UI images, not generated mockups.

These are basic automated checks, not WCAG 2.2 AA certification. Contrast ratios, screen-reader announcements, every form/confirmation, tablet layout, 200–400% zoom/reflow, Tamil font/device rendering and keyboard-only completion of every workflow remain unverified. Existing browser confirmation dialogs were not replaced in this slice.

## Security audit scope and unresolved findings

Inspected shared authentication, encrypted record layout, confirmation boundaries, DOM rendering, upload adapters and existing regression coverage. Existing parameterized SQL and text-based DOM rendering were preserved. No live patient recovery test, destructive operation, external notification, payment execution or authorization weakening was introduced.

No statement that all vulnerabilities are resolved is justified. This is **not a completed comprehensive security audit**. In particular:

- P1 acceptance gap: full ten-step consented familiar-face demonstration and native face/object accuracy datasets/models are not verified.
- P1 acceptance gap: independent dependency advisory/CVE verification, full local endpoint abuse/fault matrix and deployment threat review remain outstanding.
- P1 acceptance gap: unified context-aware voice command routing and complete cross-module browser scenarios are not finished.
- P2: the page remains long despite unified navigation; cumulative cognitive load still needs patient/usability evaluation.
- P2: full accessibility audit, live transport/inference load tests, CPU/RSS measurements, DB outage tests and key-escrow operational recovery are open.
- P2: encrypted backup is in memory; large-database memory limits, destination permissions and interrupted restore cleanup need hardening before production.
- P3: persisted accessibility preferences and richer audited dashboard event aggregation remain enhancements.

Speech WER, native face precision/recall/F1/FAR/FRR, object mAP, new semantic retrieval ranking metrics, independent translation quality and unsupported-information rates are **not newly measured**. Prior deterministic/synthetic test results must not be presented as those model metrics.

## Verification commands and deployment gate

```powershell
& '.\.venv\Scripts\python.exe' -B -m unittest discover -s tests -q
node tests/test_auth_ui.cjs
node tests/test_voice.cjs
node tests/test_payment_ui.cjs
node --check web/shell.js
& '.\.venv\Scripts\python.exe' -B dev_server.py --port 8015 --ocr rapidocr
```

The first full test attempt ran 122 tests with one error in the new backup cleanup; no test was removed. After the handle fix, the focused backup test passed. The final full rerun passed **122 tests in 67.549 seconds: 0 failures, 0 errors, 0 skipped, 0 expected failures**. All three existing Node verification suites and shell syntax check passed. Diagnostics found no errors in the new backup and shell modules.

Do not deploy on the basis of this slice. Complete the P1 acceptance gaps, dependency/security audit, model/device evaluation, accessibility review and operational recovery work first. DEXTROX remains an assistive prototype, with no clinical-validation claim.
