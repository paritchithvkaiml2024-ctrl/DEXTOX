"""End-to-end choice closure: review, confirmation, rejection and assigned care."""
import os
import unittest
from concurrent.futures import ThreadPoolExecutor
from unittest.mock import patch

os.environ["DEXTOX_DEMO"]="1"
import app as backend
from fastapi.testclient import TestClient

P={"Authorization":"Bearer demo-patient"}
C={"Authorization":"Bearer demo-caregiver"}
DEFINITION=dict(title="Fictional clothing",source="Approved caregiver",approved=True,visible=True,
    options=[dict(label=f"Shirt {i}",reason="Approved option",contexts=["indoors"]) for i in range(6)])


class ClosureTests(unittest.TestCase):
    def setUp(self):
        self.client=self.enterContext(TestClient(backend.app))
        self.choice=self.post("choice",DEFINITION,C)

    def post(self,path,body,headers=P,status=200):
        response=self.client.post("/api/intelligence/"+path,headers=headers,json=body)
        self.assertEqual(response.status_code,status,response.text)
        return response.json()

    def start(self):
        return self.post("recommend",dict(choice_id=self.choice["id"],review_required=True))

    def act(self,run,action,status=200):
        return self.post(f"choices/{run['id']}/actions",dict(version=run["version"],action=action),status=status)

    def test_review_has_no_learning_until_confirm(self):
        run=self.start()
        review=self.post(f"choices/{run['id']}/select",dict(version=1,option=0,feedback="like",review_only=True))
        self.assertEqual(review["status"],"review")
        self.assertIsNone(review["selected"])
        self.assertIsNone(review["feedback"])
        self.assertEqual(self.start()["options"][0]["feedback_adjustment"],0)
        selected=self.act(review,"confirm")
        self.assertEqual(selected["status"],"selected")
        self.assertEqual(self.start()["options"][0]["feedback_adjustment"],1)
        self.assertEqual(self.act(review,"confirm")["version"],selected["version"])

    def test_cancel_and_back_do_not_learn(self):
        review=self.act(self.start(),"first")
        self.assertEqual(review["status"],"review")
        back=self.act(review,"back")
        self.assertEqual(back["status"],"pending")
        review=self.act(back,"second")
        self.assertEqual(self.act(review,"cancel")["status"],"cancelled")
        self.assertTrue(all(o["feedback_adjustment"]==0 for o in self.start()["options"]))

    def test_rejected_options_never_return_and_alternatives_do_not_cycle(self):
        run=self.start()
        rejected=run["options"][0]["index"]
        run=self.act(run,"reject_first")
        self.assertNotIn(rejected,[o["index"] for o in run["options"]])
        seen=set(o["index"] for o in run["options"])
        for _ in range(4):
            run=self.act(run,"another")
            indexes={o["index"] for o in run["options"]}
            self.assertNotIn(rejected,indexes)
            self.assertFalse(indexes & seen)
            seen|=indexes
        self.assertEqual(run["options"],[])
        self.assertTrue(run["offer_caregiver"])

    def test_caregiver_scope_corrections_and_consent(self):
        self.post("choice-preferences",dict(action="consent",enabled=True),C,403)
        pref=self.post("choice-preferences",dict(action="set",choice_id=self.choice["id"],option=1,weight=5),C)
        self.assertEqual(pref["history"][-1]["actor"],"caregiver")
        self.assertEqual(self.start()["options"][0]["index"],1)
        management=self.client.get("/api/intelligence/choice-management",headers=C)
        self.assertEqual(management.status_code,200)
        self.assertTrue(management.json()["recommendations"])
        self.assertEqual(self.client.get("/api/intelligence/choice-management",headers=P).status_code,403)
        with patch.object(backend,"accounts",{"other":{"patient":"other-p","caregiver":"other-c"}}):
            other={"Authorization":"Bearer other-c"}
            self.assertEqual(self.client.get("/api/intelligence/choice-management",headers=other).json()["recommendations"],[])
            self.post("choice-preferences",dict(action="set",choice_id=self.choice["id"],option=1,weight=5),other,404)

    def test_reset_revision_cannot_be_undone_by_stale_correction(self):
        pref=self.post("choice-preferences",dict(action="reset"))
        revision=pref["revision"]
        self.post("choice-preferences",dict(action="reset",expected_revision=revision))
        self.post("choice-preferences",dict(action="set",choice_id=self.choice["id"],option=1,weight=5,
            expected_revision=revision),status=409)

    def test_concurrent_confirm_commits_once(self):
        review=self.act(self.start(),"first")
        with ThreadPoolExecutor(max_workers=2) as pool:
            results=list(pool.map(lambda _:self.client.post(f"/api/intelligence/choices/{review['id']}/actions",
                headers=P,json=dict(version=review["version"],action="confirm")),range(2)))
        self.assertEqual([r.status_code for r in results],[200,200])
        self.assertEqual(len([e for e in backend.store.events_structured("demo")
                             if e["action"]=="choice_select" and e["target"]==review["id"]]),1)

    def test_definition_revocation_blocks_review_confirmation(self):
        review=self.act(self.start(),"first")
        self.client.put("/api/intelligence/choice/"+self.choice["id"],headers=C,json=dict(DEFINITION,active=False))
        self.act(review,"confirm",404)
        self.assertEqual(self.act(review,"cancel")["status"],"cancelled")

    def test_rollback_and_structured_reason_codes(self):
        run=self.start()
        self.assertEqual(run["options"][0]["reason_codes"],["approved_available"])
        self.assertEqual(sum(run["options"][0]["score_components"].values()),run["options"][0]["score"])
        from choice_support import ChoiceEngine
        from intelligence import Intelligence, ChoiceAction
        with patch.object(backend.store,"_event",side_effect=RuntimeError("simulated write failure")):
            with self.assertRaises(RuntimeError):
                ChoiceEngine(Intelligence(backend.store)).change("demo",run["id"],ChoiceAction(version=1,action="first"))
        fresh=self.client.get(f"/api/intelligence/choices/{run['id']}",headers=P).json()
        self.assertEqual(fresh["version"],1)
        self.assertEqual(fresh["status"],"pending")
