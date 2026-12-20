"""Synthetic Smart Choice acceptance including consent and expiring state transitions."""
import os
import json
import tempfile
import time
import unittest
from concurrent.futures import ThreadPoolExecutor
from unittest.mock import patch, AsyncMock

os.environ["DEXTOX_DEMO"] = "1"
import app as backend
from cryptography.fernet import Fernet
from fastapi.testclient import TestClient
from memory import Store

P={"Authorization":"Bearer demo-patient"}
C={"Authorization":"Bearer demo-caregiver"}
DEFINITION=dict(title="Fictional choices",source="Caregiver",approved=True,visible=True,
    options=[dict(label="Blue shirt",simple_label="Blue top",reason="Approved favourite",contexts=["warm"]),
             dict(label="White shirt",reason="Approved alternative"),dict(label="Green shirt",reason="Another approved option"),
             dict(label="Blocked",reason="Never offer",allowed=False,priority=10)])


class ChoiceTests(unittest.TestCase):
    def setUp(self):
        self.client=self.enterContext(TestClient(backend.app))

    def post(self,path,body,role=P,status=200):
        response=self.client.post("/api/intelligence/"+path,headers=role,json=body)
        self.assertEqual(response.status_code,status,response.text)
        return response.json()

    def create(self,**fields):
        return self.post("choice",dict(DEFINITION,**fields),C)

    def run_choice(self,choice,**fields):
        return self.post("recommend",dict(choice_id=choice["id"],**fields))

    def act(self,run,action,status=200,**fields):
        return self.post(f"choices/{run['id']}/actions",dict(version=run["version"],action=action,**fields),status=status)

    def test_two_choices_categories_and_availability(self):
        for category in ("clothing","entertainment","activity","food","communication","belongings","routine"):
            with self.subTest(category=category):
                run=self.run_choice(self.create(category=category),context="warm")
                self.assertEqual(len(run["options"]),2)
                self.assertEqual(run["options"][0]["label"],"Blue top")
                self.assertEqual(run["options"][0]["context_matches"],1)
                self.assertEqual(run["category"],category)
                self.assertNotIn("candidates",run)
                self.assertNotIn("Blocked",str(run))

    def test_empty_single_and_unavailable(self):
        for options,count in (([],0),([DEFINITION["options"][0]],1),
                              ([dict(DEFINITION["options"][0],available=False)],0)):
            run=self.run_choice(self.create(options=options))
            self.assertEqual(len(run["options"]),count)
            self.act(run,"second",422)
            self.assertEqual(self.act(run,"reject")["status"],"rejected")

    def test_alternatives_repeat_explain_voice_and_stale_version(self):
        run=self.run_choice(self.create())
        other=self.act(run,"another")
        self.assertIn(2,[o["index"] for o in other["options"]])
        self.act(run,"first",409)
        repeated=self.act(other,"repeat")
        self.assertEqual(other["options"],repeated["options"])
        explained=self.act(repeated,"explain")
        self.assertTrue(explained["options"][0]["reason"])
        selected=self.post(f"choices/{explained['id']}/actions",dict(version=explained["version"],utterance=" SELECT FIRST OPTION "))
        self.assertEqual(selected["selected"],explained["options"][0]["index"])
        self.act(explained,"first",409)

    def test_expiry_cancel_and_context_staleness(self):
        choice=self.create()
        run=self.run_choice(choice)
        with patch("choice_support.time.time",return_value=time.time()+301):
            self.act(run,"first",409)
            self.assertEqual(self.act(run,"cancel")["status"],"cancelled")
        run=self.run_choice(choice)
        self.client.put("/api/assistance-preference",headers=P,json={"level":"concise"})
        self.act(run,"first",409)

    def test_concurrent_duplicate_selections(self):
        run=self.run_choice(self.create())
        with ThreadPoolExecutor(max_workers=2) as pool:
            responses=list(pool.map(lambda _:self.client.post(f"/api/intelligence/choices/{run['id']}/select",
                headers=P,json=dict(version=1,option=0,feedback="like")),range(2)))
        self.assertEqual(sorted(r.status_code for r in responses),[200,409])
        history=self.client.get("/api/intelligence/choice-history",headers=P).json()["selections"]
        self.assertEqual(len(history),1)

    def test_consent_disable_reset_correction_and_history(self):
        choice=self.create()
        run=self.run_choice(choice)
        self.post(f"choices/{run['id']}/select",dict(option=0,feedback="like"))
        self.assertEqual(self.run_choice(choice)["options"][0]["feedback_adjustment"],1)
        self.post("choice-preferences",dict(action="consent",enabled=False))
        self.assertTrue(all(o["feedback_adjustment"]==0 for o in self.run_choice(choice)["options"]))
        self.post("choice-preferences",dict(action="reset"))
        self.post("choice-preferences",dict(action="consent",enabled=True))
        self.assertTrue(all(o["feedback_adjustment"]==0 for o in self.run_choice(choice)["options"]))
        pref=self.post("choice-preferences",dict(action="set",choice_id=choice["id"],option=1,weight=5))
        self.assertEqual(len(pref["history"]),4)
        corrected=self.run_choice(choice)
        self.assertEqual(corrected["options"][0]["index"],1)
        self.post("choice-preferences",dict(action="set",choice_id=choice["id"],option=3,weight=5),status=422)
        self.post("choice-preferences",dict(action="reset"))
        self.act(corrected,"first",409)

    def test_assistance_is_unsent_draft_and_duplicate_safe(self):
        contact=self.post("contact",dict(name="Care team",source="Caregiver",approved=True,visible=True),C)
        run=self.run_choice(self.create())
        helped=self.act(run,"caregiver",contact_id=contact["id"])
        again=self.act(helped,"caregiver",contact_id=contact["id"])
        self.assertEqual(helped["caregiver_draft_id"],again["caregiver_draft_id"])
        self.assertEqual(self.client.get("/api/intelligence/messages",headers=C).json()["messages"],[])
        self.assertEqual(len(self.client.get("/api/intelligence/messages",headers=P).json()["messages"]),1)

    def test_llm_failure_invalid_output_and_validated_output(self):
        from fastapi import HTTPException
        choice=self.create()
        approved=json.dumps([{'label':o.get('simple_label') or o['label'],'reason':o['reason']} for o in choice['options'] if o['allowed'] and o.get('available',True)][:2],sort_keys=True)
        for effect,output in ((HTTPException(503,"unavailable"),None),(None,(["invented"],"request")),
                              (None,([approved],"request"))):
            with patch.object(backend,"structured_message",AsyncMock(side_effect=effect,return_value=output)):
                run=self.run_choice(choice,context="warm",use_llm=True)
                self.assertEqual(run["llm_status"],"validated_approved_explanations" if output==([approved],"request") else "deterministic_fallback")
                self.assertNotIn("invented",str(run))

    def test_scope_roles_restart_schema_and_privacy(self):
        directory=self.enterContext(tempfile.TemporaryDirectory())
        key=Fernet.generate_key()
        self.enterContext(patch.object(backend,"store",Store(directory,key,90)))
        choice=self.create()
        run=self.run_choice(choice)
        self.post("recommend",dict(choice_id=choice["id"]),C,403)
        self.assertEqual(self.client.get("/api/intelligence/choice-history").status_code,401)
        with patch.object(backend,"accounts",{"other":{"patient":"other-p","caregiver":"other-c"}}):
            self.post(f"choices/{run['id']}/actions",dict(version=1,action="first"),{"Authorization":"Bearer other-p"},404)
        backend.store=Store(directory,key,90)
        self.assertEqual(self.client.get(f"/api/intelligence/choices/{run['id']}",headers=P).status_code,200)
        with backend.store.connect() as db:
            self.assertEqual(db.execute("PRAGMA user_version").fetchone()[0],6)
        self.assertNotIn(b"Blue shirt",backend.store.path.read_bytes())
        self.assertNotIn("Blue shirt",str(backend.store.events_structured("demo")))


if __name__=="__main__":
    unittest.main()
