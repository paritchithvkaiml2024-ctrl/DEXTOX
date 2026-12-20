"""API acceptance tests using fictional reminders and temporary encrypted SQLite."""
import os
import tempfile
import time
import unittest
from concurrent.futures import ThreadPoolExecutor
from unittest.mock import patch

os.environ["DEXTOX_DEMO"] = "1"
import app as backend
from fastapi.testclient import TestClient
from cryptography.fernet import Fernet
from memory import Store

PATIENT = {"Authorization": "Bearer demo-patient"}
CAREGIVER = {"Authorization": "Bearer demo-caregiver"}
BODY = {"title": "Fictional library visit", "due_at": "2026-01-01T10:00:00+05:30",
        "approved": True, "visible": True}


class AssistanceTests(unittest.TestCase):
    def setUp(self):
        self.client = self.enterContext(TestClient(backend.app))

    def create(self, body=None):
        response = self.client.post("/api/reminders", headers=CAREGIVER, json=body or BODY)
        self.assertEqual(response.status_code, 201, response.text)
        return response.json()

    def test_lifecycle_and_validation(self):
        self.assertEqual(self.client.post("/api/reminders", headers=PATIENT, json=BODY).status_code, 403)
        self.assertEqual(self.client.post("/api/reminders", headers=CAREGIVER,
            json=dict(BODY, due_at="2026-01-01T10:00:00")).status_code, 422)
        item = self.create()
        listed = self.client.get("/api/reminders", headers=PATIENT).json()["reminders"]
        self.assertEqual(len(listed), 1)
        self.assertTrue(listed[0]["overdue"])
        path = "/api/reminders/" + item["id"]
        changed = self.client.put(path, headers=CAREGIVER, json=dict(BODY, title="Fictional museum visit"))
        self.assertEqual(changed.status_code, 200, changed.text)
        self.assertEqual(self.client.post(path + "/complete", headers=PATIENT).json()["status"], "completed")
        self.assertEqual(self.client.post(path + "/cancel", headers=CAREGIVER).status_code, 409)
        self.assertEqual(self.client.put(path, headers=PATIENT, json=BODY).status_code, 403)
        self.assertEqual(self.client.delete(path, headers=PATIENT).status_code, 403)
        self.assertEqual(self.client.delete(path, headers=CAREGIVER).status_code, 204)
        second = self.create()
        self.assertEqual(self.client.post("/api/reminders/" + second["id"] + "/cancel",
                                         headers=CAREGIVER).json()["status"], "cancelled")
        actions = [e["action"] for e in backend.store.events_structured("demo")]
        for action in ("create", "edit", "complete", "cancel", "delete"):
            self.assertIn("reminder_" + action, actions)
        self.assertNotIn(BODY["title"], str(backend.store.events_structured("demo")))

    def test_restart_polling_and_concurrent_completion(self):
        directory = self.enterContext(tempfile.TemporaryDirectory())
        key = Fernet.generate_key()
        self.enterContext(patch.object(backend, "store", Store(directory, key, 1)))
        item = self.create()
        vote = {"reminder_id": item["id"], "version": 1, "kind": "reminder", "value": "helpful"}
        self.assertEqual(self.client.post("/api/feedback", headers=PATIENT, json=vote).status_code, 200)
        with backend.store.connect() as db:
            self.assertEqual(db.execute("PRAGMA user_version").fetchone()[0], 6)
        backend.store = Store(directory, key, 1)  # Simulated backend persistence boundary.
        self.assertEqual(self.client.get("/api/feedback", headers=CAREGIVER).json()["feedback"][0]["value"], "helpful")
        for _ in range(3):
            self.assertEqual(len(self.client.get("/api/reminders", headers=PATIENT).json()["reminders"]), 1)
            self.assertEqual(len(self.client.get("/api/suggestions", headers=PATIENT).json()["suggestions"]), 1)
        path = "/api/reminders/" + item["id"] + "/complete"
        with ThreadPoolExecutor(max_workers=4) as pool:
            responses = list(pool.map(lambda _: self.client.post(path, headers=PATIENT), range(8)))
        self.assertTrue(all(r.status_code == 200 for r in responses))
        events = [e for e in backend.store.events_structured("demo") if e["action"] == "reminder_complete"]
        self.assertEqual(len(events), 1)
        self.assertNotIn(BODY["title"].encode(), backend.store.path.read_bytes())
        with patch("memory.time.time", return_value=time.time() + 86401):
            backend.store.purge()
            self.assertEqual(len(backend.store.reminders("demo")), 1)  # Pending/terminal schedules aren't silently purged.

    def test_revoked_source_and_stale_feedback(self):
        memory_body = {"subject": "Fictional route", "description": "A fictional approved record.",
                       "category": "place", "approved": True, "visible": True}
        memory = self.client.post("/api/memories", headers=CAREGIVER, json=memory_body).json()
        item = self.create(dict(BODY, source_memory_id=memory["id"]))
        vote = {"reminder_id": item["id"], "version": 1, "kind": "reminder", "value": "incorrect"}
        for field in ("approved", "visible", "active"):
            self.client.put("/api/memories/" + memory["id"], headers=CAREGIVER,
                            json=dict(memory_body, **{field: False}))
            self.assertEqual(self.client.get("/api/suggestions", headers=PATIENT).json()["suggestions"], [])
            self.assertEqual(self.client.post("/api/feedback", headers=PATIENT, json=vote).status_code, 404)
            self.assertEqual(self.client.post("/api/reminders/" + item["id"] + "/complete", headers=PATIENT).status_code, 404)
        self.client.put("/api/memories/" + memory["id"], headers=CAREGIVER, json=memory_body)
        self.client.put("/api/reminders/" + item["id"], headers=CAREGIVER,
                        json=dict(BODY, source_memory_id=memory["id"]))
        self.assertEqual(self.client.post("/api/feedback", headers=PATIENT, json=vote).status_code, 409)
        with patch("memory.time.time", return_value=time.time() + backend.store.retention + 1):
            self.assertEqual(self.client.get("/api/suggestions", headers=PATIENT).json()["suggestions"], [])

    def test_feedback_suggestions_and_source_gates(self):
        memory = self.client.post("/api/memories", headers=CAREGIVER, json={
            "subject": "Library", "description": "Fictional visit record", "category": "place",
            "approved": True, "visible": True}).json()
        item = self.create(dict(BODY, source_memory_id=memory["id"]))
        suggestion = self.client.get("/api/suggestions", headers=PATIENT).json()["suggestions"][0]
        self.assertIn(memory["id"], suggestion["source_ids"])
        vote = {"reminder_id": item["id"], "version": item["version"], "kind": "suggestion", "value": "dismissed"}
        self.assertEqual(self.client.post("/api/feedback", headers=PATIENT, json=vote).status_code, 200)
        self.assertEqual(self.client.get("/api/suggestions", headers=PATIENT).json()["suggestions"], [])
        self.assertEqual(len(self.client.get("/api/feedback", headers=CAREGIVER).json()["feedback"]), 1)
        self.assertEqual(self.client.get("/api/feedback", headers=PATIENT).status_code, 403)
        self.assertEqual(self.client.post("/api/feedback", headers=PATIENT,
                                         json=dict(vote, reminder_id="missing")).status_code, 404)
        self.client.delete("/api/memories/" + memory["id"], headers=CAREGIVER)
        self.assertEqual(self.client.get("/api/reminders", headers=PATIENT).json()["reminders"], [])
        for field in ("approved", "visible", "active"):
            self.create(dict(BODY, **{field: False}))
        self.create(dict(BODY, expires_at="2020-01-01T00:00:00Z"))
        self.assertEqual(self.client.get("/api/suggestions", headers=PATIENT).json()["suggestions"], [])

    def test_account_isolation(self):
        item = self.create()
        with patch.object(backend, "accounts", {"other": {"patient": "other-p", "caregiver": "other-c"}}):
            patient = {"Authorization": "Bearer other-p"}
            caregiver = {"Authorization": "Bearer other-c"}
            self.assertEqual(self.client.get("/api/reminders", headers=patient).json()["reminders"], [])
            self.assertEqual(self.client.get("/api/suggestions", headers=patient).json()["suggestions"], [])
            path = "/api/reminders/" + item["id"]
            self.assertEqual(self.client.post(path + "/complete", headers=patient).status_code, 404)
            self.assertEqual(self.client.put(path, headers=caregiver, json=BODY).status_code, 404)
            self.assertEqual(self.client.delete(path, headers=caregiver).status_code, 404)
            self.assertEqual(self.client.post("/api/feedback", headers=patient, json={
                "reminder_id": item["id"], "version": 1, "kind": "reminder", "value": "helpful"}).status_code, 404)
