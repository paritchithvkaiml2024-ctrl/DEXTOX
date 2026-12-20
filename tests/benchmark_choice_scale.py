"""Reproducible synthetic scale/parallel benchmark; no external model requests."""
import json
import os
import platform
import sys
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path
from statistics import mean,median
from time import perf_counter

os.environ["DEXTOX_DEMO"]="1"
sys.path.insert(0,str(Path(__file__).resolve().parents[1]))
import app as backend
from fastapi.testclient import TestClient

P={"Authorization":"Bearer demo-patient"}
C={"Authorization":"Bearer demo-caregiver"}
def distribution(samples):
    ordered=sorted(samples)
    return dict(mean_ms=round(mean(samples),3),median_ms=round(median(samples),3),
        p95_ms=round(ordered[max(0,__import__('math').ceil(len(samples)*.95)-1)],3),
        p99_ms=round(ordered[max(0,__import__('math').ceil(len(samples)*.99)-1)],3))

print(json.dumps(dict(environment=dict(python=platform.python_version(),os=platform.platform(),cpu=platform.processor()),
    transport="in-process FastAPI TestClient",warmups=2,sequential_requests=12,parallel_requests=8,concurrency=4,
    llm="disabled; latency not measured",notes="p95/p99 are nearest-rank; small samples are not production SLOs")))
for size in (20,100,500,1000):
    with TestClient(backend.app) as client:
        response=client.post("/api/intelligence/choice",headers=C,json=dict(title="Synthetic catalog",source="Fictional benchmark",
            approved=True,visible=True,options=[dict(label=f"Item {i}",reason="Approved synthetic option",contexts=["indoors"],priority=i%5,
                allowed=i%11!=0,available=i%13!=0) for i in range(size)]))
        assert response.status_code==200,response.text
        identity=response.json()["id"]
        def request():
            start=perf_counter()
            result=client.post("/api/intelligence/recommend",headers=P,json=dict(choice_id=identity,context="indoors",review_required=True))
            return (perf_counter()-start)*1000,result
        for _ in range(2):
            assert request()[1].status_code==200
        timings=[]
        stages={key:[] for key in ("choice_source_context_ms","choice_filter_ms","choice_rank_ms","choice_source_sql_ms")}
        errors=fallbacks=0
        for _ in range(12):
            before=dict(backend.store.operation_metrics.get("demo",{}))
            elapsed,response=request()
            after=dict(backend.store.operation_metrics.get("demo",{}))
            timings.append(elapsed)
            errors+=response.status_code!=200
            if response.status_code==200:
                assert len(response.json()["options"])<=2
                fallbacks+=response.json()["llm_status"]=="deterministic_fallback"
            for key in stages:
                stages[key].append(after.get(key,0)-before.get(key,0))
        with ThreadPoolExecutor(max_workers=4) as pool:
            parallel=list(pool.map(lambda _:request(),range(8)))
        print(json.dumps(dict(candidates=size,api_and_complete_deterministic=distribution(timings),
            stages={k:distribution(v) for k,v in stages.items()},parallel_api=distribution([r[0] for r in parallel]),
            errors=errors+sum(r[1].status_code!=200 for r in parallel),
            deterministic_fallbacks=fallbacks,error_denominator=20,model_requests=0)))
