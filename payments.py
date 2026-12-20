"""Payment understanding only. No banking integration or payment-execution capability."""
import csv
from decimal import Decimal, InvalidOperation
import hashlib
import io
import json
import os
import re
import shutil
import subprocess
import time
import uuid

from fastapi import APIRouter, Depends, HTTPException
from pydantic import BaseModel, ConfigDict, Field

from vision import Vision
from payment_understanding import SENSITIVE, understanding, explanation, normalized

CURRENCIES = {"₹":"INR", "$":"USD", "€":"EUR", "£":"GBP", "INR":"INR", "USD":"USD", "EUR":"EUR", "GBP":"GBP"}
PHRASES = {"read payment details":"read", "repeat payment explanation":"read", "cancel payment review":"cancel",
           "acknowledge transaction details":"acknowledge", "request payment help":"help"}


class Strict(BaseModel):
    model_config = ConfigDict(extra="forbid")


def safe_text(text):
    text = normalized(text)
    if SENSITIVE.search(text):
        raise HTTPException(422, "Remove PINs, OTPs, passwords, bank account and full card numbers before submitting.")
    return text.strip()


def money(value):
    try:
        raw=str(value).strip()
        if not re.fullmatch(r"(?:\d+|\d{1,3}(?:,\d{3})+|\d{1,2}(?:,\d{2})*,\d{3})(?:\.\d{1,2})?",raw):
            raise ValueError
        result = Decimal(raw.replace(",", ""))
        if not result.is_finite() or result <= 0 or result > 1_000_000_000 or result.as_tuple().exponent < -2:
            raise ValueError
        return format(result.quantize(Decimal("0.01")), "f")
    except (InvalidOperation, ValueError):
        raise HTTPException(422, "Enter a positive amount with at most two decimal places.") from None


class PaymentInput(Strict):
    request_id: uuid.UUID = Field(default_factory=uuid.uuid4)
    image: str | None = Field(default=None, max_length=2_000_000)
    image_kind: str = Field(default="screenshot", pattern="^(screenshot|receipt)$")
    text: str = Field(default="", max_length=2000)
    merchant: str | None = Field(default=None, min_length=1, max_length=120)
    amount: str | None = Field(default=None, max_length=30)
    currency: str | None = Field(default=None, pattern="^(INR|USD|EUR|GBP)$")
    reference: str | None = Field(default=None, max_length=80)
    purpose: str | None = Field(default=None, max_length=200)
    use_llm: bool = False
    language: str = Field(default="en", pattern="^(en|ta)$")
    share_with_caregiver: bool = False
    correction_of: str | None = Field(default=None, max_length=80)


class PaymentPolicy(Strict):
    thresholds: dict[str, str] = Field(default_factory=dict, max_length=4)
    recipients: list[str] = Field(default_factory=list, max_length=100)
    retention_days: int = Field(default=7, ge=1, le=90)


class PaymentAction(Strict):
    version: int = Field(ge=1)
    action: str | None = Field(default=None, pattern="^(acknowledge|cancel|help|confirm_help|cancel_help|resolve|read)$")
    utterance: str | None = Field(default=None, max_length=100)
    risk_digest: str | None = Field(default=None, max_length=64)
    resolution: str | None = Field(default=None, pattern="^(reviewed|needs_correction)$")


