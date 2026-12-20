# Startup failure: verified root cause and recovery

## Actual reproduced failure

The initial browser refusal meant no server was listening on 8015. Running the reported global-Python command from the parent directory succeeded, so an interpreter/import failure was not assumed. The decisive reproduction was launching the actual VS Code task as the desktop user:

```text
dev_server.py main -> provision -> memory.Store -> Store.connect
sqlite3.OperationalError: unable to open database file
```

`whoami` showed the agent running as the sandbox account and VS Code tasks running as the desktop account. The private database/subdirectory had protected child ACLs with no desktop-user access grant. The previous `protect` implementation only modified the parent directory. No database reset or schema change was necessary.

During repair, applying directory-only inheritance flags to files also proved insufficient; file grants must be explicit `F`. The implementation now determines the **actual** process identity using `whoami`, repairs each existing child ACL, uses inheritance flags only for directories and never grants Everyone/Users. Existing restrictive grants are preserved. A one-time repair from the owning sandbox account restored the desktop user's explicit rights on the existing files. No unrelated process was terminated.

## Working commands

From the project directory:

```powershell
& '.\.venv\Scripts\python.exe' -B dev_server.py --check --port 8015
& '.\.venv\Scripts\python.exe' -u -B dev_server.py --port 8015 --ocr rapidocr
```

For a durable VS Code-owned process, use **Run Task → DEXTOX: development demo (8015)**. The parent workspace task uses `dextox/.venv`; the repository-local task uses `.venv`. Both use workspace-relative paths, the project working directory, unbuffered output, one instance and a readiness matcher. Do not close/terminate the server task while using the application.

`--check` validates imports and port availability without opening/modifying patient data. A conflict is reported without stopping its owner. The health endpoint is http://127.0.0.1:8015/healthz. PowerShell may classify native stderr output as `NativeCommandError`; Uvicorn's normal `INFO` logging on stderr alone is not a Python traceback or proof of failure.

## Secure access

Development credentials for both roles were rotated through the existing authorized provisioning/rotation mechanism. No auth/encryption/assignment bypass was added. Display them only in a private terminal:

```powershell
& '.\.venv\Scripts\python.exe' -B dev_server.py --provision-only --show-tokens
```

Open http://127.0.0.1:8015/ in separate tabs and enter the corresponding role token. Normal startup/task output contains no tokens. Private `.dev-demo` files, startup logs and credentials are Git-ignored. Never run the token-display command into committed logs. `--recover` explicitly rotates both credentials; use it only when that is intended.

## Verification

- Full current regression: **129 passed, zero failures/errors/skips, 44.317 seconds**. Includes new startup port, arbitrary-working-directory/no-provision and Windows descendant ACL regression tests.
- Node authentication UI, voice and payment-capture checks passed.
- Actual frontend logins succeeded for patient and caregiver using the fresh credentials.
- Patient HTTP checks: `/`, `/healthz`, `/assets/app.js`, `/assets/shell.js`, `/api/session`, `/api/activities`, `/api/communication/sessions`, `/api/payments/reviews`: all 200.
- Caregiver checks: session, caregiver dashboard, communication inbox, payment policy and audit APIs: all 200.
- Existing encrypted database remains in `.dev-demo/database/records.sqlite3`, schema 6. No patient data was removed.

The startup repair does not certify untested native vision/speech or clinical capabilities. Prior model/device limitations remain explicit in the independent verification report.
