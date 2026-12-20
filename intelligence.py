"""Scoped decision support and confirm-before-send in-app communication."""
import json
import time
import uuid
from typing import Literal
from time import perf_counter

from fastapi import APIRouter, Depends, HTTPException
from pydantic import BaseModel, ConfigDict, Field


class Strict(BaseModel):
    model_config = ConfigDict(extra="forbid")


class Approved(Strict):
    source: str = Field(min_length=1, max_length=120, pattern=r"\S")
    approved: bool = False
    visible: bool = False
    active: bool = True


class Option(Strict):
    time_periods: list[Literal['morning','afternoon','evening','night']] = Field(default_factory=list,max_length=4)
    required_objects: list[str] = Field(default_factory=list,max_length=10)
    activity_id: str | None = Field(default=None,max_length=36)
    label: str = Field(min_length=1, max_length=120, pattern=r"\S")
    reason: str = Field(min_length=1, max_length=300, pattern=r"\S")
    contexts: list[str] = Field(default_factory=list, max_length=12)
    allowed: bool = True
    priority: int = Field(default=0, ge=0, le=10)
    available: bool = True
    simple_label: str | None = Field(default=None, min_length=1, max_length=120)
    image: str | None = Field(default=None, pattern=r"^/assets/pictures/[A-Za-z0-9_-]+\.(png|jpg|webp)$")
    image_alt: str | None = Field(default=None, min_length=1, max_length=300)


class Choice(Approved):
    title: str = Field(min_length=1, max_length=120, pattern=r"\S")
    options: list[Option] = Field(min_length=0, max_length=1000)
    category: str = Field(default="general", pattern="^(general|clothing|entertainment|activity|food|communication|belongings|routine)$")


class Contact(Approved):
    name: str = Field(min_length=1, max_length=120, pattern=r"\S")
    channel: str = Field(default="caregiver_inbox", pattern="^caregiver_inbox$")


class Recommend(Strict):
    utc_offset_minutes: int | None = Field(default=None,ge=-840,le=840)
    choice_id: str = Field(max_length=36)
    context: str = Field(default="", max_length=300)
    environment: str = Field(default="", max_length=120)
    use_llm: bool = False
    review_required: bool = False


class Selection(Strict):
    option: int | None = Field(default=None, ge=0)
    feedback: str | None = Field(default=None, pattern="^(like|dislike)$")
    version: int | None = Field(default=None, ge=1)
    review_only: bool = False


class ChoiceAction(Strict):
    version: int = Field(ge=1)
    action: str | None = Field(default=None, max_length=40)
    utterance: str | None = Field(default=None, max_length=100)
    contact_id: str | None = Field(default=None, max_length=36)


class ChoicePreference(Strict):
    action: str = Field(pattern="^(consent|reset|set)$")
    enabled: bool | None = None
    choice_id: str | None = Field(default=None, max_length=36)
    option: int | None = Field(default=None, ge=0)
    weight: int | None = Field(default=None, ge=-5, le=5)
    expected_revision: str | None = Field(default=None, max_length=36)


class Draft(Strict):
    contact_id: str = Field(max_length=36)
    text: str = Field(min_length=1, max_length=1000, pattern=r"\S")
    use_llm: bool = False


class MessageAction(Strict):
    action: str = Field(pattern="^(confirm|cancel)$")
    version: int = Field(ge=1)


def eligible(item):
    return all(item.get(key) for key in ("approved", "visible", "active"))


