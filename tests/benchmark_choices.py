"""Synthetic deterministic recommendation latency, excluding external model calls."""
import json
import os
import platform
import sys
from pathlib import Path
from statistics import mean, median
from time import perf_counter

os.environ["DEXTOX_DEMO"]="1"
sys.path.insert(0,str(Path(__file__).resolve().parents[1]))
from app import app
from fastapi.testclient import TestClient

with TestClient(app) as client:
    patient={"Authorization":"Bearer demo-patient"}
    response=client.post("/api/intelligence/choice",headers={"Authorization":"Bearer demo-caregiver"},json=dict(
        title="Fictional clothing",category="clothing",source="Synthetic caregiver",approved=True,visible=True,
        options=[dict(label=f"Fictional shirt {i}",reason="Approved synthetic option",contexts=["indoors"],priority=i%5) for i in range(20)]))
    assert response.status_code==200,response.text
    identity=response.json()["id"]
    for _ in range(5):
        assert client.post("/api/intelligence/recommend",headers=patient,json={"choice_id":identity}).status_code==200
    elapsed=[]
    for _ in range(50):
        started=perf_counter()
        response=client.post("/api/intelligence/recommend",headers=patient,json={"choice_id":identity,"context":"indoors"})
        elapsed.append((perf_counter()-started)*1000)
        assert response.status_code==200,response.text
        assert len(response.json()["options"])==2
    print(json.dumps(dict(python=platform.python_version(),os=platform.platform(),cpu=platform.processor(),
        transport="in-process FastAPI TestClient",candidate_count=20,warmups=5,queries=50,
        average_ms=round(mean(elapsed),3),median_ms=round(median(elapsed),3),
        p95_ms=round(sorted(elapsed)[47],3),maximum_ms=round(max(elapsed),3))))
