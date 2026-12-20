"""Reproducible fresh tests and non-secret local evidence. No live data mutations."""
import os,sys
os.environ['DEXTOX_DEMO']='1'
from pathlib import Path
ROOT=Path(__file__).resolve().parents[1]
sys.path.insert(0,str(ROOT))
import ast,hashlib,io,json,sqlite3,subprocess,time,unittest,importlib.util,platform

def main():
    output=ROOT/'evidence';output.mkdir(exist_ok=True)
    inventory=[]
    for path in sorted([*ROOT.glob('*.py'),*(ROOT/'web').glob('*')]):
        if not path.is_file() or path.suffix not in {'.py','.js','.html','.css'}:continue
        content=path.read_text(encoding='utf-8-sig')
        if path.suffix=='.py':ast.parse(content)
        inventory.append(dict(path=str(path.relative_to(ROOT)),lines=len(content.splitlines()),sha256=hashlib.sha256(content.encode()).hexdigest()))
    stream=io.StringIO();start=time.perf_counter()
    result=unittest.TextTestRunner(stream=stream,verbosity=2).run(unittest.defaultTestLoader.discover(str(ROOT/'tests')))
    elapsed=time.perf_counter()-start
    log=stream.getvalue();nodes=[]
    for command in [['node','tests/test_auth_ui.cjs'],['node','tests/test_voice.cjs'],['node','tests/test_payment_ui.cjs'],['node','--check','web/shell.js']]:
        r=subprocess.run(command,cwd=ROOT,capture_output=True,text=True)
        nodes.append(dict(command=command,exit_code=r.returncode,stdout=r.stdout,stderr=r.stderr));log+='\n$ '+' '.join(command)+'\n'+r.stdout+r.stderr
    (output/'FINAL_TEST_RESULTS.txt').write_text(log,encoding='utf-8')
    database={};path=ROOT/'.dev-demo/database/records.sqlite3'
    if path.exists():
        from contextlib import closing
        with closing(sqlite3.connect(path.as_uri()+'?mode=ro',uri=True)) as db:
            database=dict(path=str(path),schema_version=db.execute('PRAGMA user_version').fetchone()[0],integrity=db.execute('PRAGMA integrity_check').fetchone()[0],tables=[r[0] for r in db.execute("SELECT name FROM sqlite_master WHERE type='table'")],foreign_keys=db.execute('PRAGMA foreign_key_list(records)').fetchall(),record_count=db.execute('SELECT count(*) FROM records').fetchone()[0])
    raw=dict(python=platform.python_version(),platform=platform.platform(),source_inventory=inventory,tests=dict(total=result.testsRun,passed=result.testsRun-len(result.failures)-len(result.errors)-len(result.skipped)-len(result.expectedFailures)-len(result.unexpectedSuccesses),failures=len(result.failures),errors=len(result.errors),skipped=len(result.skipped),expected_failures=len(result.expectedFailures),seconds=elapsed),node=nodes,database=database,models={name:bool(importlib.util.find_spec(name)) for name in ['torch','facenet_pytorch','ultralytics','fastembed','qdrant_client','rapidocr_onnxruntime','onnxruntime']})
    (output/'AUDIT_RAW.json').write_text(json.dumps(raw,indent=2),encoding='utf-8')
    print(json.dumps(raw['tests']));print('Node checks:',[n['exit_code'] for n in nodes]);print('Models:',raw['models'])
    if not result.wasSuccessful() or any(n['exit_code'] for n in nodes):raise SystemExit(1)

if __name__=='__main__':main()
