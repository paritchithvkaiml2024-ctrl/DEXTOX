$ErrorActionPreference = 'Stop'
Set-Location -LiteralPath $PSScriptRoot
$runtime = Join-Path $PSScriptRoot '.venv/Scripts/python.exe'
if (-not (Test-Path -LiteralPath $runtime)) { throw 'Create the isolated .venv and install requirements first. See docs/RELEASE_GUIDE.md.' }
& $runtime -B -c 'import fastapi,uvicorn,cryptography,PIL,httpx'
if ($LASTEXITCODE -ne 0) { throw 'Dependency validation failed.' }
Write-Host 'Core dependencies available.'
Write-Host 'Separate synthetic database: .release-demo. No existing .dev-demo or deployment data is replaced.'
Write-Host 'Dashboard: http://127.0.0.1:8015/ ; health: http://127.0.0.1:8015/healthz'
Write-Host 'Private credential display: .venv/Scripts/python.exe dev_server.py --directory .release-demo --provision-only --show-tokens'
& $runtime -B dev_server.py --directory .release-demo --seed-synthetic --port 8015 --ocr rapidocr
exit $LASTEXITCODE
