import os
import hashlib
import tempfile
import time
import unittest
from pathlib import Path
from unittest.mock import patch

os.environ["DEXTOX_DEMO"] = "1"
from app import app
from cryptography.fernet import Fernet
from fastapi.testclient import TestClient
from memory import Store
import app as backend

PATIENT = {"Authorization": "Bearer demo-patient"}
CAREGIVER = {"Authorization": "Bearer demo-caregiver"}
RECORD = {"subject": "Family album", "description": "The blue album holds family photos.",
          "category": "object", "visible": True, "approved": False}


class WorkflowTests(unittest.TestCase):
    def setUp(self):
        self.client = self.enterContext(TestClient(app))

    def ask(self, message, **extra):
        result = self.client.post("/api/turn", json={"message": message, **extra}, headers=PATIENT)
        self.assertEqual(result.status_code, 200, result.text)
        return result.json()

    def test_demo_and_repeat(self):
        answer = self.ask("Who is Jill?")
        self.assertIn("sister", answer["reply"])
        self.assertIn("Jill", self.ask("Repeat that", previous_id=answer["memory_id"])["reply"])
        self.assertIsNone(self.ask("Who is Avery?", previous_id=answer["memory_id"])["memory_id"])

    def test_caregiver_approval_revocation_and_delete(self):
        created = self.client.post("/api/memories", headers=CAREGIVER, json=RECORD)
        self.assertEqual(created.status_code, 201)
        record_id = created.json()["id"]
        path = f"/api/memories/{record_id}"
        self.assertIsNone(self.ask("Family album")["memory_id"])
        approved = dict(RECORD, approved=True)
        self.assertEqual(self.client.put(path, headers=CAREGIVER, json=approved).status_code, 200)
        self.assertEqual(self.ask("Family album")["memory_id"], record_id)
        revoked = dict(approved, visible=False)
        self.assertEqual(self.client.put(path, headers=CAREGIVER, json=revoked).status_code, 200)
        self.assertIsNone(self.ask("Repeat that", previous_id=record_id)["memory_id"])
        self.assertEqual(self.client.delete(path, headers=CAREGIVER).status_code, 204)
        dashboard = self.client.get("/api/caregiver", headers=CAREGIVER).json()
        self.assertIn("delete_memory", [entry[2] for entry in dashboard["audit"]])

    def test_roles(self):
        self.assertEqual(self.client.get("/api/caregiver").status_code, 401)
        self.assertEqual(self.client.get("/api/caregiver", headers=PATIENT).status_code, 403)
        self.assertEqual(self.client.post("/api/turn", json={"message": "Jill"}, headers=CAREGIVER).status_code, 403)

    def test_consent_and_camera_with_simulated_model(self):
        class Camera:
            def enroll(self, frame):
                return [1.0, 0.0]
            def inspect(self, frame, profiles):
                return profiles[0]["id"] if profiles else None, ["cup"], not profiles

        with patch("app.vision", Camera()):
            data = {"name": "Helen", "image": "synthetic", "consent": False}
            self.assertEqual(self.client.post("/api/profiles", headers=CAREGIVER, json=data).status_code, 422)
            profile = self.client.post("/api/profiles", headers=CAREGIVER, json=dict(data, consent=True))
            self.assertEqual(profile.status_code, 201)
            self.assertNotIn("embedding", profile.json())
            profile_id = profile.json()["id"]
            linked = dict(RECORD, subject="Helen", description="Helen visits on Mondays.",
                          category="person", profile_id=profile_id, approved=True)
            self.assertEqual(self.client.post("/api/memories", headers=CAREGIVER, json=linked).status_code, 201)
            self.assertIn("Helen", self.ask("Who is this?", frame="synthetic")["reply"])
            self.client.delete("/api/profiles/" + profile_id, headers=CAREGIVER)
            self.assertIsNone(self.ask("Who is this?", frame="synthetic")["memory_id"])
            self.assertIsNone(self.ask("Helen")["memory_id"])

    def test_multiple_candidates_require_clarification(self):
        second = dict(RECORD, subject="Second mug", aliases=["mug"], approved=True)
        self.client.post("/api/memories", headers=CAREGIVER, json=second)
        self.assertIn("few possibilities", self.ask("mug")["reply"])

    def test_relationship_approval_traversal_and_conflict(self):
        first = {"subject": "Jill", "predicate": "sister of", "object": "Maya",
                 "source": "Caregiver interview", "approved": True, "visible": True}
        second = {"subject": "Maya", "predicate": "visits", "object": "Garden",
                  "source": "Caregiver interview", "approved": False, "visible": True}
        created = self.client.post("/api/relationships", headers=CAREGIVER, json=first)
        self.assertEqual(created.status_code, 201, created.text)
        self.assertEqual(self.client.post("/api/relationships", headers=CAREGIVER, json=first).status_code, 409)
        hidden = self.client.post("/api/relationships", headers=CAREGIVER, json=second)
        self.assertEqual(hidden.status_code, 201, hidden.text)
        self.assertEqual(self.client.get("/api/relationships", params={"subject": "Jill"},
                                         headers=CAREGIVER).status_code, 403)
        result = self.client.get("/api/relationships", params={"subject": "Jill"}, headers=PATIENT)
        self.assertEqual([len(path) for path in result.json()["paths"]], [1])
        approved = dict(second, approved=True)
        self.assertEqual(self.client.put("/api/relationships/" + hidden.json()["id"],
                                         headers=CAREGIVER, json=approved).status_code, 200)
        result = self.client.get("/api/relationships", params={"subject": "Jill"}, headers=PATIENT)
        self.assertEqual([len(path) for path in result.json()["paths"]], [1, 2])
        self.client.delete("/api/relationships/" + created.json()["id"], headers=CAREGIVER)
        self.assertEqual(self.client.get("/api/relationships", params={"subject": "Jill"},
                                         headers=PATIENT).json()["paths"], [])

    def test_relationship_conversation_provenance_and_revocation(self):
        fact = {"subject": "Nora", "predicate": "visits on", "object": "Tuesday",
                "source": "Caregiver interview", "approved": True, "visible": True}
        response = self.client.post("/api/relationships", headers=CAREGIVER, json=fact)
        self.assertEqual(response.status_code, 201, response.text)
        record_id = response.json()["id"]
        answer = self.ask("When does Nora visit?")
        self.assertEqual(answer["sources"][0]["relationship_id"], record_id)
        source = answer["sources"][0]
        self.assertEqual(source["account_scope"], "demo")
        self.assertTrue(source["approved"] and source["valid"])
        self.assertGreater(source["expires_at"], source["created"])
        self.assertEqual(source["source_type"], "caregiver_input")
        self.assertIn("Tuesday", answer["reply"])
        self.assertIn("Tuesday", self.ask("When does she visit?", previous_id=record_id)["reply"])
        self.client.put("/api/relationships/" + record_id, headers=CAREGIVER,
                        json=dict(fact, approved=False))
        self.assertNotIn("Tuesday", self.ask("When does Nora visit?")["reply"])

    def test_object_event_missing_and_duplicate_names(self):
        facts = [
            ("Walking stick", "stored in", "Hall cupboard"),
            ("Appointment", "scheduled for", "Friday"),
            ("Ravi", "helps with", "Shopping"),
            ("Dr Ravi", "helps with", "Medication"),
        ]
        for subject, predicate, obj in facts:
            response = self.client.post("/api/relationships", headers=CAREGIVER,
                json={"subject": subject, "predicate": predicate, "object": obj,
                      "source": "Fictional caregiver", "approved": True, "visible": True})
            self.assertEqual(response.status_code, 201, response.text)
        self.assertIn("Hall cupboard", self.ask("Where is Walking stick?")["reply"])
        self.assertIn("Friday", self.ask("When is Appointment?")["reply"])
        self.assertTrue(self.ask("Who is Ravi?").get("needs_clarification", False)
                        or "few possibilities" in self.ask("Who is Ravi?")["reply"])
        self.assertNotIn("Hall cupboard", self.ask("Where is Unknown cane?")["reply"])

    def test_graph_conflict_and_unapproved_source(self):
        memory = self.client.post("/api/memories", headers=CAREGIVER, json=RECORD).json()
        fact = {"subject": "Nora", "predicate": "keeps medicine in", "object": "Kitchen",
                "source": "Caregiver", "approved": True, "visible": True,
                "source_memory_id": memory["id"]}
        linked = self.client.post("/api/relationships", headers=CAREGIVER, json=fact)
        self.assertEqual(linked.status_code, 201, linked.text)
        self.assertNotIn("Kitchen", self.ask("Where does Nora keep medicine?")["reply"])
        self.client.put("/api/memories/" + memory["id"], headers=CAREGIVER,
                        json=dict(RECORD, approved=True))
        self.assertIn("Kitchen", self.ask("Where does Nora keep medicine?")["reply"])
        conflict = dict(fact, predicate="stores medicine in", object="Bedroom")
        self.client.post("/api/relationships", headers=CAREGIVER, json=conflict)
        self.assertTrue(self.ask("Where does Nora keep medicine?")["needs_clarification"])
        self.client.delete("/api/memories/" + memory["id"], headers=CAREGIVER)
        self.assertNotIn("Kitchen", self.ask("Where does Nora keep medicine?")["reply"])

    def test_two_hop_conversation_provenance(self):
        first = {"subject": "Silver medicine", "predicate": "stored in", "object": "Blue cabinet",
                 "source": "Fictional caregiver", "approved": True, "visible": True}
        second = {"subject": "Blue cabinet", "predicate": "located in", "object": "North bedroom",
                  "source": "Fictional caregiver", "approved": True, "visible": True}
        ids = []
        for fact in (first, second):
            response = self.client.post("/api/relationships", headers=CAREGIVER, json=fact)
            self.assertEqual(response.status_code, 201, response.text)
            ids.append(response.json()["id"])
        answer = self.ask("Where is Silver medicine stored in North bedroom?")
        self.assertIn("North bedroom", answer["reply"])
        self.assertEqual([source["relationship_id"] for source in answer["sources"]], ids)
        for source in answer["sources"]:
            self.assertEqual(source["account_scope"], "demo")
            self.assertTrue(source["approved"] and source["valid"])
            self.assertGreater(source["expires_at"], source["created"])

    def test_expired_linked_memory_excluded_from_conversation(self):
        memory = self.client.post("/api/memories", headers=CAREGIVER,
            json=dict(RECORD, subject="Copper lantern", approved=True)).json()
        fact = {"subject": "Copper lantern", "predicate": "stored in", "object": "Red attic",
                "source": "Fictional caregiver", "approved": True, "visible": True,
                "source_memory_id": memory["id"]}
        linked = self.client.post("/api/relationships", headers=CAREGIVER, json=fact)
        self.assertEqual(linked.status_code, 201, linked.text)
        self.assertIn("Red attic", self.ask("Where is Copper lantern?")["reply"])
        midway = time.time() + backend.store.retention / 2
        with patch("memory.time.time", return_value=midway):
            refreshed = self.client.put("/api/relationships/" + linked.json()["id"],
                                        headers=CAREGIVER, json=fact)
            self.assertEqual(refreshed.status_code, 200, refreshed.text)
        future = time.time() + backend.store.retention + 2
        with patch("memory.time.time", return_value=future):
            answer = self.ask("Where is Copper lantern?")
            self.assertNotIn("Red attic", answer["reply"])
            self.assertFalse(answer.get("sources"))
            paths = self.client.get("/api/relationships", headers=PATIENT,
                                    params={"subject": "Copper lantern"}).json()["paths"]
            self.assertEqual(paths, [])


