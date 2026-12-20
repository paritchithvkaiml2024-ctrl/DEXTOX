"""Controlled disposable TestClient load; NOT live-server or model capacity."""
import os,sys
os.environ['DEXTOX_DEMO']='1'
sys.path.insert(0,os.path.dirname(os.path.dirname(__file__)))
import json,time,statistics,platform
import ctypes
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path
from fastapi.testclient import TestClient
import app as backend

def rss():
    if os.name!='nt':return None
    from ctypes import wintypes
    class Counters(ctypes.Structure):
        _fields_=[('cb',wintypes.DWORD),('faults',wintypes.DWORD)]+[(n,ctypes.c_size_t) for n in ('peak','working','peak_pool','pool','peak_nonpool','nonpool','pagefile','peak_pagefile')]
    info=Counters();info.cb=ctypes.sizeof(info)
    ctypes.windll.kernel32.GetCurrentProcess.restype=wintypes.HANDLE
    read=ctypes.windll.psapi.GetProcessMemoryInfo
    read.argtypes=[wintypes.HANDLE,ctypes.POINTER(Counters),wintypes.DWORD];read.restype=wintypes.BOOL
    handle=ctypes.windll.kernel32.GetCurrentProcess()
    if not read(handle,ctypes.byref(info),info.cb):return None
    return info.working

def evaluate():
    results=[]
    with TestClient(backend.app) as client:
        def request(_):
            start=time.perf_counter()
            r=client.get('/api/communication/sessions',headers={'Authorization':'Bearer demo-patient'})
            return (time.perf_counter()-start)*1000,r.status_code
        for workers in (1,5,10,25,50):
            start=time.perf_counter();cpu_start=time.process_time()
            with ThreadPoolExecutor(max_workers=workers) as pool:rows=list(pool.map(request,range(100)))
            elapsed=time.perf_counter()-start;latencies=sorted(t for t,_ in rows)
            results.append(dict(concurrency=workers,requests=len(rows),mean_ms=statistics.mean(latencies),median_ms=statistics.median(latencies),p95_ms=latencies[94],p99_ms=latencies[98],max_ms=max(latencies),requests_per_second=len(rows)/elapsed,error_count=sum(s!=200 for _,s in rows),process_cpu_percent=(time.process_time()-cpu_start)/elapsed*100,process_working_set_bytes=rss()))
    return dict(python=platform.python_version(),platform=platform.platform(),logical_cpus=os.cpu_count(),methodology='100 authenticated GETs per concurrency; empty fictional inbox in disposable SQLite; in-process TestClient including client scheduling; excludes OCR/vision and live HTTP transport. CPU is process CPU/wall x100, not whole-machine utilization. Memory is Windows process working set, not whole-machine RAM utilization. Not total system capacity.',results=results)
if __name__=='__main__':Path('system_load_results.json').write_text(json.dumps(evaluate(),indent=2),encoding='utf-8')
