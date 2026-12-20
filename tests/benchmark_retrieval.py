"""Repeatable local API-turn latency benchmark with fictional relationship records."""
import os
import sys
from pathlib import Path
from statistics import mean
from time import perf_counter

os.environ["DEXTOX_DEMO"] = "1"
sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from app import app
from fastapi.testclient import TestClient

caregiver = {"Authorization": "Bearer demo-caregiver"}
patient = {"Authorization": "Bearer demo-patient"}
with TestClient(app) as client:
    for index in range(50):
        response = client.post("/api/relationships", headers=caregiver, json={
            "subject": f"Fictional item {index}", "predicate": "stored in",
            "object": f"Fictional shelf {index}", "source": "Synthetic benchmark",
            "approved": True, "visible": True,
        })
        assert response.status_code == 201, response.text
    elapsed = []
    for index in range(100):
        start = perf_counter()
        response = client.post("/api/turn", headers=patient,
                               json={"message": f"Where is Fictional item {index % 50}?"})
        elapsed.append((perf_counter() - start) * 1000)
        assert response.status_code == 200, response.text
        assert response.json()["sources"]
    print(f"records=50 queries=100 average_ms={mean(elapsed):.3f} maximum_ms={max(elapsed):.3f}")
