# Deployment and clean environment

Created a separate .audit-venv with Python 3.14.2; uv installed all 35 pinned distributions from requirements-tested-windows.txt. Fresh clean-environment suite passed the complete suite (see CLEAN_INSTALL_TEST_RESULTS.txt). The working .venv was not modified; editor selection restored afterward. This verifies Windows core/OCR dependencies, NOT absent optional vision/semantic packages or other OS/Python runtimes.

Loopback server started on 8015 using existing .dev-demo data, local OCR enabled. Browser health returned 200 ready. Startup: `.venv/Scripts/python.exe -B dev_server.py --port 8015 --ocr rapidocr`. Separate demo: `./start_demo.ps1`. Fresh private development tokens: `.venv/Scripts/python.exe -B dev_server.py --recover --provision-only --show-tokens` (revokes/replaces both local roles, never publish output). Omit --recover to display still-valid existing tokens. Use corresponding tokens in separate tabs at http://127.0.0.1:8015/.

Docker/HTTPS not implemented; no public deployment tested. Source ZIP allowlist/CRC and extracted-release smoke checks are not deployment certification. Native model and full acceptance gates remain blocking.
