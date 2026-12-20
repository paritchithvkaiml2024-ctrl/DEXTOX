# Final acceptance record — 0.10.0-preview

## Verdict: NOT READY

The source release is built and runnable in the observed environment. The project is not declared complete: native-model, comprehensive security, accessibility and full-system acceptance gates from Phase 08–09 remain open. No deployment or clinical certification is implied.

## Actual final verification

- Full Python suite: **123 passed, 0 failed, 0 errors, 0 skipped, 0 expected failures, 32.896 seconds**.
- Node authentication UI, voice adapter and payment capture suites: passed. Shell JavaScript syntax: passed.
- New release-seed test: scope isolation, idempotent fictional memory/contact/choice/activity initialization and health response passed.
- Separate synthetic release smoke server on loopback port 8017: `/healthz` 200 `ready`; both role-specific `/api/session` checks 200; unauthenticated session 401; patient caregiver operation 403. This used `.release-smoke`, not the existing `.dev-demo` database.
- Existing local development application restarted on **http://127.0.0.1:8015/** without replacing its patient records.
- Browser reload verified the patient dashboard/home and `/healthz` 200 `ready` on port 8015. The PowerShell startup script passed parser validation. The archive was extracted to a disposable directory and its release-seed test passed using the existing interpreter; this is not a fresh dependency installation.
- The prior 122-test run passed after fixing new backup SQLite handle cleanup. The latest suite adds the release isolation test. No failing test was removed.

The suite includes unit/API integration, role/isolation, concurrency, workflow, OCR fixture, recovery and deterministic-adapter tests. It is not 123 independent browser E2E scenarios. Test-category counts overlap and are not fabricated. Browser/native model coverage is limited to the actual evidence in the phase reports.

## Measured results retained, not newly invented

See [payment fixture results](../payment_evaluation.json), [communication fixture results](../communication_evaluation.json) and [controlled load results](../system_load_results.json). Payment exact fields: 27/27 on nine eligible synthetic screens; classification 11/11; warning precision/recall 87.5%/100%. Communication expected wording: 12/12; supported curated translation exact matches: 6/6; eight concurrent confirmations produced one delivery event. These do not establish general OCR, speech, semantic, face or translation accuracy.

## Release files and modifications

New: `demo_release.py`, `start_demo.ps1`, `prepare_release.py`, `requirements-tested-windows.txt`, `tests/test_release.py`, `docs/RELEASE_GUIDE.md`, `docs/VIVA.md`, `docs/FINAL_ACCEPTANCE.md`.

Modified: `app.py` (minimal non-sensitive health endpoint), `dev_server.py` (separate private directory and synthetic seeding options), `.gitignore` (exclude release-private directories/archive output), `README.md` (release entry links). No Phase 10 schema migration or destructive cleanup was performed. Existing root modules were preserved rather than moved purely for directory aesthetics. No dependency was removed without verified obsolescence.

## Submission documentation map

- Overview, abstract, objectives, requirements context, technology decisions and contribution limits: [release guide](./RELEASE_GUIDE.md).
- Installation, runtime/version snapshot, configuration, database initialization, startup and user manual: [release guide](./RELEASE_GUIDE.md).
- Actual HLD, logical ER, sequence/data pipelines, models/algorithms, API references, security/deployment and recovery: [release guide](./RELEASE_GUIDE.md) plus [detailed module contracts](../PHASE_06_07_REPORT.md).
- Security assessment, load metrics, backup verification, accessibility evidence and unresolved gates: [Phase 08–09 report](../PHASE_08_09_STATUS.md).
- Fifty project-specific technical questions and factual answers: [viva preparation](./VIVA.md).
- Ten-minute honest demonstration script, future work and limitations: [release guide](./RELEASE_GUIDE.md).

## Exact outstanding acceptance blockers

1. Native consented known/unknown face enrollment and recognition plus labeled face/object evaluation have not passed in the configured Python environment. Adapter tests are not a substitute. Provision compatible models/dependencies and a consented labeled dataset, then execute the native acceptance flow.
2. Full Scenario A–H cross-module browser acceptance, live STT/TTS device behavior and speech WER remain incomplete. Run documented scenarios with real permitted devices and recorded synthetic speech samples.
3. Comprehensive dependency advisory/security audit and WCAG 2.2 AA review remain incomplete. Complete those reviews and fix verified critical/major issues before external deployment.
4. Clean-environment installation with all requested optional models is not certified; the pinned file is an observed Windows environment snapshot. Validate a fresh environment and establish compatible optional-model runtime constraints.
5. Non-local HTTPS deployment, rate limiting, managed secrets/logging, backup scheduling/key escrow and crash-hardened restore remain deployment work. Current configuration intentionally exposes only loopback.

The source archive is a **preview** for review and bounded local demonstration, not an accepted final medical/financial system. Do not silently promote it to production or claim full demonstration readiness while these gates are unmet.