class Intelligence:
    def __init__(self, store):
        self.store = store

    def decode(self, blob):
        return json.loads(self.store.cipher.decrypt(blob))

    def get(self, db, patient, kind, identity, approved=False):
        started=perf_counter()
        row = db.execute("SELECT ciphertext FROM records WHERE patient=? AND kind=? AND id=? AND updated>?",
                         (patient, kind, identity, time.time() - self.store.retention)).fetchone()
        self.store.measure(patient,"choice_source_sql_ms",(perf_counter()-started)*1000)
        if not row:
            raise HTTPException(404, "Item unavailable.")
        item = self.decode(row[0])
        if approved and not eligible(item):
            raise HTTPException(404, "Item unavailable.")
        return item

    def put(self, db, patient, kind, item, action, actor="patient"):
        db.execute("INSERT OR REPLACE INTO records VALUES (?, ?, ?, ?, ?)",
                   (patient, kind, item["id"], item["updated"],
                    self.store.cipher.encrypt(json.dumps(item).encode())))
        self.store._event(db, patient, actor, action, item["id"], "success")
        return item

    def new(self, **fields):
        now = time.time()
        return dict(fields, id=str(uuid.uuid4()), version=1, created=now, updated=now)

    def recommend(self, patient, body):
        from choice_support import ChoiceEngine
        return ChoiceEngine(self).recommend(patient, body)

    def select(self, patient, identity, body):
        from choice_support import ChoiceEngine
        return ChoiceEngine(self).change(patient, identity, selection=body)

    def draft(self, patient, body, spans, intent, generator):
        with self.store.connect(patient) as db:
            db.execute("BEGIN IMMEDIATE")
            contact = self.get(db, patient, "contact", body.contact_id, True)
            item = self.new(contact_id=contact["id"], contact_version=contact["version"], recipient=contact["name"],
                text=" ".join(spans), intent=intent, generator=generator, status="draft",
                expires_at=time.time() + 300, delivery="not_sent")
            return self.put(db, patient, "message", item, "message_draft")

    def message_action(self, patient, identity, body):
        with self.store.connect(patient) as db:
            db.execute("BEGIN IMMEDIATE")
            item = self.get(db, patient, "message", identity)
            if item.get("retain_until",float("inf")) <= time.time():
                raise HTTPException(404,"Message is no longer retained.")
            if item["status"] == "sent" and body.action == "confirm":
                return item  # Same draft can enter the inbox at most once, including concurrent retries.
            if item["version"] != body.version or item["status"] != "draft":
                raise HTTPException(409, "Draft changed or is no longer pending.")
            if body.action == "confirm":
                if item.get("bridge") and item.get("workflow_state")!="READY_FOR_REVIEW":
                    raise HTTPException(409,"Clarify the meaning and select a recipient before confirmation.")
                for source in item.get("context",[]):
                    is_memory=source['kind']=='patient_selected_approved_memory'
                    current=self.get(db,patient,'memory' if is_memory else 'message',source['id'],is_memory)
                    if current['version']!=source['version'] or (not is_memory and (current['status']!='sent' or current.get('retain_until',float('inf'))<=time.time())):
                        raise HTTPException(409,"Selected context changed. Create a fresh draft and review it.")
                contact = self.get(db, patient, "contact", item["contact_id"], True)
                if contact["version"] != item["contact_version"] or time.time() >= item["expires_at"]:
                    raise HTTPException(409, "Confirmation expired or recipient changed. Create a new draft.")
                item.update(status="sent", delivery="in_app_caregiver_inbox", sent_at=time.time())
                if item.get("bridge"):
                    item.update(workflow_state="DELIVERED",confirmed_from_version=body.version)
                    item["transitions"].extend(["CONFIRMED","DELIVERED"])
            else:
                item.update(status="cancelled")
                if item.get("bridge"):
                    item["workflow_state"]="CANCELLED";item["transitions"].append("CANCELLED")
            item.update(version=item["version"] + 1, updated=time.time())
            return self.put(db, patient, "message", item, "message_" + body.action)


