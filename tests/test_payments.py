"""Fictional payment understanding only. No external payments or real financial data."""
import base64
from concurrent.futures import ThreadPoolExecutor
import io
import json
import os
from pathlib import Path
import subprocess
import tempfile
import time
import unittest
from unittest.mock import patch,AsyncMock
import uuid

os.environ["DEXTOX_DEMO"]="1"
import app as backend
from cryptography.fernet import Fernet
from fastapi.testclient import TestClient
from PIL import Image,ImageDraw
from memory import Store
from payments import parse,money,ocr

P={"Authorization":"Bearer demo-patient"}
C={"Authorization":"Bearer demo-caregiver"}
MANUAL=dict(merchant="Fictional Grocery",amount="250.00",currency="INR",purpose="Fictional groceries")


class PaymentTests(unittest.TestCase):
    def setUp(self):
        self.client=self.enterContext(TestClient(backend.app))

    def create(self,body=None,headers=P,status=200):
        response=self.client.post("/api/payments/reviews",headers=headers,json=body if body is not None else MANUAL)
        self.assertEqual(response.status_code,status,response.text)
        return response.json()

    def act(self,item,action,headers=P,status=200,**extra):
        response=self.client.post(f"/api/payments/reviews/{item['id']}/actions",headers=headers,
            json=dict(version=item["version"],action=action,risk_digest=item["risk_digest"],**extra))
        self.assertEqual(response.status_code,status,response.text)
        return response.json()

    def flags(self,item):
        return {f["code"] for f in item["risk_flags"]}

    def test_manual_extraction_and_confirmed_review_not_payment(self):
        item=self.create()
        self.assertEqual(item["fields"]["amount"],"250.00")
        self.assertEqual(item["transitions"],["CREATED","EXTRACTED","REVIEW_REQUIRED"])
        self.assertIsNone(item["confidence"])
        self.assertFalse(item["payment_executed"])
        confirmed=self.act(item,"acknowledge")
        self.assertEqual(confirmed["status"],"ACKNOWLEDGED")
        self.assertFalse(confirmed["payment_executed"])
        self.assertEqual(confirmed["acknowledged_risk_flags"],item["risk_flags"])

    def test_synthetic_fixture_parsing_and_incomplete_text(self):
        fields,inconsistent=parse("Merchant: Fictional Grocery\nAmount: INR 250.00\nReference: SAMPLE-ABC\nPurpose: Groceries")
        self.assertFalse(inconsistent)
        self.assertEqual(fields["merchant"],"Fictional Grocery")
        self.assertEqual(fields["currency"],"INR")
        self.assertEqual(fields["reference"],"SAMPLE-ABC")
        missing=self.create({"text":"Merchant: Fictional shop"})
        self.assertIn("missing_amount_currency",self.flags(missing))
        self.act(missing,"acknowledge",status=409)
        failed=self.create({"text":"No labelled transaction details here"})
        self.assertEqual(failed["status"],"EXTRACTION_FAILED")
        self.act(failed,"acknowledge",status=409)
        invalid=self.create({"text":"Merchant: Fictional shop\nAmount: INR 1,,2"})
        self.assertEqual(invalid["extraction_source"],"invalid_extraction")

    def test_policy_threshold_recipient_and_duplicate_indicators(self):
        response=self.client.put("/api/payments/policy",headers=C,json=dict(thresholds={"INR":"100.00"},recipients=["Fictional Grocery"]))
        self.assertEqual(response.status_code,200,response.text)
        first=self.create()
        self.assertIn("amount_above_limit",self.flags(first))
        self.assertNotIn("unrecognized_recipient",self.flags(first))
        self.assertIn("potential_duplicate",self.flags(self.create()))
        unknown=self.create(dict(MANUAL,merchant="Unknown fictional recipient"))
        self.assertIn("unrecognized_recipient",self.flags(unknown))
        self.assertIn("not proof of fraud",str(unknown["risk_flags"]))

    def test_inconsistent_amounts_and_manual_override(self):
        item=self.create(dict(text="Merchant: Fictional Grocery\nAmount: INR 200\nTotal: INR 250",amount="300.00"))
        self.assertIn("amount_inconsistency",self.flags(item))
        self.assertEqual(item["fields"]["amount"],"300.00")
        self.assertIn("missing_recipient",self.flags(self.create(dict(amount="10",currency="USD"))))
        for invalid in ("NaN","-1","0","1.001","1,,2","1e2"):
            self.create(dict(MANUAL,amount=invalid),status=422)

    def image(self):
        image=Image.new("RGB",(600,160),"white")
        ImageDraw.Draw(image).text((10,10),"Merchant: Fictional Grocery\nAmount: INR 250.00",fill="black")
        buffer=io.BytesIO();image.save(buffer,format="PNG")
        return base64.b64encode(buffer.getvalue()).decode()

    def test_image_validation_and_optional_ocr_unavailable(self):
        capabilities=self.client.get("/api/payments/capabilities",headers=P)
        self.assertEqual(capabilities.status_code,200)
        self.assertFalse(capabilities.json()["payment_execution"])
        self.assertEqual(self.client.get("/api/payments/audit",headers=P).status_code,403)
        self.assertEqual(self.client.get("/api/payments/audit",headers=C).status_code,200)
        self.create(dict(image="not-an-image"),status=422)
        self.create(dict(image=base64.b64encode(b"%PDF-1.0").decode()),status=422)
        with patch("payments.shutil.which",return_value=None),patch.dict(os.environ,{"DEXTOX_TESSERACT":""}):
            item=self.create(dict(image=self.image(),image_kind="receipt"))
        self.assertEqual(item["status"],"EXTRACTION_FAILED")
        self.assertEqual(item["extraction_source"],"ocr_unavailable")
        self.assertIn("low_ocr_confidence",self.flags(item))

    def test_synthetic_image_ocr_adapter_and_low_confidence(self):
        # A synthetic image passes real validation; local binary output is simulated, not a real OCR accuracy result.
        text="Merchant: Fictional Grocery\nAmount: INR 250.00"
        rows=["page_num\tblock_num\tpar_num\tline_num\tconf\ttext"]
        for number,line in enumerate(text.splitlines(),1):
            for word in line.split():rows.append(f"1\t1\t1\t{number}\t60\t{word}")
        result=subprocess.CompletedProcess([],0,stdout="\n".join(rows).encode(),stderr=b"")
        with patch("payments.shutil.which",return_value="fictional-tesseract"),patch("payments.subprocess.run",return_value=result):
            item=self.create(dict(image=self.image()))
        self.assertEqual(item["fields"]["merchant"],"Fictional Grocery")
        self.assertEqual(item["fields"]["amount"],"250.00")
        self.assertAlmostEqual(item["confidence"],.6)
        self.assertIn("low_ocr_confidence",self.flags(item))
        with patch("payments.shutil.which",return_value="fictional-tesseract"),patch("payments.subprocess.run",side_effect=subprocess.TimeoutExpired("ocr",12)):
            self.assertEqual(self.create(dict(image=self.image()))["extraction_source"],"ocr_failed")

    def test_sensitive_input_is_rejected_and_not_logged(self):
        for secret in ("OTP: 123456","UPI PIN: 1234","Password: fictional","4111 1111 1111 1111"):
            self.create(dict(MANUAL,text=secret),status=422)
        with patch("payments.ocr",return_value=("OTP: 123456\nMerchant: Fictional",.9,"local_tesseract")):
            item=self.create(dict(image=self.image(),use_llm=True))
        self.assertEqual(item["extraction_source"],"sensitive_content_rejected")
        self.assertIsNone(item["fields"]["merchant"])
        self.assertNotIn("123456",str(backend.store.events_structured("demo")))

    def test_help_resolution_and_role_protection(self):
        item=self.create()
        requested=self.act(item,"help")
        self.assertEqual(requested["assistance"]["status"],"DRAFT")
        self.assertEqual(self.client.get(f"/api/payments/reviews/{item['id']}",headers=C).status_code,404)
        requested=self.act(requested,"confirm_help")
        self.assertEqual(requested["status"],"CAREGIVER_REVIEW_REQUESTED")
        self.act(requested,"acknowledge",headers=C,status=403)
        self.act(requested,"resolve",status=403,resolution="reviewed")
        resolved=self.act(requested,"resolve",headers=C,resolution="reviewed")
        self.assertEqual(resolved["status"],"REVIEW_REQUIRED")
        self.assertEqual(self.act(resolved,"acknowledge")["status"],"ACKNOWLEDGED")
        self.assertEqual(self.client.put("/api/payments/policy",headers=P,json={}).status_code,403)

    def test_cross_scope_and_expired_revoked_credentials(self):
        item=self.create()
        self.assertEqual(self.client.get("/api/payments/reviews").status_code,401)
        self.create(headers=C,status=403)
        with patch.object(backend,"accounts",{"other":{"patient":"other-p","caregiver":"other-c"}}):
            other={"Authorization":"Bearer other-p"}
            self.assertEqual(self.client.get("/api/payments/reviews",headers=other).json()["reviews"],[])
            self.act(item,"acknowledge",headers=other,status=404)
        with patch.object(backend,"accounts",{"demo":{"patient":{"token":"demo-patient","expires_at":0},"caregiver":"demo-caregiver"}}):
            self.assertEqual(self.client.get("/api/payments/reviews",headers=P).status_code,401)
        backend.store.revoke_token("demo-patient","demo","patient")
        self.assertEqual(self.client.get("/api/payments/reviews",headers=P).status_code,401)

    def test_idempotency_concurrency_and_risk_refresh(self):
        body=dict(MANUAL,request_id=str(uuid.uuid4()))
        item=self.create(body)
        self.assertEqual(self.create(body)["id"],item["id"])
        self.create(dict(body,amount="251.00"),status=409)
        self.create() # A new duplicate risk invalidates the earlier acknowledgement view.
        self.act(item,"acknowledge",status=409)
        current=self.client.get(f"/api/payments/reviews/{item['id']}",headers=P).json()
        with ThreadPoolExecutor(max_workers=2) as pool:
            results=list(pool.map(lambda _:self.client.post(f"/api/payments/reviews/{item['id']}/actions",headers=P,
                json=dict(version=current["version"],action="acknowledge",risk_digest=current["risk_digest"])),range(2)))
        self.assertEqual([r.status_code for r in results],[200,200])
        self.assertEqual(len([e for e in backend.store.events_structured("demo") if e["action"]=="payment_acknowledge"]),1)

    def test_expiry_cancel_and_stale_voice_commands(self):
        item=self.create()
        requested=self.act(item,"help")
        self.act(item,"cancel",status=409)
        response=self.client.post(f"/api/payments/reviews/{item['id']}/actions",headers=P,
            json=dict(version=item["version"],utterance="acknowledge transaction details",risk_digest=item["risk_digest"]))
        self.assertEqual(response.status_code,409)
        with patch("payments.time.time",return_value=time.time()+901):
            expired=self.act(requested,"acknowledge")
        self.assertEqual(expired["status"],"EXPIRED")
        self.assertFalse(expired["payment_executed"])

    def test_encrypted_restart_and_llm_invalid_fallback(self):
        directory=self.enterContext(tempfile.TemporaryDirectory());key=Fernet.generate_key()
        self.enterContext(patch.object(backend,"store",Store(directory,key,90)))
        with patch.object(backend,"structured_message",AsyncMock(return_value=(["invented amount 999"],"request"))):
            item=self.create(dict(MANUAL,use_llm=True))
        self.assertEqual(item["llm_status"],"deterministic_fallback")
        self.assertEqual(item["fields"]["amount"],"250.00")
        backend.store=Store(directory,key,90)
        recovered=self.client.get(f"/api/payments/reviews/{item['id']}",headers=P).json()
        self.assertEqual(recovered["status"],"REVIEW_REQUIRED")
        self.assertNotIn(b"Fictional Grocery",backend.store.path.read_bytes())
        self.assertNotIn("Fictional Grocery",str(backend.store.events_structured("demo")))
        with backend.store.connect() as db:self.assertEqual(db.execute("PRAGMA user_version").fetchone()[0],6)
