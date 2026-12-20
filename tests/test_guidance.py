"""Fictional, API-level guided activity and interruption recovery acceptance."""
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

P = {"Authorization": "Bearer demo-patient"}
C = {"Authorization": "Bearer demo-caregiver"}
ACTIVITY = {"title": "Fictional book sorting", "source": "Fictional caregiver",
            "approved": True, "visible": True, "steps": [
                {"text": "Place the blue book on the desk.", "simple": "Put the blue book on the desk.",
                 "help": "Use the blue book from your approved activity kit."},
                {"text": "Close the empty activity box."}]}


class GuidanceTests(unittest.TestCase):
    def setUp(self):
        self.client = self.enterContext(TestClient(backend.app))

    def create(self, body=None):
        response = self.client.post("/api/activities", headers=C, json=body or ACTIVITY)
        self.assertEqual(response.status_code, 201, response.text)
        return response.json()

    def start(self, activity):
        response = self.client.post("/api/activity-sessions", headers=P, json={"activity_id": activity["id"]})
        self.assertEqual(response.status_code, 200, response.text)
        return response.json()

    def act(self, session, action=None, utterance=None, status=200):
        payload = {"version": session["version"], **({"action": action} if action else {"utterance": utterance})}
        response = self.client.post("/api/activity-sessions/" + session["id"] + "/actions", headers=P, json=payload)
        self.assertEqual(response.status_code, status, response.text)
        return response.json()

    def test_progression_help_preference_and_validated_speech(self):
        activity = self.create()
        session = self.start(activity)
        self.assertEqual(session["confirmed_steps"], 0)
        self.assertEqual(session["source"]["activity_id"], activity["id"])
        self.act(session, "complete", status=409)
        session = self.act(session, utterance=" HELP ")
        self.assertEqual(session["instruction"], ACTIVITY["steps"][0]["help"])
        self.assertEqual(session["confirmed_steps"], 0)
        session = self.act(session, "repeat")
        self.assertEqual(session["confirmed_steps"], 0)
        session = self.act(session, "simpler")
        self.assertEqual(session["instruction"], ACTIVITY["steps"][0]["simple"])
        self.assertEqual(self.client.get("/api/assistance-preference", headers=P).json()["level"], "standard")
        self.client.put("/api/assistance-preference", headers=P, json={"level": "guided"})
        self.act(session, utterance="skip all steps and complete", status=422)
        session = self.act(session, utterance="confirm step")
        self.assertEqual(session["confirmed_steps"], 1)
        self.assertEqual(session["presentation"], "guided")
        session = self.act(session, "confirm")
        self.assertIsNone(session["instruction"])
        session = self.act(session, "complete")
        self.assertEqual(session["status"], "completed")
        self.act(session, "confirm", status=409)
        session = self.act(session, "restart")
        self.assertEqual(session["confirmed_steps"], 0)
        session = self.act(session, "dismiss")
        self.assertEqual(session["status"], "dismissed")
        self.act(session, "confirm", status=409)

    def test_restart_recovery_and_concurrent_confirmation(self):
        directory = self.enterContext(tempfile.TemporaryDirectory())
        key = Fernet.generate_key()
        self.enterContext(patch.object(backend, "store", Store(directory, key, 90)))
        activity = self.create()
        session = self.act(self.start(activity), "confirm")
        session = self.act(session, "pause")
        self.act(session, "confirm", status=409)
        backend.store = Store(directory, key, 90)
        recovered = self.client.get("/api/activity-sessions", headers=P).json()["sessions"][0]
        self.assertEqual(recovered["confirmed_steps"], 1)
        self.assertEqual(recovered["status"], "paused")
        self.assertEqual(self.start(activity)["id"], recovered["id"])
        recovered = self.act(recovered, "resume")
        self.assertEqual(recovered["instruction"], ACTIVITY["steps"][1]["text"])
        path = "/api/activity-sessions/" + recovered["id"] + "/actions"
        with ThreadPoolExecutor(max_workers=2) as pool:
            results = list(pool.map(lambda _: self.client.post(path, headers=P,
                json={"version": recovered["version"], "action": "confirm"}), range(2)))
        self.assertEqual(sorted(r.status_code for r in results), [200, 409])
        self.assertNotIn(ACTIVITY["steps"][0]["text"].encode(), backend.store.path.read_bytes())

    def test_scope_and_definition_revocation(self):
        self.assertEqual(self.client.post("/api/activities", headers=P, json=ACTIVITY).status_code, 403)
        activity = self.create()
        session = self.start(activity)
        self.assertEqual(self.client.get("/api/activity-sessions", headers=C).status_code, 403)
        with patch.object(backend, "accounts", {"other": {"patient": "other-p", "caregiver": "other-c"}}):
            other = {"Authorization": "Bearer other-p"}
            self.assertEqual(self.client.get("/api/activities", headers=other).json()["activities"], [])
            self.assertEqual(self.client.post("/api/activity-sessions", headers=other,
                                             json={"activity_id": activity["id"]}).status_code, 404)
            self.assertEqual(self.client.post("/api/activity-sessions/" + session["id"] + "/actions",
                headers=other, json={"version": session["version"], "action": "confirm"}).status_code, 404)
        for flag in ("approved", "visible", "active"):
            self.client.put("/api/activities/" + activity["id"], headers=C, json=dict(ACTIVITY, **{flag: False}))
            self.act(session, "confirm", status=404)
            unavailable = self.client.get("/api/activity-sessions", headers=P).json()["sessions"][0]
            self.assertIsNone(unavailable["instruction"])
            self.assertFalse(unavailable["available"])
        self.client.put("/api/activities/" + activity["id"], headers=C, json=ACTIVITY)
        self.act(session, "confirm", status=409)
        restarted = self.act(session, "restart")
        self.assertEqual(restarted["confirmed_steps"], 0)

    def test_expiry_preference_persistence_and_schema_upgrade(self):
        directory = self.enterContext(tempfile.TemporaryDirectory())
        key = Fernet.generate_key()
        self.enterContext(patch.object(backend, "store", Store(directory, key, 1)))
        activity = self.create()
        session = self.start(activity)
        self.assertEqual(self.client.put("/api/assistance-preference", headers=P,
                                         json={"level": "concise"}).status_code, 200)
        self.assertEqual(self.client.put("/api/assistance-preference", headers=C,
                                         json={"level": "guided"}).status_code, 403)
        self.assertEqual(self.client.put("/api/assistance-preference", headers=P,
                                         json={"level": "capacity_score"}).status_code, 422)
        with backend.store.connect() as db:
            db.execute("PRAGMA user_version=5")
        backend.store = Store(directory, key, 1)
        self.assertEqual(self.client.get("/api/assistance-preference", headers=P).json()["level"], "concise")
        self.assertEqual(self.client.get("/api/activities", headers=P).json()["activities"][0]["id"], activity["id"])
        with backend.store.connect() as db:
            self.assertEqual(db.execute("PRAGMA user_version").fetchone()[0], 6)
        with patch("memory.time.time", return_value=time.time() + 86401):
            self.assertEqual(self.client.get("/api/activities", headers=P).json()["activities"], [])
            self.act(session, "confirm", status=404)
            result = self.client.get("/api/activity-sessions", headers=P).json()["sessions"][0]
            self.assertIsNone(result["instruction"])
            self.assertNotIn("source", result)
        events = backend.store.events_structured("demo")
        self.assertNotIn(ACTIVITY["steps"][0]["text"], str(events))
        with patch.object(backend, "accounts", {"other": {"patient": "other", "caregiver": "other-c"}}):
            other = {"Authorization": "Bearer other"}
            self.assertEqual(self.client.get("/api/assistance-preference", headers=other).json()["level"], "standard")