def router(backend):
    from choice_support import ChoiceEngine, COMMANDS
    routes = APIRouter(prefix="/api/intelligence")

    @routes.get("/catalog")
    def catalog(account=Depends(backend.authorize())):
        patient, role = account
        return {kind: [item for item in backend.store.list(patient, kind)
                       if role == "caregiver" or eligible(item)] for kind in ("choice", "contact")}

    def register(kind, model):
        def save(body, identity=None, account=Depends(backend.authorize("caregiver"))):
            if kind == "choice":
                for option in body.options:
                    if option.image and (not option.image_alt or not (backend.ROOT / "web" / option.image.removeprefix("/assets/")).is_file()):
                        raise HTTPException(422, "Choose an installed picture with alternative text.")
            try:
                return backend.store.save(account[0], kind, body.model_dump(), identity)
            except KeyError:
                raise HTTPException(404, "Item unavailable.") from None
        save.__annotations__["body"] = model
        routes.add_api_route("/" + kind, save, methods=["POST"])
        # Query identity also supports updates; separate path prevents accidental new records.
        def update(identity: str, body, account=Depends(backend.authorize("caregiver"))):
            return save(body, identity, account)
        update.__annotations__["body"] = model
        routes.add_api_route("/" + kind + "/{identity}", update, methods=["PUT"])
    register("choice", Choice)
    register("contact", Contact)

    @routes.post("/recommend")
    async def recommend(body: Recommend, account=Depends(backend.authorize("patient"))):
        engine=ChoiceEngine(Intelligence(backend.store))
        result=engine.recommend(account[0],body)
        if not body.use_llm:
            return result
        llm_status = "deterministic"
        if body.use_llm:
            try:
                question = json.dumps([{'label':o['label'],'reason':o['reason']} for o in result['options']],sort_keys=True)
                spans, intent = await backend.structured_message(question)
                if spans != [question.strip()] or intent not in {"request", "update", "message"}:
                    raise HTTPException(502, "Unsupported language output.")
                llm_status = "validated_approved_explanations"
            except (HTTPException,ValueError,TypeError):
                llm_status = "deterministic_fallback"
        # Model output cannot add candidates, alter ranking or authorize a selection.
        return engine.language_result(account[0],result['id'],result['version'],llm_status)

    @routes.post("/choices/{identity}/select")
    def select(identity: str, body: Selection, account=Depends(backend.authorize("patient"))):
        return Intelligence(backend.store).select(account[0], identity, body)

    @routes.get("/choices/{identity}")
    def get_choice(identity: str, account=Depends(backend.authorize("patient"))):
        return ChoiceEngine(Intelligence(backend.store)).change(account[0], identity)

    @routes.get('/choice-sessions')
    def choice_sessions(account=Depends(backend.authorize('patient'))):
        engine=ChoiceEngine(Intelligence(backend.store))
        available=[]
        for run in backend.store.list(account[0],'choice_run',100):
            if run['status'] not in {'pending','review'}: continue
            try:
                available.append(engine.change(account[0],run['id']))
            except HTTPException as exc:
                if exc.status_code not in {404,409}: raise
            if len(available)>=20: break
        return {'sessions':available}

    @routes.post("/choices/{identity}/actions")
    def choice_action(identity: str, body: ChoiceAction, account=Depends(backend.authorize("patient"))):
        if (body.action is None) == (body.utterance is None):
            raise HTTPException(422, "Send exactly one choice action or supported phrase.")
        command = body.action or COMMANDS.get(" ".join(body.utterance.casefold().split()))
        if command not in set(COMMANDS.values()):
            raise HTTPException(422, "Unsupported choice command.")
        return ChoiceEngine(Intelligence(backend.store)).change(account[0], identity, body.model_copy(update={"action":command}))

    @routes.get("/choice-preferences")
    def preferences(account=Depends(backend.authorize())):
        return ChoiceEngine(Intelligence(backend.store)).preference_action(account[0])

    @routes.post("/choice-preferences")
    def preferences_action(body: ChoicePreference, account=Depends(backend.authorize())):
        return ChoiceEngine(Intelligence(backend.store)).preference_action(account[0], body, account[1])

    @routes.get("/choice-history")
    def choice_history(account=Depends(backend.authorize())):
        return {"selections": [{k:run.get(k) for k in ("id","choice_id","choice_version","selected","feedback","learning_consent","status","updated")}
            for run in backend.store.list(account[0], "choice_run",100) if run["status"] in {"selected","rejected","cancelled"}]}

    @routes.get("/choice-management")
    def management(account=Depends(backend.authorize("caregiver"))):
        runs=backend.store.list(account[0],"choice_run",100)
        draft_ids={r.get("caregiver_draft_id") for r in runs}
        return {"recommendations":[ChoiceEngine.view(r) for r in runs],
                "assistance":[m for m in backend.store.list(account[0],"message")
                    if m["id"] in draft_ids and m.get("generator")=="approved_choice_template" and m['status']=='sent'],
                "events":[{k:e[k] for k in ("action","actor","time","outcome")} for e in
                    backend.store.events_structured(account[0]) if "choice" in e["action"]]}

    @routes.post("/drafts")
    async def draft(body: Draft, account=Depends(backend.authorize("patient"))):
        spans, intent, generator = [body.text.strip()], "message", "local_verbatim"
        if body.use_llm:
            spans, intent = await backend.structured_message(body.text)
            generator = "structured_llm_extractive"
        return Intelligence(backend.store).draft(account[0], body, spans, intent, generator)

    @routes.post("/messages/{identity}/actions")
    def send(identity: str, body: MessageAction, account=Depends(backend.authorize("patient"))):
        return Intelligence(backend.store).message_action(account[0], identity, body)

    @routes.get("/messages")
    def messages(account=Depends(backend.authorize())):
        items = backend.store.list(account[0], "message")
        return {"messages": [item for item in items if (account[1] == "patient" or item["status"] == "sent") and item.get("retain_until",float("inf"))>time.time()]}

    return routes
