"""Phase 04A: deterministic scoped snapshots, never an action-authority token."""
import hashlib
import json
import sqlite3
import time
from contextlib import nullcontext
from datetime import datetime, timezone

from cryptography.fernet import InvalidToken
from fastapi import APIRouter, Depends, HTTPException, Query
from pydantic import BaseModel, ConfigDict, Field

from guidance import Guidance

FRESH_SECONDS = 60


class ContextSnapshot(BaseModel):
    account_scope: str
    current_time_utc: str
    generated_at: float
    valid_until: float
    snapshot_token: str
    selected_session_id: str | None
    selection_required: bool
    active_task: dict | None
    active_tasks: list[dict]
    paused_tasks: list[dict]
    unavailable_sessions: list[dict]
    preferences: dict
    approved_information: list[dict]
    scheduled_activities: list[dict]
    recent_interactions: list[dict]
    limitations: list[str]


class ValidateContext(BaseModel):
    model_config = ConfigDict(extra="forbid")
    snapshot_token: str = Field(min_length=1, max_length=4096)


class ContextRepository:
    """All source reads share one SQLite snapshot; no model or network calls."""
    def __init__(self, store):
        self.store = store
        self.guidance = Guidance(store)

    def records(self, db, patient, kind, now):
        return [self.guidance.decode(row[0]) for row in db.execute(
            "SELECT ciphertext FROM records WHERE patient=? AND kind=? AND updated>? ORDER BY id",
            (patient, kind, now - self.store.retention)).fetchall()]

    def collect(self, patient, session_id=None, expected_version=None, connection=None):
        now = time.time()
        with (self.store.connect(patient) if connection is None else nullcontext(connection)) as db:
            if not db.in_transaction:
                db.execute("BEGIN")
            sessions = [self.guidance.view(db, patient, self.guidance.decode(row[0])) for row in db.execute(
                "SELECT ciphertext FROM activity_sessions WHERE patient=? ORDER BY id", (patient,)).fetchall()]
            requested = next((s for s in sessions if s["id"] == session_id), None)
            if session_id and requested is None:
                raise HTTPException(404, "Session unavailable in this account.")
            if expected_version is not None and (not requested or requested["version"] != expected_version):
                raise HTTPException(409, "Workflow changed. Retrieve fresh context.")
            active = [s for s in sessions if s["available"] and s["status"] == "active"]
            paused = [s for s in sessions if s["available"] and s["status"] == "paused"]
            current = requested if requested and requested["available"] else None
            if not session_id and len(active) == 1:
                current = active[0]
            for session in sessions:
                session["current_step"] = (session["confirmed_steps"] + 1 if session.get("instruction") else None)
                session["last_confirmed_step"] = max((i+1 for i in range(session['confirmed_steps'])
                    if i not in session.get('skipped_steps',[])),default=None)
            preference = db.execute("SELECT ciphertext FROM assistance_preferences WHERE patient=?", (patient,)).fetchone()
            preferences = self.guidance.decode(preference[0]) if preference else {"level": "standard", "large_text": False}
            preferences.setdefault("large_text", False)
            profiles = {p["id"] for p in self.records(db, patient, "profile", now) if p.get("consent")}
            memories = [m for m in self.records(db, patient, "memory", now)
                        if all(m.get(k) for k in ("approved", "visible", "active"))
                        and (not m.get("profile_id") or m["profile_id"] in profiles)]
            information = [{k: m.get(k) for k in ("id", "version", "subject", "description", "source", "updated")}
                           | {"expires_at": m["updated"] + self.store.retention} for m in memories]
            reminders = [self.guidance.decode(row[0]) for row in db.execute(
                "SELECT ciphertext FROM reminders WHERE patient=? ORDER BY id", (patient,)).fetchall()]
            scheduled = [{k: r[k] for k in ("id", "version", "title", "due_at", "status", "updated")}
                         for r in reminders if r["status"] == "pending" and self.store._reminder_valid(db, patient, r)]
            # No prompts, transcripts, credential material, record targets or private caregiver events.
            interactions = [dict(action=row[0], timestamp=row[1]) for row in db.execute(
                "SELECT action,time FROM audit_events WHERE patient=? AND actor='patient' AND time>? "
                "AND (action LIKE 'activity_%' OR action IN ('choice_select','message_confirm','assistance_preference')) "
                "ORDER BY time DESC,id DESC LIMIT 20", (patient, now - 86400)).fetchall()]
        return dict(account_scope=patient, selected_session_id=session_id,
            selection_required=not session_id and len(active) > 1,
            active_task=current, active_tasks=active, paused_tasks=paused,
            unavailable_sessions=[{k: s[k] for k in ("id", "version", "status", "message")}
                                  for s in sessions if not s["available"]],
            preferences=preferences, approved_information=information, scheduled_activities=scheduled,
            recent_interactions=interactions,
            limitations=["UTC server time; patient timezone and language are not inferred.",
                         "Approved information is a scoped inventory, not semantic relevance ranking.",
                         "No automatic session selection when multiple activities are active.",
                         "Snapshot validation never authorizes or executes an action."])


class ContextService:
    def __init__(self, store):
        self.store = store
        self.repository = ContextRepository(store)

    @staticmethod
    def digest(data):
        return hashlib.sha256(json.dumps(data, sort_keys=True, separators=(",", ":")).encode()).hexdigest()

    def snapshot(self, patient, session_id=None, expected_version=None):
        data = self.repository.collect(patient, session_id, expected_version)
        now = time.time()
        payload = dict(scope=patient, session_id=session_id, digest=self.digest(data), issued_at=now)
        token = self.store.cipher.encrypt(json.dumps(payload).encode()).decode()
        self.store.audit(patient, "system", "context_read")
        return ContextSnapshot(**data, generated_at=now, valid_until=now + FRESH_SECONDS,
            current_time_utc=datetime.fromtimestamp(now, timezone.utc).isoformat(), snapshot_token=token)

    def validate(self, patient, token):
        try:
            payload = json.loads(self.store.cipher.decrypt(token.encode(), ttl=FRESH_SECONDS))
            if payload["scope"] != patient or not 0 <= time.time() - payload["issued_at"] < FRESH_SECONDS:
                raise InvalidToken
            data = self.repository.collect(patient, payload["session_id"])
            if self.digest(data) != payload["digest"]:
                raise InvalidToken
        except (InvalidToken, ValueError, KeyError, TypeError):
            self.store.audit(patient, "system", "context_stale")
            raise HTTPException(409, "Context changed, expired or is invalid. Retrieve fresh context.") from None
        self.store.audit(patient, "system", "context_validated")
        return {"valid": True, "valid_until": payload["issued_at"] + FRESH_SECONDS,
                "action_authorized": False}


def router(backend):
    routes = APIRouter(prefix="/api/context")

    def execute(operation):
        try:
            return operation()
        except (sqlite3.Error, InvalidToken, json.JSONDecodeError):
            raise HTTPException(503, "Context temporarily unavailable. Try again.") from None

    @routes.get("", response_model=ContextSnapshot)
    def context(session_id: str | None = Query(default=None, min_length=1, max_length=36),
                expected_version: int | None = Query(default=None, ge=1),
                account=Depends(backend.authorize())):
        if expected_version is not None and session_id is None:
            raise HTTPException(422, "Expected version requires a selected session.")
        return execute(lambda: ContextService(backend.store).snapshot(account[0], session_id, expected_version))

    @routes.post("/validate")
    def validate(body: ValidateContext, account=Depends(backend.authorize())):
        return execute(lambda: ContextService(backend.store).validate(account[0], body.snapshot_token))

    return routes