def parse(text):
    """Only extract explicit labelled facts; missing values stay null."""
    text = safe_text(text)
    fields = dict(merchant=None, amount=None, currency=None, reference=None, purpose=None)
    for field, labels in (("merchant", "merchant|recipient|paid to|to"), ("reference", "reference|transaction ref|utr"),
                          ("purpose", "purpose|description")):
        match = re.search(r"(?im)^\s*(?:"+labels+r")\s*:\s*([^\r\n]+)", text)
        if match:
            fields[field] = match[1].strip()[:120 if field=="merchant" else 80 if field=="reference" else 200]
    amounts = []
    currencies = set()
    for match in re.finditer(r"(?im)^\s*(?:amount|total|paid|transaction amount)\s*:\s*(INR|USD|EUR|GBP|₹|\$|€|£)?\s*([0-9][0-9,]*(?:\.[0-9]{1,2})?)(?:\s*(INR|USD|EUR|GBP))?\s*$",text):
        amounts.append(money(match[2]))
        if match[1] or match[3]:
            currencies.add(CURRENCIES[(match[1] or match[3]).upper()])
    currency_line = re.search(r"(?im)^\s*currency\s*:\s*(INR|USD|EUR|GBP)\s*$",text)
    if currency_line:
        currencies.add(currency_line[1].upper())
    if amounts:
        fields["amount"] = amounts[-1]
    if len(currencies)==1:
        fields["currency"] = next(iter(currencies))
    return fields, len(set(amounts))>1 or len(currencies)>1


def ocr(encoded):
    """Optional local Tesseract TSV. Frame bytes and raw OCR are never stored."""
    image = Vision.image(encoded)
    if os.getenv("DEXTOX_OCR") == "rapidocr":
        from payment_ocr import extract
        return extract(image)
    if os.getenv("DEXTOX_OCR") == "none":
        return "", None, "ocr_unavailable"
    executable = os.getenv("DEXTOX_TESSERACT") or shutil.which("tesseract")
    if not executable:
        return "", None, "ocr_unavailable"
    from payment_ocr import preprocess
    image=preprocess(image)
    buffer = io.BytesIO()
    image.save(buffer, format="PNG")
    try:
        result = subprocess.run([executable, "stdin", "stdout", "tsv"], input=buffer.getvalue(),
                                capture_output=True, timeout=12, check=True)
        rows = list(csv.DictReader(io.StringIO(result.stdout.decode("utf-8")), delimiter="\t"))
        lines = {}
        confidences = []
        for row in rows:
            if row.get("text", "").strip():
                key = tuple(row.get(k) for k in ("page_num", "block_num", "par_num", "line_num"))
                lines.setdefault(key, []).append(row["text"])
                score = float(row["conf"])
                if 0 <= score <= 100:
                    confidences.append(score / 100)
        return "\n".join(" ".join(words) for words in lines.values())[:10000], (sum(confidences)/len(confidences) if confidences else None), "local_tesseract"
    except (OSError, subprocess.SubprocessError, UnicodeError, ValueError, KeyError):
        return "", None, "ocr_failed"


