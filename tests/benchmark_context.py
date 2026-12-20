"""Local synthetic context latency; not a production or model-quality benchmark."""
import json
import os
import platform
import sys
from pathlib import Path
from statistics import mean, median
from time import perf_counter

os.environ["DEXTOX_DEMO"] = "1"
sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from app import app
from fastapi.testclient import TestClient

patient = {"Authorization": "Bearer demo-patient"}
caregiver = {"Authorization": "Bearer demo-caregiver"}
with TestClient(app) as client:
    for index in range(20):
        result = client.post("/api/memories", headers=caregiver, json=dict(
            subject=f"Fictional item {index}", description=f"Approved synthetic fact {index}.",
            category="object", approved=True, visible=True))
        assert result.status_code == 201, result.text
    for index in range(10):
        result = client.post("/api/activities", headers=caregiver, json=dict(
            title=f"Fictional task {index}", source="Synthetic benchmark", approved=True, visible=True,
            steps=[dict(text="Read the fictional card."), dict(text="Close the fictional box.")]))
        assert result.status_code == 201, result.text
        assert client.post("/api/activity-sessions", headers=patient,
                           json={"activity_id":result.json()["id"]}).status_code == 200
    for _ in range(5):
        assert client.get("/api/context", headers=patient).status_code == 200
    elapsed = []
    for _ in range(50):
        started = perf_counter()
        result = client.get("/api/context", headers=patient)
        elapsed.append((perf_counter() - started) * 1000)
        assert result.status_code == 200, result.text
        assert len(result.json()["active_tasks"]) == 10
    ordered = sorted(elapsed)
    print(json.dumps(dict(python=platform.python_version(), os=platform.platform(),
        cpu=platform.processor(), transport="in-process FastAPI TestClient", schema=6,
        approved_memories=22, active_sessions=10, warmups=5, queries=50,
        average_ms=round(mean(elapsed),3), median_ms=round(median(elapsed),3),
        p95_ms=round(ordered[47],3), maximum_ms=round(max(elapsed),3))))
