"""Phase 04A context API gates using fictional data and real SQLite transactions."""
import os
import tempfile
import time
import unittest
from concurrent.futures import ThreadPoolExecutor
from unittest.mock import patch

os.environ["DEXTOX_DEMO"] = "1"
import app as backend
from context_engine import ContextRepository
from cryptography.fernet import Fernet
from fastapi.testclient import TestClient
from memory import Store

P = {"Authorization": "Bearer demo-patient"}
C = {"Authorization": "Bearer demo-caregiver"}
ACTIVITY = dict(title="Fictional sorting", source="Approved fictional source", approved=True, visible=True,
                steps=[dict(text="Place the book."), dict(text="Close the box.")])


class ContextTests(unittest.TestCase):
    def setUp(self):
        self.client = self.enterContext(TestClient(backend.app))

    def snapshot(self, **params):
        response = self.client.get("/api/context", headers=P, params=params)
        self.assertEqual(response.status_code, 200, response.text)
        return response.json()

    def start(self):
        activity = self.client.post("/api/activities", headers=C, json=ACTIVITY).json()
        session = self.client.post("/api/activity-sessions", headers=P, json={"activity_id":activity["id"]}).json()
        return activity, session

    def validate(self, snapshot, expected=200, headers=P):
        response = self.client.post("/api/context/validate", headers=headers,
                                    json={"snapshot_token":snapshot["snapshot_token"]})
        self.assertEqual(response.status_code, expected, response.text)
        return response.json()

    def test_missing_context_defaults_and_read_only_freshness(self):
        result = self.snapshot()
        self.assertIsNone(result["active_task"])
        self.assertEqual(result["paused_tasks"], [])
        self.assertEqual(result["preferences"]["level"], "standard")
        self.assertEqual(result["valid_until"] - result["generated_at"], 60)
        self.assertFalse(self.validate(result)["action_authorized"])
        self.validate(result)  # Context audits do not themselves stale the snapshot.
        self.assertEqual(self.client.get("/api/context", headers=C).status_code, 200)
        self.assertEqual(self.client.get("/api/activity-sessions", headers=P).json()["sessions"], [])
        self.assertEqual(self.client.get("/api/context", headers=P, params={"expected_version":1}).status_code, 422)

    def test_interruption_restart_and_version_protection(self):
        directory = self.enterContext(tempfile.TemporaryDirectory())
        key = Fernet.generate_key()
        self.enterContext(patch.object(backend, "store", Store(directory, key, 90)))
        _, session = self.start()
        initial = self.snapshot(session_id=session["id"], expected_version=1)
        self.assertEqual(initial["active_task"]["current_step"], 1)
        for action in ("confirm", "pause"):
            session = self.client.post(f"/api/activity-sessions/{session['id']}/actions", headers=P,
                json={"version":session["version"], "action":action}).json()
        backend.store = Store(directory, key, 90)
        paused = self.snapshot()
        self.assertIsNone(paused["active_task"])
        self.assertEqual(paused["paused_tasks"][0]["last_confirmed_step"], 1)
        self.assertIsNone(paused["paused_tasks"][0]["instruction"])
        self.validate(initial, 409)
        self.assertEqual(self.client.get("/api/context", headers=P,
            params={"session_id":session["id"], "expected_version":1}).status_code, 409)
        self.assertNotIn(ACTIVITY["title"].encode(), backend.store.path.read_bytes())

    def test_scope_credentials_tampering_and_expiry(self):
        _, session = self.start()
        result = self.snapshot()
        self.assertEqual(self.client.get("/api/context").status_code, 401)
        with patch.object(backend, "accounts", {"other": {"patient":"other-p", "caregiver":"other-c"}}):
            other = {"Authorization":"Bearer other-p"}
            self.assertEqual(self.client.get("/api/context", headers=other).json()["approved_information"], [])
            self.assertEqual(self.client.get("/api/context", headers=other,
                             params={"session_id":session["id"]}).status_code, 404)
            self.validate(result, 409, other)
        self.validate(dict(snapshot_token=result["snapshot_token"][:-3] + "bad"), 409)
        with patch("context_engine.time.time", return_value=time.time() + 61):
            self.validate(result, 409)
        with patch.object(backend, "accounts", {"demo": {"patient": {"token":"demo-patient", "expires_at":0}, "caregiver":"demo-caregiver"}}):
            self.assertEqual(self.client.get("/api/context", headers=P).status_code, 401)
        backend.store.revoke_token("demo-patient", "demo", "patient")
        self.assertEqual(self.client.get("/api/context", headers=P).status_code, 401)

    def test_source_revocation_expiry_preferences_and_privacy(self):
        activity, _ = self.start()
        before = self.snapshot()
        self.client.put("/api/activities/" + activity["id"], headers=C, json=dict(ACTIVITY, approved=False))
        revoked = self.snapshot()
        self.assertEqual(revoked["active_tasks"], [])
        self.assertNotIn(ACTIVITY["title"], str(revoked["unavailable_sessions"]))
        self.validate(before, 409)
        current = self.snapshot()
        self.client.put("/api/assistance-preference", headers=P, json={"level":"concise", "large_text":True})
        self.validate(current, 409)
        self.assertTrue(self.snapshot()["preferences"]["large_text"])
        with patch("context_engine.time.time", return_value=time.time() + backend.store.retention + 1):
            self.assertEqual(self.snapshot()["approved_information"], [])
        events = str(backend.store.events_structured("demo"))
        self.assertNotIn(before["snapshot_token"], events)
        self.assertNotIn(ACTIVITY["steps"][0]["text"], events)

    def test_multiple_sessions_and_concurrent_confirmation(self):
        _, first = self.start()
        self.start()
        multiple = self.snapshot()
        self.assertTrue(multiple["selection_required"])
        self.assertIsNone(multiple["active_task"])
        self.assertEqual(len(multiple["active_tasks"]), 2)
        selected = self.snapshot(session_id=first["id"])
        def confirm():
            return self.client.post(f"/api/activity-sessions/{first['id']}/actions", headers=P,
                json={"version":1, "action":"confirm"}).status_code
        with ThreadPoolExecutor(max_workers=3) as pool:
            futures = [pool.submit(confirm), pool.submit(confirm), pool.submit(self.snapshot)]
            results = [f.result() for f in futures]
        self.assertEqual(sorted(results[:2]), [200,409])
        self.assertIn(results[2]["active_tasks"][0]["confirmed_steps"], (0,1))
        self.validate(selected, 409)

    def test_context_database_failure_is_sanitized(self):
        import sqlite3
        with patch.object(ContextRepository, "collect", side_effect=sqlite3.OperationalError("private path")):
            response = self.client.get("/api/context", headers=P)
        self.assertEqual(response.status_code, 503)
        self.assertNotIn("private path", response.text)

    def test_pending_schedule_source_gates_and_recent_interactions(self):
        memory_data = dict(subject="Fictional appointment", description="Approved library visit.",
                           category="reminder", approved=True, visible=True)
        memory = self.client.post("/api/memories", headers=C, json=memory_data).json()
        reminder = self.client.post("/api/reminders", headers=C, json=dict(title="Fictional visit",
            due_at="2030-01-01T10:00:00+00:00", approved=True, visible=True,
            source_memory_id=memory["id"])).json()
        self.client.put("/api/assistance-preference", headers=P, json={"level":"guided"})
        before = self.snapshot()
        self.assertEqual(before["scheduled_activities"][0]["id"], reminder["id"])
        self.assertIn("assistance_preference", [e["action"] for e in before["recent_interactions"]])
        self.assertTrue(all(set(e) == {"action", "timestamp"} for e in before["recent_interactions"]))
        self.client.put("/api/memories/" + memory["id"], headers=C, json=dict(memory_data, visible=False))
        self.assertEqual(self.snapshot()["scheduled_activities"], [])
        self.validate(before, 409)


if __name__ == "__main__":
    unittest.main()