class Payments:
    def __init__(self, store):
        from intelligence import Intelligence
        self.io = Intelligence(store)
        self.store = store

    def read(self, db, patient, kind, identity):
        item = self.io.get(db, patient, kind, identity)
        if kind == "payment_review" and item.get("retain_until", float("inf")) <= time.time():
            raise HTTPException(404, "Review is no longer retained.")
        return item

    @staticmethod
    def visible(item, role):
        # Legacy records retain their pre-existing sharing contract; new records are private by default.
        return role == "patient" or item.get("share_with_caregiver", True)

    def save(self, db, patient, item, action, role="patient"):
        return self.io.put(db,patient,"payment_review",item,"payment_"+action,actor=role)

    def policy(self, patient, body=None):
        with self.store.connect(patient) as db:
            db.execute("BEGIN IMMEDIATE" if body else "BEGIN")
            rows = db.execute("SELECT ciphertext FROM records WHERE patient=? AND kind='payment_policy' AND updated>? ORDER BY updated DESC LIMIT 1",
                              (patient,time.time()-self.store.retention)).fetchall()
            current = self.io.decode(rows[0][0]) if rows else dict(id="policy",version=0,thresholds={},recipients=[])
            if body:
                if any(c not in CURRENCIES.values() for c in body.thresholds):
                    raise HTTPException(422,"Choose a supported threshold currency.")
                limits={c:money(v) for c,v in body.thresholds.items()}
                recipients=[safe_text(v) for v in body.recipients]
                if any(not v or len(v)>120 for v in recipients):
                    raise HTTPException(422,"Enter recipient names up to 120 characters.")
                item=self.io.new(thresholds=limits,recipients=recipients,retention_days=body.retention_days)
                item.update(id="policy",version=current["version"]+1)
                self.io.put(db,patient,"payment_policy",item,"payment_policy_update",actor="caregiver")
                return item
            return current

    def flags(self, db, patient, item):
        rows=db.execute("SELECT ciphertext FROM records WHERE patient=? AND kind='payment_policy' AND updated>? ORDER BY updated DESC LIMIT 1",
                        (patient,time.time()-self.store.retention)).fetchall()
        policy=self.io.decode(rows[0][0]) if rows else dict(version=0,thresholds={},recipients=[])
        fields=item["fields"]
        flags=[]
        def flag(code,explanation):
            flags.append(dict(code=code,explanation=explanation))
        if not fields["merchant"]:
            flag("missing_recipient","The recipient is missing. Check the original transaction.")
        elif fields["merchant"].casefold() not in {r.casefold() for r in policy["recipients"]}:
            flag("unrecognized_recipient","This recipient is not on your caregiver-approved list. This is not proof of fraud.")
        if not fields["amount"] or not fields["currency"]:
            flag("missing_amount_currency","The amount or currency is missing. Do not guess it.")
        else:
            limit=policy["thresholds"].get(fields["currency"])
            if limit and Decimal(fields["amount"])>Decimal(limit):
                flag("amount_above_limit","This amount exceeds the configured review threshold.")
        if item["inconsistent"]:
            flag("amount_inconsistency","Different amounts or currencies were supplied. Compare them with the original.")
        if item["input_kind"]!="manual" and (item["confidence"] is None or item["confidence"]<.75):
            flag("low_ocr_confidence","Image extraction is uncertain or unavailable. Enter and verify the details manually.")
        facts = item.get("understanding", {})
        if facts.get("transaction_type", "unknown") == "unknown":
            flag("unclear_action", "It is unclear whether this screen sends, receives or requests money. Check the original.")
        if facts.get("conflicting"):
            flag("conflicting_information", "The screen contains conflicting transaction labels.")
        if facts.get("suspicious_text"):
            flag("suspicious_text", "Instruction-like text was ignored. Verify the original using an independent source.")
        if item.get("uncertain_image"):
            flag("unclear_image", "This image may be blurred or unreadable. Replace it or enter verified details.")
        if item.get("extraction_source") == "sensitive_content_rejected":
            flag("sensitive_redacted", "Sensitive text was discarded. Upload a cropped image without financial identifiers.")
        if facts.get("transaction_type") == "request":
            flag("payment_request", "This appears to be a money request, not proof that you received money. Verify who is asking.")
        if fields["merchant"] and fields["amount"] and fields["currency"]:
            cutoff=max(time.time()-86400,time.time()-self.store.retention)
            previous=db.execute("SELECT ciphertext FROM records WHERE patient=? AND kind='payment_review' AND updated>? AND id!=? ORDER BY updated DESC LIMIT 1000",
                                (patient,cutoff,item["id"])).fetchall()
            for row in previous:
                other=self.io.decode(row[0])
                if other["status"] not in {"CANCELLED","EXTRACTION_FAILED"} and (other["status"]=="ACKNOWLEDGED" or other["expires_at"]>time.time()):
                    old=other["fields"]
                    if other.get("retain_until",float("inf")) > time.time() and all((old.get(k) or "").casefold()==fields[k].casefold() for k in ("merchant","amount","currency")):
                        flag("potential_duplicate","Another recent review has the same recipient, amount and currency. Reviews are not evidence of payments.")
                        break
        digest=hashlib.sha256(json.dumps([policy["version"],flags],sort_keys=True).encode()).hexdigest()
        return flags,digest,policy["version"]

    def view(self,db,patient,item):
        result={k:v for k,v in item.items() if k not in {"request_digest","resolution"}}
        flags,digest,version=self.flags(db,patient,item)
        if item["status"] not in {"ACKNOWLEDGED","CANCELLED","EXPIRED"} and time.time()>=item["expires_at"]:
            result["status"]="EXPIRED"
        result.update(risk_flags=flags,risk_digest=digest,policy_version=version,resolution=item.get("resolution"),payment_executed=False)
        f=item["fields"]
        severe={"missing_recipient","missing_amount_currency","amount_inconsistency","low_ocr_confidence","unclear_image","sensitive_redacted","suspicious_text","conflicting_information"}
        result["advisory_state"] = ("Additional verification required" if any(f['code'] in severe for f in flags)
                                    else "Review recommended" if flags else "No specific warning detected")
        result["explanation"] = explanation(f,item.get("understanding",{}),flags,item.get("language","en"))
        result["explanations"] = {lang: explanation(f,item.get("understanding",{}),flags,lang) for lang in ("en","ta")}
        return result

    def begin(self,patient,body):
        # Validate and screen manual input BEFORE writing or optional inference.
        safe_text("\n".join(str(v) for k,v in body.model_dump().items() if k not in {"image","request_id"} and v is not None))
        if body.amount is not None:
            money(body.amount)
        fingerprint=hashlib.sha256(body.model_dump_json().encode()).hexdigest()
        identity=str(body.request_id)
        with self.store.connect(patient) as db:
            db.execute("BEGIN IMMEDIATE")
            if body.correction_of:
                self.read(db,patient,"payment_review",body.correction_of)
            row=db.execute("SELECT ciphertext FROM records WHERE patient=? AND kind='payment_review' AND id=?",(patient,identity)).fetchone()
            if row:
                previous=self.io.decode(row[0])
                if previous["request_digest"]!=fingerprint:
                    raise HTTPException(409,"That request ID already belongs to a different review.")
                return self.view(db,patient,previous),False
            item=self.io.new(fields=dict(merchant=None,amount=None,currency=None,reference=None,purpose=None),
                status="CREATED",transitions=["CREATED"],expires_at=time.time()+900,input_kind=body.image_kind if body.image else "manual",
                confidence=None,inconsistent=False,request_digest=fingerprint,extraction_source="pending",llm_status="not_requested")
            policy_rows = db.execute("SELECT ciphertext FROM records WHERE patient=? AND kind='payment_policy' ORDER BY updated DESC LIMIT 1",(patient,)).fetchall()
            days = self.io.decode(policy_rows[0][0]).get("retention_days",7) if policy_rows else 7
            item.update(language=body.language,share_with_caregiver=body.share_with_caregiver,
                        retain_until=time.time()+days*86400,correction_of=body.correction_of)
            item["id"]=identity
            return self.save(db,patient,item,"created"),True

    def finish(self,patient,identity,fields,inconsistent,confidence,source,llm_status,facts=None,uncertain=False):
        with self.store.connect(patient) as db:
            db.execute("BEGIN IMMEDIATE")
            item=self.read(db,patient,"payment_review",identity)
            if item["status"]!="CREATED" or time.time()>=item["expires_at"]:
                return self.view(db,patient,item)
            item.update(fields=fields,inconsistent=inconsistent,confidence=confidence,extraction_source=source,llm_status=llm_status)
            item.update(understanding=facts or understanding(""),uncertain_image=uncertain)
            for state in (["EXTRACTED","REVIEW_REQUIRED"] if any(fields.values()) else ["EXTRACTION_FAILED"]):
                item.update(status=state,version=item["version"]+1,updated=time.time())
                item["transitions"].append(state)
                self.save(db,patient,item,state.lower())
            return self.view(db,patient,item)

    def action(self,patient,role,identity,body):
        with self.store.connect(patient) as db:
            db.execute("BEGIN IMMEDIATE")
            item=self.read(db,patient,"payment_review",identity)
            if not self.visible(item,role):
                raise HTTPException(404,"Review not found.")
            if role=="caregiver" and body.action!="resolve":
                raise HTTPException(403,"Caregivers can resolve a requested review, not acknowledge for the patient.")
            if role=="patient" and body.action=="resolve":
                raise HTTPException(403,"Only an assigned caregiver can resolve a help request.")
            if item["status"]=="ACKNOWLEDGED" and body.action=="acknowledge" and body.version==item.get("acknowledged_from_version"):
                return self.view(db,patient,item)
            if item["version"]!=body.version:
                raise HTTPException(409,"The review changed. Refresh before acting.")
            if body.action=="read":
                return self.view(db,patient,item)
            if item["status"] in {"ACKNOWLEDGED","CANCELLED","EXPIRED"}:
                raise HTTPException(409,"This review is closed.")
            if time.time()>=item["expires_at"]:
                item.update(status="EXPIRED",version=item["version"]+1,updated=time.time())
                item["transitions"].append("EXPIRED")
                self.save(db,patient,item,"expired",role)
                # Return the persisted expired state; no acknowledgement occurs.
                return self.view(db,patient,item)
            if body.action=="cancel":
                item["status"]="CANCELLED"
            elif body.action=="help" and item["status"] in {"REVIEW_REQUIRED","EXTRACTION_FAILED","CAREGIVER_REVIEW_REQUESTED"}:
                if item["status"]=="CAREGIVER_REVIEW_REQUESTED":
                    return self.view(db,patient,item)
                if item.get("assistance",{}).get("status")=="DRAFT":
                    return self.view(db,patient,item)
                item["assistance"]={"status":"DRAFT","message":"Please help me understand this transaction review. No payment is requested.","recipient":"Your assigned caregiver"}
            elif body.action=="confirm_help" and item.get("assistance",{}).get("status")=="DRAFT":
                item["assistance"]["status"]="SENT_IN_APP"
                item.update(status="CAREGIVER_REVIEW_REQUESTED",share_with_caregiver=True)
            elif body.action=="cancel_help" and item.get("assistance",{}).get("status")=="DRAFT":
                item["assistance"]["status"]="CANCELLED"
            elif body.action=="resolve" and item["status"]=="CAREGIVER_REVIEW_REQUESTED":
                if not body.resolution:
                    raise HTTPException(422,"Choose a review resolution.")
                item.update(status="REVIEW_REQUIRED" if body.resolution=="reviewed" else "EXTRACTION_FAILED",resolution=body.resolution)
            elif body.action=="acknowledge" and item["status"]=="REVIEW_REQUIRED":
                if not all(item["fields"].get(k) for k in ("merchant","amount","currency")):
                    raise HTTPException(409,"Recipient, amount and currency must be present before acknowledgement.")
                reviewed_flags,current_digest,policy_version=self.flags(db,patient,item)
                if body.risk_digest!=current_digest:
                    raise HTTPException(409,"Risk indicators or policy changed. Refresh and review them again.")
                item.update(status="ACKNOWLEDGED",acknowledged_from_version=item["version"],
                            acknowledged_risk_flags=reviewed_flags,acknowledged_policy_version=policy_version)
            else:
                raise HTTPException(409,"That action is not allowed in this state.")
            item.update(version=item["version"]+1,updated=time.time())
            item["transitions"].append(item["status"])
            self.save(db,patient,item,body.action,role)
            return self.view(db,patient,item)


