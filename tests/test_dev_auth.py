"""Development provisioning uses real hashed credentials and existing revocation/rotation."""
import hashlib
import json
import os
import tempfile
import time
import unittest
from pathlib import Path
from unittest.mock import patch

os.environ["DEXTOX_DEMO"]="1"
import app as backend
from dev_server import provision
from fastapi.testclient import TestClient


class DevelopmentAuthTests(unittest.TestCase):
    def test_registered_tokens_survive_two_server_lifecycles(self):
        directory=Path(self.enterContext(tempfile.TemporaryDirectory()))
        config,access_path,store=provision(directory,recover=True)
        access=json.loads(access_path.read_text())
        for _ in range(2):
            reopened,_,db=provision(directory)
            self.assertEqual(json.loads(access_path.read_text()),access)
            for role in ("patient","caregiver"):
                self.assertEqual(db.credential(config["scope"],role),hashlib.sha256(access[role].encode()).hexdigest())
            environment=dict(DEXTOX_ACCOUNTS=json.dumps(reopened["accounts"]),DEXTOX_KEY=config["key"],DEXTOX_DATA=str(store.path.parent),DEXTOX_MEMORY="lexical")
            with patch.object(backend,"demo",False),patch.dict(os.environ,environment):
                with TestClient(backend.app) as client:
                    for role in ("patient","caregiver"):
                        response=client.get("/api/session",headers={"Authorization":"Bearer "+access[role]})
                        self.assertEqual(response.status_code,200,response.text)
                        self.assertEqual(response.json()["role"],role)

    def test_hashed_login_roles_revocation_and_local_recovery(self):
        directory=Path(self.enterContext(tempfile.TemporaryDirectory()))
        config,access_path,store=provision(directory)
        access=json.loads(access_path.read_text())
        self.assertNotIn(access["patient"],json.dumps(config))
        self.assertEqual(config["accounts"][config["scope"]]["patient"]["sha256"],hashlib.sha256(access["patient"].encode()).hexdigest())
        environment=dict(DEXTOX_ACCOUNTS=json.dumps(config["accounts"]),DEXTOX_KEY=config["key"],DEXTOX_DATA=str(store.path.parent),DEXTOX_MEMORY="lexical")
        with patch.object(backend,"demo",False),patch.dict(os.environ,environment):
            with TestClient(backend.app) as client:
                for role in ("patient","caregiver"):
                    headers={"Authorization":"Bearer "+access[role]}
                    response=client.get("/api/session",headers=headers)
                    self.assertEqual(response.status_code,200,response.text)
                    self.assertEqual(response.json()["role"],role)
                patient={"Authorization":"Bearer "+access["patient"]}
                self.assertEqual(client.get("/api/caregiver",headers=patient).status_code,403)
                self.assertEqual(client.post("/api/logout",headers=patient).status_code,204)
                self.assertEqual(client.get("/api/session",headers=patient).status_code,401)
                memory=backend.store.save(config["scope"],"memory",dict(subject="Preserve",description="Fictional record",category="object",approved=True,visible=True,active=True))
        recovered,_,reopened=provision(directory)
        fresh=json.loads(access_path.read_text())
        self.assertNotEqual(access["patient"],fresh["patient"])
        self.assertEqual(access["caregiver"],fresh["caregiver"])
        self.assertTrue(reopened.token_revoked(access["patient"]))
        self.assertEqual(reopened.list(config["scope"],"memory")[0]["id"],memory["id"])
        with reopened.connect() as db:
            self.assertEqual(db.execute("PRAGMA user_version").fetchone()[0],6)
        with patch.object(backend,"demo",False),patch.dict(os.environ,dict(environment,DEXTOX_ACCOUNTS=json.dumps(recovered["accounts"]))):
            with TestClient(backend.app) as client:
                self.assertEqual(client.get("/api/session",headers=patient).status_code,401)
                self.assertEqual(client.get("/api/session",headers={"Authorization":"Bearer "+fresh["patient"]}).status_code,200)

    def test_expired_recovery_and_mismatched_local_file_fail_closed(self):
        directory=Path(self.enterContext(tempfile.TemporaryDirectory()))
        config,access_path,store=provision(directory)
        old=json.loads(access_path.read_text())
        for role in config["accounts"][config["scope"]].values():
            role["expires_at"]=time.time()-1
        (directory/"configuration.json").write_text(json.dumps(config))
        provision(directory)
        fresh=json.loads(access_path.read_text())
        self.assertNotEqual(old["patient"],fresh["patient"])
        self.assertTrue(store.token_revoked(old["patient"]))
        fresh["patient"]="mismatched-local-credential"
        access_path.write_text(json.dumps(fresh))
        with self.assertRaises(RuntimeError):
            provision(directory)
