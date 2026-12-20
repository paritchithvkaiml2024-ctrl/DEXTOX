# Security verification

Scope: authorized local prototype only. No cryptanalytic work. Installed dependency advisory scan reported 0 vulnerabilities across 35 installed packages; raw scanner output is [audit-dependencies.json](../audit-dependencies.json). This is point-in-time advisory coverage, not a proof of safety.

Fresh tests cover role/scope checks on registered protected APIs, invalid/expired/revoked tokens, rotation, SQL parameterized object lookup, uploads, prompt-output rejection, encrypted payloads, duplicate confirmations and private drafts. Dynamic DOM scanning or a general penetration test was not performed. Bearer headers, not ambient cookies, authenticate requests; absence of CORS permission is not a general CSRF certification.

One verified P2 recovery defect: restore created its destination before copying the database, leaving an empty file on copy failure. The new test failed before repair and passed after staging, closed handles, integrity checking and atomic no-clobber hard-link publication. Live data was not used for this test. Unsupported hard-link filesystems now fail without publishing a partial target. Full crash/power-loss durability is not certified.

A second verified P2 fault: database read failure returned uncontrolled HTTP500. app.py now catches SQLite errors and returns sanitized retryable HTTP503; test_master_security.py verifies this and SQL-like identity handling / unauthenticated Origin rejection. Pre-fix failure evidence is FAULT_REPRO_BEFORE_FIX.txt.

No new verified P0/P1 exploit was found in this bounded inspection. This is not an assertion that none exist. P1 acceptance gaps: native model/device acceptance and complete accessibility/security review. No production release approval.