class StorageTests(unittest.TestCase):
    def test_persistence_isolation_and_expiry(self):
        key = Fernet.generate_key()
        with tempfile.TemporaryDirectory() as directory:
            store = Store(directory, key, 1)
            secret = "unique personal description"
            record = store.save("one", "memory", {"description": secret})
            store = Store(directory, key, 1)
            path = Path(directory) / "records.sqlite3"
            self.assertNotIn(secret.encode(), path.read_bytes())
            self.assertEqual(store.list("one", "memory")[0]["id"], record["id"])
            self.assertEqual(store.list("two", "memory"), [])
            self.assertFalse(store.delete("two", "memory", record["id"]))
            with patch("memory.time.time", return_value=time.time() + 86401):
                self.assertEqual(store.list("one", "memory"), [])
                store.purge()
            self.assertEqual(store.list("one", "memory"), [])


class IsolationTests(unittest.TestCase):
    def setUp(self):
        self.client = self.enterContext(TestClient(app))
        self.enterContext(patch.object(backend, "accounts", {
            "demo": {"patient": "demo-patient", "caregiver": "demo-caregiver"},
            "other": {"patient": "other-patient", "caregiver": "other-caregiver"},
        }))

    def test_direct_graph_multihop_and_caregiver_scope(self):
        other_patient = {"Authorization": "Bearer other-patient"}
        other_caregiver = {"Authorization": "Bearer other-caregiver"}
        memory = dict(RECORD, subject="Secret compass", description="Secret compass is in the study.",
                      approved=True)
        saved = self.client.post("/api/memories", headers=other_caregiver, json=memory)
        self.assertEqual(saved.status_code, 201)
        facts = [{"subject": "Secret compass", "predicate": "stored in", "object": "Study",
                  "source": "Caregiver", "approved": True, "visible": True,
                  "source_memory_id": saved.json()["id"]},
                 {"subject": "Study", "predicate": "located in", "object": "North wing",
                  "source": "Caregiver", "approved": True, "visible": True}]
        for fact in facts:
            self.assertEqual(self.client.post("/api/relationships", headers=other_caregiver,
                                              json=fact).status_code, 201)
        visible = self.client.get("/api/relationships", params={"subject": "Secret compass"},
                                  headers=other_patient).json()["paths"]
        self.assertEqual([len(path) for path in visible], [1, 2])
        hidden = self.client.get("/api/relationships", params={"subject": "Secret compass"},
                                 headers=PATIENT).json()["paths"]
        self.assertEqual(hidden, [])
        answer = self.client.post("/api/turn", headers=PATIENT,
                                  json={"message": "Where is Secret compass?"}).json()
        self.assertNotIn("Study", answer["reply"])
        dashboard = self.client.get("/api/caregiver", headers=CAREGIVER).json()
        self.assertNotIn(saved.json()["id"], [m["id"] for m in dashboard["memories"]])
        self.assertEqual(self.client.put("/api/memories/" + saved.json()["id"],
                                         headers=CAREGIVER, json=memory).status_code, 404)
        self.assertEqual(self.client.post("/api/relationships", headers=CAREGIVER,
                                          json=facts[0]).status_code, 422)


