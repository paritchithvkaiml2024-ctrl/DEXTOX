"""Build an explicit-allowlist source release; never traverse private data directories."""
import json
from pathlib import Path
import zipfile
from importlib.metadata import distributions

ROOT=Path(__file__).resolve().parent
VERSION='0.10.1-preview'

def build():
    pinned=sorted({f'{d.metadata["Name"]}=={d.version}' for d in distributions() if d.metadata.get('Name')},key=str.casefold)
    (ROOT/'requirements-tested-windows.txt').write_text('# Observed Windows Python 3.14.2 environment; not a cross-platform clean-install certification.\n'+'\n'.join(pinned)+'\n',encoding='utf-8')
    allowed=set()
    for pattern in ('*.py','*.md','requirements*.txt','*.ps1'):
        allowed.update(ROOT.glob(pattern))
    allowed.add(ROOT/'.env.example')
    for directory in ('web','tests','docs'):
        for path in (ROOT/directory).rglob('*'):
            if path.is_file() and '__pycache__' not in path.parts and path.suffix in {'.py','.cjs','.js','.html','.css','.md','.txt','.svg'}:
                allowed.add(path)
    for path in (ROOT/'evidence').glob('*'):
        if path.is_file() and path.suffix in {'.md','.txt','.json'}:allowed.add(path)
    screenshot=ROOT/'evidence/master-dashboard.png'
    if screenshot.is_file():allowed.add(screenshot)
    if (ROOT/'audit-dependencies.json').is_file():allowed.add(ROOT/'audit-dependencies.json')
    # These are documented synthetic evaluation outputs, not live database exports.
    for name in ('payment_evaluation.json','communication_evaluation.json','system_load_results.json'):
        if (ROOT/name).is_file():allowed.add(ROOT/name)
    output=ROOT/'releases';output.mkdir(exist_ok=True)
    archive=output/f'dextrox-{VERSION}.zip'
    manifest=dict(version=VERSION,status='NOT READY: open acceptance gates in docs/RELEASE_GUIDE.md',files=sorted(str(p.relative_to(ROOT)).replace('\\','/') for p in allowed))
    with zipfile.ZipFile(archive,'w',zipfile.ZIP_DEFLATED) as bundle:
        for path in sorted(allowed):bundle.write(path,arcname=str(path.relative_to(ROOT)))
        bundle.writestr('RELEASE_MANIFEST.json',json.dumps(manifest,indent=2))
    with zipfile.ZipFile(archive) as bundle:
        assert bundle.testzip() is None
        assert all(not any(part.startswith('.') and part!='.env.example' for part in Path(name).parts) for name in bundle.namelist())
        assert all(not name.endswith(('.sqlite3','.db','.log')) for name in bundle.namelist())
    print(str(archive));print(f'{len(allowed)} allowlisted files; archive CRC verification passed; no private directories included.')

if __name__=='__main__':build()
