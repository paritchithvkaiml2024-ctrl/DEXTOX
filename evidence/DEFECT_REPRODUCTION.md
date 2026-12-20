# Verified defect loop evidence

## D01 — P2 partial restore target

Command: `.venv/Scripts/python.exe -B -m unittest discover -s tests -p test_backup.py -v`.

Observed before fix: two tests ran, one failed. `test_restore_failure_does_not_publish_partial_database` asserted that the target must not exist after a simulated destination SQLite failure; assertion failed because an empty target existed. The source implementation opened the destination before starting the copy. This paragraph records the observed run; it is not a fabricated verbatim terminal transcript.

Repair: `backup.py` now restores to a private same-directory staging file, closes handles, checks integrity and publishes using an exclusive hard link; cleanup runs in `finally`. It does not overwrite an existing destination. Both backup tests passed afterward, and both environments passed the complete regression suite. All destructive simulation used disposable databases.

## D02 — P2 uncontrolled database failure response

Command: `.venv/Scripts/python.exe -B -m unittest discover -s tests -p test_master_security.py -v`.

Before-fix terminal capture: [FAULT_REPRO_BEFORE_FIX.txt](./FAULT_REPRO_BEFORE_FIX.txt). A simulated `store.list` SQLite error returned HTTP500 `Internal Server Error`, not the required controlled retry response. No actual patient data or real database failure was involved.

Repair: the SQLite error handler in `app.py` emits sanitized HTTP503 with a refresh-before-retry message, without exception contents. Both local security probes and the full suites passed afterward. The SQL-like identity and unauthenticated-Origin checks are bounded probes, not a complete SQL-injection/CSRF assessment.

Total new reproduced runtime/recovery defects: **2**. Fixed: **2**. Remaining instances of these reproduced defects: **0**. This is not an assertion that all possible defects or acceptance gaps have been eliminated.
