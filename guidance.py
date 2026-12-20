"""Explicit, patient-controlled activity state; no model-driven transitions."""
import json
import time
import uuid

INTENTS = {"confirm step": "confirm", "help": "help", "repeat": "repeat",
           "simpler explanation": "simpler", "complete activity": "complete",
           "pause activity": "pause", "resume activity": "resume",
           "restart activity": "restart", "dismiss activity": "dismiss"}
INTENTS.update({'skip step':'skip','cancel activity':'cancel','request activity help':'assist','re-explain':'simpler'})
ACTIONS = set(INTENTS.values())
LEVELS = {"concise", "standard", "guided"}


class Guidance:
    def __init__(self, store):
        self.store = store

    def decode(self, value):
        return json.loads(self.store.cipher.decrypt(value))

    def encode(self, value):
        return self.store.cipher.encrypt(json.dumps(value).encode())

    def definition(self, db, patient, activity_id):
        row = db.execute("SELECT ciphertext FROM records WHERE patient=? AND kind='activity' "
                         "AND id=? AND updated>?", (patient, activity_id, time.time() - self.store.retention)).fetchone()
        if not row:
            raise KeyError("Activity unavailable.")
        item = self.decode(row[0])
        if not all(item[key] for key in ("approved", "visible", "active")):
            raise KeyError("Activity unavailable.")
        return item

    def preference(self, patient, level=None, large_text=None, actor='patient'):
        with self.store.connect(patient) as db:
            db.execute("BEGIN IMMEDIATE")
            row = db.execute("SELECT ciphertext FROM assistance_preferences WHERE patient=?", (patient,)).fetchone()
            preference = self.decode(row[0]) if row else {"level": "standard", "large_text": False, "updated": None}
            preference.setdefault("large_text", False)
            if level is not None:
                if level not in LEVELS:
                    raise ValueError("Choose a supported assistance level.")
                preference.update(level=level, updated=time.time())
                if large_text is not None:
                    preference["large_text"] = large_text
                db.execute("INSERT OR REPLACE INTO assistance_preferences VALUES (?, ?)",
                           (patient, self.encode(preference)))
                self.store._event(db, patient, actor, "assistance_preference", "", "success")
            row = db.execute("SELECT ciphertext FROM assistance_preferences WHERE patient=?", (patient,)).fetchone()
        return preference

    def view(self, db, patient, session):
        result = {key: session[key] for key in ("id", "activity_id", "definition_version", "version",
                  "status", "confirmed_steps", "created", "updated")}
        try:
            definition = self.definition(db, patient, session["activity_id"])
        except KeyError:
            return dict(result, available=False, instruction=None, message="Activity unavailable. Ask your caregiver.")
        if definition["version"] != session["definition_version"]:
            return dict(result, available=False, instruction=None,
                        message="The approved instructions changed. Restart to use the current version.")
        expires_at = session.get('expires_at', session['created'] + 86400)
        expired = time.time() >= expires_at and session['status'] not in {'completed','dismissed','cancelled'}
        pref = db.execute("SELECT ciphertext FROM assistance_preferences WHERE patient=?", (patient,)).fetchone()
        level = self.decode(pref[0])["level"] if pref else "standard"
        mode = session.get("presentation") or level
        step = None
        image = None
        image_alt = None
        required_objects = []
        skip_allowed = False
        if not expired and session["status"] == "active" and session["confirmed_steps"] < len(definition["steps"]):
            approved = definition["steps"][session["confirmed_steps"]]
            required_objects = approved.get('required_objects', [])
            skip_allowed = approved.get('skip_allowed', False)
            field = "simple" if mode in {"simpler", "concise"} else "help" if mode in {"help", "guided"} else "text"
            step = approved.get(field) or approved["text"]
            image, image_alt = approved.get("image"), approved.get("image_alt")
        state = {'active':'IN_PROGRESS','paused':'PAUSED','completed':'COMPLETED',
                 'dismissed':'CANCELLED','cancelled':'CANCELLED'}.get(session['status'],'READY')
        if session.get('needs_assistance') and session['status']=='active': state='NEEDS_ASSISTANCE'
        if expired: state='EXPIRED'
        observation=session.get('observation')
        if observation and session['status']=='active' and not session.get('needs_assistance') and not expired:
            state='AWAITING_CONFIRMATION'
        if observation and time.time()-observation['observed_at']>30:
            observation=dict(observation,status='stale',message='Camera feedback expired. Scan again or confirm manually.')
        return dict(result, available=not expired, message='Session expired. Restart the approved activity.' if expired else '', title=definition["title"], instruction=step,
                    language_status=session.get('language_status','deterministic_approved_variant'),
                    workflow_state=state, expires_at=expires_at, expired=expired,
                    required_objects=required_objects, skip_allowed=skip_allowed,
                    skipped_steps=session.get('skipped_steps',[]), observation=observation,
                    manual_confirmations=session['confirmed_steps']-len(session.get('skipped_steps',[])),
                    completed_with_skips=session['status']=='completed' and bool(session.get('skipped_steps')),
                    needs_assistance=session.get('needs_assistance',False),
                    image=image, image_alt=image_alt,
                    large_text=self.decode(pref[0]).get("large_text", False) if pref else False,
                    step_count=len(definition["steps"]), assistance_level=level, presentation=mode,
                    presentation_reason="Requested for this step; your saved preference is unchanged."
                    if session.get("presentation") else "Your selected assistance level.",
                    source={"activity_id": definition["id"], "version": definition["version"],
                            "source": definition["source"], "approved": True, "account_scope": patient})

    def sessions(self, patient):
        with self.store.connect(patient) as db:
            return [self.view(db, patient, self.decode(row[0])) for row in db.execute(
                "SELECT ciphertext FROM activity_sessions WHERE patient=? ORDER BY rowid DESC", (patient,)).fetchall()]

    def change(self, patient, activity_id=None, session_id=None, action=None, expected_version=None, observation=None, language_status=None):
        with self.store.connect(patient) as db:
            db.execute("BEGIN IMMEDIATE")
            if session_id is None:
                definition = self.definition(db, patient, activity_id)
                # A repeated Start resumes the existing unfinished session, never skips a step.
                for row in db.execute("SELECT ciphertext FROM activity_sessions WHERE patient=?", (patient,)).fetchall():
                    previous = self.decode(row[0])
                    if previous["activity_id"] == activity_id and previous["status"] in {"active", "paused"} and time.time()<previous.get('expires_at',previous['created']+86400):
                        return self.view(db, patient, previous)
                now = time.time()
                session = dict(id=str(uuid.uuid4()), activity_id=activity_id, definition_version=definition["version"],
                               status="active", confirmed_steps=0, version=1, presentation=None, created=now, updated=now,
                               expires_at=now+definition.get('session_minutes',1440)*60,skipped_steps=[],needs_assistance=False)
                action = "start"
            else:
                row = db.execute("SELECT ciphertext FROM activity_sessions WHERE patient=? AND id=?",
                                 (patient, session_id)).fetchone()
                if not row:
                    raise KeyError("Session unavailable.")
                session = self.decode(row[0])
                if session["version"] != expected_version:
                    raise ValueError("Session changed. Refresh before acting.")
                if action not in ACTIONS | {'observe'}:
                    raise ValueError("Unsupported action.")
                if action in {'dismiss','cancel'}:
                    if session['status'] in {'completed','dismissed','cancelled'}:
                        raise ValueError('This session is closed.')
                    session["status"] = "dismissed" if action=='dismiss' else 'cancelled'
                else:
                    definition = self.definition(db, patient, session["activity_id"])
                    if action!='restart' and time.time()>=session.get('expires_at',session['created']+86400):
                        raise ValueError('Session expired. Restart the approved activity.')
                    if action != "restart" and definition["version"] != session["definition_version"]:
                        raise ValueError("Instructions changed. Restart this activity.")
                    if action == "restart":
                        session.update(status="active", confirmed_steps=0, presentation=None,
                                       expires_at=time.time()+definition.get('session_minutes',1440)*60,
                                       skipped_steps=[],observation=None,needs_assistance=False,
                                       definition_version=definition["version"])
                    elif action == "resume" and (session["status"] == "paused" or session.get('needs_assistance')):
                        session["status"] = "active"
                        session['needs_assistance']=False
                    elif session["status"] != "active":
                        raise ValueError("Resume or restart before continuing.")
                    elif action == "pause":
                        session["status"] = "paused"
                    elif action == "complete":
                        if session["confirmed_steps"] != len(definition["steps"]):
                            raise ValueError("Confirm every step before completing the activity.")
                        session["status"] = "completed"
                    elif action in {"confirm", "help", "repeat", "simpler",'skip','assist','observe'}:
                        if session["confirmed_steps"] >= len(definition["steps"]):
                            raise ValueError("All steps are confirmed. Complete or restart the activity.")
                        if action in {'confirm','skip'}:
                            if session.get('needs_assistance'):
                                raise ValueError('Resume explicitly before continuing.')
                            if action=='skip':
                                if not definition['steps'][session['confirmed_steps']].get('skip_allowed',False):
                                    raise ValueError('This step is not approved for skipping. Cancel or request help.')
                                session.setdefault('skipped_steps',[]).append(session['confirmed_steps'])
                            session["confirmed_steps"] += 1
                            session["presentation"] = None
                            session['observation']=None
                        elif action=='assist':
                            session['needs_assistance']=True
                        elif action=='observe':
                            required=definition['steps'][session['confirmed_steps']].get('required_objects',[])
                            labels={v['label'].casefold() for v in observation.get('detections',[]) if v['confidence']>=.6}
                            missing=[v for v in required if v.casefold() not in labels]
                            session['observation']=dict(observation,observed_at=time.time(),missing=missing,
                                status=observation.get('failure') or ('objects_seen' if required and not missing else 'missing_objects' if missing else 'no_requirements'),
                                message='Camera feedback is not proof of task completion. Confirm manually, scan again or request help.')
                        elif action in {"help", "simpler"}:
                            session["presentation"] = action
                            if language_status is not None:
                                session['language_status']=language_status
                    else:
                        raise ValueError("This action is not valid now.")
                session.update(version=session["version"] + 1, updated=time.time())
            db.execute("INSERT OR REPLACE INTO activity_sessions VALUES (?, ?, ?)",
                       (patient, session["id"], self.encode(session)))
            self.store._event(db, patient, "patient", "activity_" + action, session["id"], "success")
            return self.view(db, patient, session)