class FoundationTests(unittest.TestCase):
    def setUp(self):
        self.client = self.enterContext(TestClient(app))

    def test_rotation_metrics_and_expiry_audit(self):
        before = self.client.get("/api/metrics", headers=CAREGIVER).json()
        response = self.client.post("/api/token/rotate", headers=PATIENT)
        self.assertEqual(response.status_code, 200, response.text)
        raw = response.json()["token"]
        self.assertGreaterEqual(len(raw), 43)
        self.assertEqual(self.client.get("/api/session", headers=PATIENT).status_code, 401)
        rotated = {"Authorization": "Bearer " + raw}
        self.assertEqual(self.client.get("/api/session", headers=rotated).status_code, 200)
        self.assertEqual(self.client.get("/api/caregiver", headers=rotated).status_code, 403)
        self.assertEqual(self.client.post("/api/turn", headers=rotated,
                                         json={"message": "Who is Jill?"}).status_code, 200)
        import sqlite3
        with self.assertRaises(sqlite3.Error):
            with backend.store.connect("demo") as db:
                db.execute("SELECT * FROM nonexistent_table")
        after = self.client.get("/api/metrics", headers=CAREGIVER).json()
        self.assertGreater(after["request_count"], before["request_count"])
        self.assertGreater(after["api_errors"], before["api_errors"])
        self.assertEqual(after["database_failures"], before["database_failures"] + 1)
        self.assertEqual(after["retrieval_count"], before["retrieval_count"] + 1)
        self.assertGreater(after["retrieval_latency_ms"], 0)
        events = backend.store.events_structured("demo")
        self.assertIn("token_rotation", [e["action"] for e in events])
        self.assertNotIn(raw, str(events))
        self.assertNotIn(raw.encode(), backend.store.path.read_bytes())
        with patch("memory.time.time", return_value=time.time() + backend.store.retention + 1):
            backend.store.purge()
        self.assertIn("memory_expiry", [e["action"] for e in backend.store.events_structured("demo")])
        backend.store.reconcile_assignments({})
        self.assertIn("caregiver_removal", [e["action"] for e in backend.store.events_structured("demo")])

    def test_expired_and_revoked_tokens(self):
        with patch.object(backend, "accounts", {"demo": {
            "patient": {"token": "demo-patient", "expires_at": time.time() - 1},
            "caregiver": "demo-caregiver"}}):
            self.assertEqual(self.client.get("/api/session", headers=PATIENT).status_code, 401)
            self.assertEqual(self.client.get("/api/session", headers=CAREGIVER).status_code, 200)
        self.assertEqual(self.client.post("/api/logout", headers=PATIENT).status_code, 204)
        self.assertEqual(self.client.get("/api/session", headers=PATIENT).status_code, 401)
        self.assertEqual(self.client.get("/api/session", headers=CAREGIVER).status_code, 200)
        self.assertIn("revoke_token", [event[2] for event in backend.store.events("demo")])

    def test_hashed_token_and_private_metrics(self):
        digest = hashlib.sha256(b"demo-patient").hexdigest()
        with patch.object(backend, "accounts", {"demo": {
            "patient": {"sha256": digest}, "caregiver": "demo-caregiver"}}):
            self.assertEqual(self.client.get("/api/session", headers=PATIENT).status_code, 200)
            self.assertEqual(self.client.get("/api/session", headers={
                "Authorization": "Bearer invalid-token"}).status_code, 401)
        response = self.client.get("/api/metrics", headers=CAREGIVER)
        self.assertEqual(response.status_code, 200)
        self.assertIn("pending_approvals", response.json())
        self.assertNotIn("demo-patient", response.text)
        self.assertEqual(self.client.get("/api/metrics", headers=PATIENT).status_code, 403)
        events = self.client.get("/api/caregiver", headers=CAREGIVER).json()["audit_events"]
        self.assertTrue(events)
        self.assertTrue({"id", "actor", "patient", "action", "target", "time", "outcome"} <= events[0].keys())
        self.assertNotIn("demo-patient", str(events))

    def test_memory_versions_are_encrypted_and_scoped(self):
        created = self.client.post("/api/memories", headers=CAREGIVER, json=RECORD).json()
        corrected = dict(RECORD, approved=True, description="Fictional corrected album location",
                         correction_reason="Caregiver verified")
        response = self.client.put("/api/memories/" + created["id"],
                                   headers=CAREGIVER, json=corrected)
        self.assertEqual(response.status_code, 200)
        self.assertEqual(response.json()["version"], 2)
        versions = self.client.get("/api/memories/" + created["id"] + "/versions",
                                   headers=CAREGIVER).json()["versions"]
        self.assertEqual(len(versions), 1)
        self.assertEqual(versions[0]["version"], 1)
        self.assertFalse(versions[0]["approved"])
        self.assertEqual(self.client.get("/api/memories/" + created["id"] + "/versions",
                                         headers=PATIENT).status_code, 403)
        self.assertNotIn(b"Fictional corrected album location", backend.store.path.read_bytes())
        actions = [event["action"] for event in backend.store.events_structured("demo")]
        self.assertIn("memory_create", actions)
        self.assertIn("memory_approve", actions)

    def test_database_rollback_and_concurrent_saves(self):
        from concurrent.futures import ThreadPoolExecutor
        import sqlite3
        with tempfile.TemporaryDirectory() as directory:
            local = Store(directory, Fernet.generate_key(), 90)
            with self.assertRaises(sqlite3.IntegrityError):
                with local.connect() as db:
                    db.execute("INSERT INTO revoked_tokens VALUES (?, ?)", ("same", 1))
                    db.execute("INSERT INTO revoked_tokens VALUES (?, ?)", ("same", 2))
            with local.connect() as db:
                self.assertIsNone(db.execute("SELECT 1 FROM revoked_tokens WHERE digest='same'").fetchone())
            with ThreadPoolExecutor(max_workers=8) as pool:
                ids = list(pool.map(lambda index: local.save("demo", "memory", {"index": index})["id"],
                                    range(32)))
            self.assertEqual(len(set(ids)), 32)
            self.assertEqual(len(local.list("demo", "memory")), 32)
