"""Loopback development provisioning through existing hashed-account and rotation contracts.

Never reads or changes the deployment .env or any existing patient data directory.
"""
import argparse
import hashlib
import json
import os
from pathlib import Path
import secrets
import subprocess
import time
import sys
import socket
import importlib.util

from cryptography.fernet import Fernet

ROOT = Path(__file__).resolve().parent
PRIVATE = ROOT / ".dev-demo"


def startup_diagnostics(port, check_port=True):
    if not 1 <= port <= 65535:
        raise RuntimeError("Choose a port between 1 and 65535.")
    missing=[name for name in ('fastapi','uvicorn','cryptography','httpx','dotenv','PIL') if importlib.util.find_spec(name) is None]
    if missing:
        raise RuntimeError("Missing runtime packages: "+', '.join(missing)+". Install requirements.txt using this interpreter: "+sys.executable)
    if check_port:
        try:
            with socket.socket() as probe:
                if os.name=='nt':probe.setsockopt(socket.SOL_SOCKET,socket.SO_EXCLUSIVEADDRUSE,1)
                probe.bind(('127.0.0.1',port))
        except OSError:
            raise RuntimeError(f"Port {port} is unavailable. Check its owning process or use another port; no process was terminated.") from None
    return {'interpreter':sys.executable,'python':sys.version.split()[0],'project':str(ROOT),'url':f'http://127.0.0.1:{port}/'}


def protect(directory):
    directory.mkdir(mode=0o700, parents=True, exist_ok=True)
    if os.name == "nt":
        # USERNAME/USERDOMAIN can describe the desktop user even when an agent
        # runs under a different token. Use the actual Windows process identity.
        account = subprocess.check_output(['whoami'],text=True).strip()
        if not account:
            raise RuntimeError('Cannot determine the Windows account for private data protection.')
        # Protected child ACLs need explicit repair. File grants must use F;
        # directory-only OI/CI inheritance flags are not valid file access grants.
        for target in [directory,*directory.rglob('*')]:
            if target.is_symlink():
                continue
            permission=':(OI)(CI)F' if target.is_dir() else ':F'
            subprocess.run(["icacls", str(target), "/inheritance:r", "/grant:r", account + permission],
                           check=True, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
    else:
        directory.chmod(0o700)


def write_private(path, data):
    # Atomic replacement avoids partial credentials after an interrupted write.
    temporary = path.with_suffix(".new")
    with os.fdopen(os.open(temporary, os.O_WRONLY | os.O_CREAT | os.O_TRUNC, 0o600), "w", encoding="utf-8") as stream:
        json.dump(data, stream, indent=2)
    temporary.replace(path)


def provision(directory=PRIVATE, recover=False):
    from memory import Store
    directory = Path(directory).resolve()
    protect(directory)
    configuration = directory / "configuration.json"
    access_path = directory / "access.json"
    if configuration.exists() != access_path.exists():
        raise RuntimeError("Incomplete development provisioning. Restore the matching private files; no credentials were reset.")
    if configuration.exists():
        config = json.loads(configuration.read_text(encoding="utf-8"))
        access = json.loads(access_path.read_text(encoding="utf-8"))
    else:
        config = {"scope": "local-development", "key": Fernet.generate_key().decode(), "accounts": {}}
        access = {role: secrets.token_urlsafe(32) for role in ("patient", "caregiver")}
        config["accounts"] = {config["scope"]: {role: {
            "sha256": hashlib.sha256(raw.encode()).hexdigest(), "expires_at": time.time() + 7 * 86400}
            for role, raw in access.items()}}
    store = Store(directory / "database", config["key"].encode(), 90)
    for role, raw in access.items():
        record = config["accounts"][config["scope"]][role]
        digest = hashlib.sha256(raw.encode()).hexdigest()
        if digest != (store.credential(config["scope"], role) or record["sha256"]):
            raise RuntimeError("Stored development credential changed. Do not overwrite it; use the existing authorized rotation workflow.")
        if recover or store.token_revoked(raw) or record["expires_at"] <= time.time():
            # Local owner recovery uses the existing Store.rotate, never deletes revocations.
            access[role] = store.rotate(config["scope"], role, raw)
            record.update(sha256=hashlib.sha256(access[role].encode()).hexdigest(), expires_at=time.time()+7*86400)
    write_private(configuration, config)
    write_private(access_path, access)
    return config, access_path, store


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--port", type=int, default=8015)
    parser.add_argument("--directory", type=Path, default=PRIVATE, help="Separate private development data directory; never point at deployment data.")
    parser.add_argument("--seed-synthetic", action="store_true", help="Add missing fictional demo records without replacing existing records.")
    parser.add_argument("--vision", action="store_true", help="Enable separately installed FaceNet/YOLO models.")
    parser.add_argument("--memory", choices=("lexical", "qdrant"), default="lexical")
    parser.add_argument("--ocr", choices=("tesseract", "rapidocr", "none"), default="tesseract")
    parser.add_argument("--recover", action="store_true", help="Rotate both local development tokens using existing rotation.")
    parser.add_argument("--provision-only", action="store_true")
    parser.add_argument("--show-tokens", action="store_true", help="Explicitly print local development tokens in this private terminal.")
    parser.add_argument("--check", action="store_true", help="Validate runtime and port without opening or changing patient data.")
    args = parser.parse_args()
    try:
        diagnostics=startup_diagnostics(args.port,check_port=not args.provision_only)
    except RuntimeError as exc:
        parser.exit(1,"Startup check failed: "+str(exc)+"\n")
    print('Runtime: '+diagnostics['interpreter']+' (Python '+diagnostics['python']+')',flush=True)
    if args.check:
        print('Startup checks passed; private data was not changed.',flush=True)
        return
    if not args.provision_only:print('DEXTROX_STARTING '+diagnostics['url'],flush=True)
    config, access_path, store = provision(directory=args.directory,recover=args.recover)
    print(f"Development credentials: {access_path}", flush=True)
    print(f"SQLite database: {store.path.resolve()} (schema 6)", flush=True)
    if args.show_tokens:
        access=json.loads(access_path.read_text(encoding="utf-8"))
        print("LOCAL DEVELOPMENT ONLY — keep this terminal private",flush=True)
        print("Patient access token: "+access["patient"],flush=True)
        print("Caregiver access token: "+access["caregiver"],flush=True)
    if args.provision_only:
        return
    # Override only this process, before importing app; do not use legacy-token migration mode.
    os.environ.update(DEXTOX_DEMO="0", DEXTOX_DATA=str(store.path.parent), DEXTOX_KEY=config["key"],
                      DEXTOX_ACCOUNTS=json.dumps(config["accounts"]), DEXTOX_MEMORY=args.memory, DEXTOX_OCR=args.ocr, DEXTOX_VISION="1" if args.vision else "0")
    import uvicorn
    from app import app
    if args.seed_synthetic:
        from demo_release import seed
        seed(store,config["scope"])
    print('Dashboard: '+diagnostics['url']+' ; health: '+diagnostics['url']+'healthz',flush=True)
    uvicorn.run(app, host="127.0.0.1", port=args.port)


if __name__ == "__main__":
    main()
