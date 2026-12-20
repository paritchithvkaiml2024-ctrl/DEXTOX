"""Fictional API fixtures and deterministic perception adapters, not accuracy tests."""
import base64
import io
import os
import time
import unittest
from unittest.mock import patch

os.environ["DEXTOX_DEMO"] = "1"
import app as backend
from fastapi.testclient import TestClient
from PIL import Image
from vision import Vision

PATIENT = {"Authorization": "Bearer demo-patient"}
CAREGIVER = {"Authorization": "Bearer demo-caregiver"}


class MultimodalTests(unittest.TestCase):
    def setUp(self):
        self.client = self.enterContext(TestClient(backend.app))

    def scan(self, camera, **fields):
        with patch.object(backend, "vision", camera):
            return self.client.post("/api/turn", headers=PATIENT,
                                    json={"frame": "fictional-frame", **fields})

    def test_object_provenance_observations_ambiguity_and_no_external_call(self):
        class Camera:
            def inspect(self, frame, profiles):
                return None, ["cup"], False
        with patch.object(backend, "choose_with_groq", side_effect=AssertionError("external call")):
            answer = self.scan(Camera()).json()
        self.assertIn("Blue mug", answer["reply"])
        self.assertEqual(answer["observations"], ["cup"])
        self.assertEqual(answer["sources"][0]["memory_id"], answer["memory_id"])
        self.assertTrue(answer["sources"][0]["valid"])
        memory = {"subject": "Other mug", "description": "For fictional visitors.",
                  "aliases": ["cup"], "category": "object", "approved": True, "visible": True}
        self.assertEqual(self.client.post("/api/memories", headers=CAREGIVER, json=memory).status_code, 201)
        answer = self.scan(Camera()).json()
        self.assertTrue(answer["needs_clarification"])
        self.assertEqual(answer["sources"], [])
        class Unknown:
            def inspect(self, frame, profiles):
                return None, ["chair"], False
        answer = self.scan(Unknown()).json()
        self.assertIn("observed", answer["reply"])
        self.assertEqual(answer["sources"], [])

    def test_face_thresholds_and_unknown_states(self):
        profiles = [{"id": "fictional", "embedding": [1., 0.]}]
        self.assertEqual(Vision.match([[1., 0.]], profiles)[0], "fictional")
        for faces, candidates in [([], profiles), ([[0., 1.]], profiles),
                                  ([[1., 0.], [1., 0.]], profiles),
                                  ([[1., 0.]], profiles + [{"id": "other", "embedding": [1., .01]}])]:
            self.assertIsNone(Vision.match(faces, candidates)[0])
        for status in ["no_face", "multiple_faces", "unknown", "unknown_or_ambiguous"]:
            class Camera:
                def inspect(self, frame, profiles):
                    return {"identity": None, "labels": [], "uncertain": True, "face_status": status}
            answer = self.scan(Camera(), message="Who is this?").json()
            self.assertIsNone(answer["memory_id"])
            self.assertEqual(answer["sources"], [])
            self.assertNotIn("embedding", str(answer))

    def test_profile_scope_and_lifecycle_revalidation(self):
        profile = backend.store.save("demo", "profile", {"name": "Fictional Nora", "consent": True,
                                                         "embedding": [1., 0.]})
        other = backend.store.save("other", "profile", {"name": "Private", "consent": True,
                                                        "embedding": [1., 0.]})
        body = {"subject": "Fictional Nora", "category": "person", "description": "A fictional visitor.",
                "profile_id": profile["id"], "approved": True, "visible": True}
        saved = self.client.post("/api/memories", headers=CAREGIVER, json=body).json()
        owner = self
        class Camera:
            def inspect(self, frame, profiles):
                owner.assertNotIn(other["id"], [p["id"] for p in profiles])
                return profile["id"], [], False
        self.assertEqual(self.scan(Camera(), message="Who is this?").json()["memory_id"], saved["id"])
        for flag in ["approved", "visible", "active"]:
            self.client.put("/api/memories/" + saved["id"], headers=CAREGIVER, json=dict(body, **{flag: False}))
            self.assertFalse(self.scan(Camera(), message="Who is this?").json().get("sources"))
        self.client.put("/api/memories/" + saved["id"], headers=CAREGIVER, json=body)
        with patch("memory.time.time", return_value=time.time() + backend.store.retention + 1):
            self.assertFalse(self.scan(Camera(), message="Who is this?").json().get("sources"))
        class Revoking(Camera):
            def inspect(self, frame, profiles):
                backend.store.delete("demo", "profile", profile["id"])
                return profile["id"], [], False
        self.assertFalse(self.scan(Revoking(), message="Who is this?").json().get("sources"))
        self.assertNotIn(b"fictional-frame", backend.store.path.read_bytes())

    def test_invalid_images_and_inference_failure(self):
        camera = Vision()
        for value in ["invalid", "A" * 2_000_001]:
            with self.assertRaises(ValueError):
                camera.image(value)
        for size, format in [((2001, 2000), "PNG"), ((2, 2), "GIF")]:
            data = io.BytesIO()
            Image.new("RGB", size).save(data, format=format)
            with self.assertRaises(ValueError):
                camera.image(base64.b64encode(data.getvalue()).decode())
        self.assertEqual(self.scan(camera).status_code, 422)
        with patch.object(backend, "vision", camera):
            oversized = self.client.post("/api/turn", headers=PATIENT, json={"frame": "A" * 2_000_001})
            self.assertEqual(oversized.status_code, 422)
        class Broken:
            def inspect(self, frame, profiles):
                raise RuntimeError("sensitive internal path")
        result = self.scan(Broken())
        self.assertEqual(result.status_code, 503)
        self.assertNotIn("sensitive", result.text)
        self.assertEqual(self.scan(None).status_code, 503)
