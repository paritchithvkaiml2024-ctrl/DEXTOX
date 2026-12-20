"""Fictional Phase 04 API acceptance; no real model or external delivery claims."""
import os
import tempfile
import time
import unittest
from concurrent.futures import ThreadPoolExecutor
from unittest.mock import patch, AsyncMock

os.environ["DEXTOX_DEMO"] = "1"
import app as backend
from fastapi.testclient import TestClient
from cryptography.fernet import Fernet
from memory import Store

P = {"Authorization": "Bearer demo-patient"}
C = {"Authorization": "Bearer demo-caregiver"}
FLAGS = dict(source="Fictional caregiver", approved=True, visible=True, active=True)
CHOICE = dict(FLAGS, title="Clothing", options=[
    dict(label="Blue shirt", reason="Approved favourite", contexts=["warm"], priority=1),
    dict(label="White shirt", reason="Approved alternative", contexts=["indoors"]),
    dict(label="Blocked", reason="Not permitted", allowed=False, priority=10)])
CONTACT = dict(FLAGS, name="Care team")


class IntelligenceTests(unittest.TestCase):
    def setUp(self):
        self.client = self.enterContext(TestClient(backend.app))

    def post(self, path, body, role=P, status=200):
        response = self.client.post("/api/intelligence/" + path, headers=role, json=body)
        self.assertEqual(response.status_code, status, response.text)
        return response.json()

    def test_choice_constraints_ranking_feedback_selection(self):
        choice = self.post("choice", CHOICE, C)
        run = self.post("recommend", dict(choice_id=choice["id"], context="warm"))
        self.assertEqual(len(run["options"]), 2)
        self.assertEqual(run["options"][0]["label"], "Blue shirt")
        self.assertEqual(run["status"], "pending")
        self.post(f"choices/{run['id']}/select", dict(option=2), status=422)
        self.post(f"choices/{run['id']}/select", dict(option=0, feedback="like"))
        self.post(f"choices/{run['id']}/select", dict(option=1), status=409)
        learned = self.post("recommend", dict(choice_id=choice["id"]))
        self.assertEqual(learned["options"][0]["feedback_adjustment"], 1)
        self.post(f"choices/{learned['id']}/select", dict(option=None))
        stale = self.post("recommend", dict(choice_id=choice["id"]))
        self.client.put("/api/intelligence/choice/" + choice["id"], headers=C, json=CHOICE)
        self.post(f"choices/{stale['id']}/select", dict(option=0), status=409)
        self.post("choice", CHOICE, status=403)

    def test_message_confirmation_cancellation_expiry_and_concurrent_send(self):
        contact = self.post("contact", CONTACT, C)
        draft = self.post("drafts", dict(contact_id=contact["id"], text="Please bring my book."))
        self.assertEqual(self.client.get("/api/intelligence/messages", headers=C).json()["messages"], [])
        path = f"messages/{draft['id']}/actions"
        with ThreadPoolExecutor(max_workers=2) as pool:
            results = list(pool.map(lambda _: self.client.post("/api/intelligence/" + path,
                headers=P, json=dict(action="confirm", version=1)), range(2)))
        self.assertEqual([r.status_code for r in results], [200, 200])
        inbox = self.client.get("/api/intelligence/messages", headers=C).json()["messages"]
        self.assertEqual(len(inbox), 1)
        self.assertEqual(inbox[0]["delivery"], "in_app_caregiver_inbox")
        events = [e for e in backend.store.events_structured("demo") if e["action"] == "message_confirm"]
        self.assertEqual(len(events), 1)
        other = self.post("drafts", dict(contact_id=contact["id"], text="Another message"))
        self.post(f"messages/{other['id']}/actions", dict(action="cancel", version=1))
        self.post(f"messages/{other['id']}/actions", dict(action="confirm", version=1), status=409)
        expired = self.post("drafts", dict(contact_id=contact["id"], text="Expiry check"))
        with patch("intelligence.time.time", return_value=time.time() + 301):
            self.post(f"messages/{expired['id']}/actions", dict(action="confirm", version=1), status=409)
        self.post(f"messages/{expired['id']}/actions", dict(action="confirm", version=9), status=409)

    def test_scope_revocation_persistence_encryption_and_roles(self):
        directory = self.enterContext(tempfile.TemporaryDirectory())
        key = Fernet.generate_key()
        self.enterContext(patch.object(backend, "store", Store(directory, key, 90)))
        contact = self.post("contact", CONTACT, C)
        draft = self.post("drafts", dict(contact_id=contact["id"], text="Private fictional message"))
        backend.store = Store(directory, key, 90)
        self.assertEqual(len(self.client.get("/api/intelligence/messages", headers=P).json()["messages"]), 1)
        self.assertNotIn(b"Private fictional message", backend.store.path.read_bytes())
        self.assertNotIn("Private fictional message", str(backend.store.events_structured("demo")))
        self.client.put("/api/intelligence/contact/" + contact["id"], headers=C, json=dict(CONTACT, approved=False))
        self.post(f"messages/{draft['id']}/actions", dict(action="confirm", version=1), status=404)
        self.post("drafts", dict(contact_id=contact["id"], text="hello"), C, 403)
        with patch.object(backend, "accounts", {"other": {"patient": "other-p", "caregiver": "other-c"}}):
            headers = {"Authorization": "Bearer other-p"}
            self.assertEqual(self.client.get("/api/intelligence/catalog", headers=headers).json()["contact"], [])
            self.post(f"messages/{draft['id']}/actions", dict(action="confirm", version=1), headers, 404)

    def test_structured_drafting_fails_closed(self):
        contact = self.post("contact", CONTACT, C)
        with patch.dict(os.environ, {"GROQ_API_KEY": ""}):
            self.post("drafts", dict(contact_id=contact["id"], text="hello", use_llm=True), status=503)
        response = unittest.mock.Mock()
        response.raise_for_status.return_value = None
        response.json.return_value = {"choices": [{"message": {"content": '{"intent":"request","spans":["invented fact"]}'}}]}
        mock_client = AsyncMock()
        mock_client.__aenter__.return_value.post.return_value = response
        with patch.dict(os.environ, {"GROQ_API_KEY": "fictional"}), patch.object(backend.httpx, "AsyncClient", return_value=mock_client):
            self.post("drafts", dict(contact_id=contact["id"], text="hello", use_llm=True), status=502)
            response.json.return_value = {"choices": [{"message": {"content": '{"intent":"request","spans":["hello"]}'}}]}
            draft = self.post("drafts", dict(contact_id=contact["id"], text="hello", use_llm=True))
            self.assertEqual(draft["text"], "hello")
            self.assertEqual(draft["intent"], "request")

    def test_approved_presentation_reuses_guidance(self):
        definition = dict(FLAGS, title="Simple information", steps=[dict(text="Read the approved card.",
            simple="Read the card.", help="Read one line on the approved card.")])
        activity = self.client.post("/api/activities", headers=C, json=definition).json()
        self.client.put("/api/assistance-preference", headers=P, json=dict(level="concise", large_text=True))
        session = self.client.post("/api/activity-sessions", headers=P, json={"activity_id":activity["id"]}).json()
        self.assertTrue(session["large_text"])
        self.assertEqual(session["instruction"], "Read the card.")
        self.assertEqual(session["confirmed_steps"], 0)
        definition["steps"][0].update(image="/assets/pictures/missing.png", image_alt="Missing picture")
        self.assertEqual(self.client.post("/api/activities", headers=C, json=definition).status_code, 422)
        definition["steps"][0]["image"] = "https://example.com/tracker.png"
        self.assertEqual(self.client.post("/api/activities", headers=C, json=definition).status_code, 422)