def router(backend):
    routes=APIRouter(prefix="/api/payments")

    @routes.get("/capabilities")
    def capabilities(account=Depends(backend.authorize())):
        import importlib.util
        executable=os.getenv("DEXTOX_TESSERACT") or shutil.which("tesseract")
        mode=os.getenv("DEXTOX_OCR","tesseract")
        available=bool(importlib.util.find_spec("rapidocr_onnxruntime")) if mode=="rapidocr" else bool(mode!="none" and executable and os.path.isfile(executable))
        return {"ocr_available":available,"ocr_engine":mode,"manual_entry":True,
                "payment_execution":False,"image_retention":False}

    @routes.get("/policy")
    def policy(account=Depends(backend.authorize("caregiver"))):
        return Payments(backend.store).policy(account[0])

    @routes.get("/audit")
    def audit(account=Depends(backend.authorize("caregiver"))):
        return {"events":[{k:e[k] for k in ("action","actor","time","outcome")} for e in backend.store.events_structured(account[0]) if e["action"].startswith("payment_") and e["action"] not in {"payment_created","payment_help","payment_cancel_help"}]}

    @routes.put("/policy")
    def set_policy(body:PaymentPolicy,account=Depends(backend.authorize("caregiver"))):
        return Payments(backend.store).policy(account[0],body)

    @routes.post("/reviews")
    async def create(body:PaymentInput,account=Depends(backend.authorize("patient"))):
        import asyncio
        engine=Payments(backend.store)
        if body.image:
            try:
                Vision.image(body.image)
            except ValueError:
                raise HTTPException(422,"Use a PNG, JPEG or WebP image under 4 megapixels and 1.5 MB.") from None
        item,created=engine.begin(account[0],body)
        if not created:
            return item
        text,confidence,source=body.text,None,"patient_entered"
        if body.image:
            extracted,confidence,source=await asyncio.to_thread(ocr,body.image)
            text="\n".join((extracted,body.text))
        facts=understanding(text)
        uncertain=False
        if body.image:
            from payment_ocr import uncertain_image
            uncertain=uncertain_image(Vision.image(body.image))
        try:
            fields,inconsistent=parse(text)
        except HTTPException:
            # No raw OCR or identifiers survive into the record or provider prompt.
            reason="sensitive_content_rejected" if SENSITIVE.search(text) else "invalid_extraction"
            return engine.finish(account[0],item["id"],dict.fromkeys(("merchant","amount","currency","reference","purpose")),False,None,reason,"not_sent",understanding(""),uncertain)
        for name in fields:
            value=getattr(body,name)
            if value is not None:
                value=money(value) if name=="amount" else safe_text(value)
                if name in {"amount","currency"} and fields[name] and fields[name]!=value:
                    inconsistent=True
                fields[name]=value
        llm_status="not_requested"
        if body.use_llm:
            # Only already-parsed non-secret fields may leave the device; never frames/raw OCR.
            payload=json.dumps(fields,sort_keys=True)
            try:
                spans,intent=await backend.structured_message(payload)
                if spans!=[payload] or intent not in {"request","update","message"}:
                    raise ValueError
                llm_status="validated_extractive"
            except (HTTPException,ValueError,TypeError):
                llm_status="deterministic_fallback"
        if uncertain:
            # Do not promote high OCR token scores on an unreadable frame into trusted amounts.
            fields=dict.fromkeys(fields)
        return engine.finish(account[0],item["id"],fields,inconsistent,confidence,source,llm_status,facts,uncertain)

    @routes.get("/reviews")
    def list_reviews(account=Depends(backend.authorize())):
        engine=Payments(backend.store)
        with backend.store.connect(account[0]) as db:
            return {"reviews":[engine.view(db,account[0],r) for r in backend.store.list(account[0],"payment_review",100)
                               if engine.visible(r,account[1]) and r.get("retain_until",float("inf"))>time.time()]}

    @routes.get("/reviews/{identity}")
    def review(identity:str,account=Depends(backend.authorize())):
        engine=Payments(backend.store)
        with backend.store.connect(account[0]) as db:
            item=engine.read(db,account[0],"payment_review",identity)
            if not engine.visible(item,account[1]):
                raise HTTPException(404,"Review not found.")
            return engine.view(db,account[0],item)

    @routes.post("/reviews/{identity}/actions")
    def action(identity:str,body:PaymentAction,account=Depends(backend.authorize())):
        if (body.action is None)==(body.utterance is None):
            raise HTTPException(422,"Send one labelled action or reviewed supported voice command.")
        command=body.action or PHRASES.get(" ".join(body.utterance.casefold().split()))
        if command not in {"read","cancel","acknowledge","help","confirm_help","cancel_help","resolve"}:
            raise HTTPException(422,"Unsupported payment review command.")
        return Payments(backend.store).action(*account,identity,body.model_copy(update={"action":command}))

    return routes
