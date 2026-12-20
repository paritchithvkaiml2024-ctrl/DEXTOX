"""Deterministic, patient-controlled two-choice sessions on existing encrypted records."""
import time
from time import perf_counter
from datetime import datetime, timezone, timedelta

from fastapi import HTTPException

from context_engine import ContextRepository, ContextService

COMMANDS = {"select first option":"first", "select second option":"second", "show another option":"another",
            "repeat options":"repeat", "explain recommendation":"explain", "reject both options":"reject",
            "cancel choices":"cancel", "ask caregiver":"caregiver"}
COMMANDS.update({"confirm choice":"confirm", "go back":"back", "simplify choices":"simpler",
                 "reject first option":"reject_first", "reject second option":"reject_second"})
COMMANDS.update({'முதல் விருப்பம்':'first','இரண்டாவது விருப்பம்':'second','உறுதி செய்':'confirm',
                 'மீண்டும்':'repeat','ரத்து செய்':'cancel','உதவி':'caregiver'})


class ChoiceEngine:
    @staticmethod
    def period(offset):
        if offset is None:return None
        hour=(datetime.fromtimestamp(time.time(),timezone.utc)+timedelta(minutes=offset)).hour
        return 'morning' if 5<=hour<12 else 'afternoon' if 12<=hour<17 else 'evening' if 17<=hour<22 else 'night'
    def __init__(self, intelligence):
        self.io = intelligence
        self.store = intelligence.store

    def events(self, db, patient):
        return [dict(self.io.decode(r[1]),sequence=r[0]) for r in db.execute(
            "SELECT rowid,ciphertext FROM records WHERE patient=? AND kind='choice_preference_event' ORDER BY rowid",
            (patient,)).fetchall()]

    def preferences(self, db, patient):
        events = self.events(db, patient)
        enabled = True  # Legacy explicit like/dislike is per-selection consent; never passive learning.
        reset_at = 0
        reset_sequence = 0
        for event in events:
            if event["action"] == "consent":
                enabled = event["enabled"]
            elif event["action"] == "reset":
                reset_at = event["created"]
                reset_sequence=event['sequence']
        return dict(enabled=enabled, reset_at=reset_at, reset_sequence=reset_sequence, revision=events[-1]["id"] if events else None, history=events)

    def weights(self, db, patient, choice, preferences, evidence=None):
        if not preferences["enabled"]:
            return {}
        records = []
        for row in db.execute("SELECT rowid,ciphertext FROM records WHERE patient=? AND kind='choice_run' AND updated>? AND rowid>?",
                              (patient,time.time()-self.store.retention,preferences['reset_sequence'])).fetchall():
            run = self.io.decode(row[1])
            if (run["choice_id"] == choice["id"] and run["choice_version"] == choice["version"]
                    and run['status']=='selected' and run.get("feedback") and run.get("learning_consent", True)):
                if evidence is not None:
                    key=run['selected'];count,balance=evidence.get(key,(0,0))
                    evidence[key]=(count+1,balance+(1 if run['feedback']=='like' else -1))
                records.append(dict(created=run["updated"],sequence=row[0], action="feedback", option=run["selected"],
                                    weight=1 if run["feedback"] == "like" else -1))
        records += [e for e in preferences["history"] if e['sequence'] > preferences['reset_sequence']
                    and e["action"] == "set" and e["choice_id"] == choice["id"] and e["choice_version"] == choice["version"]]
        weights = {}
        for item in sorted(records, key=lambda e: e['sequence']):
            index = item["option"]
            weights[index] = item["weight"] if item["action"] == "set" else max(-5, min(5, weights.get(index, 0) + item["weight"]))
        return weights

    def preference_action(self, patient, body=None, role="patient"):
        with self.store.connect(patient) as db:
            db.execute("BEGIN IMMEDIATE")
            if body:
                current = self.preferences(db, patient)
                if "expected_revision" in body.model_fields_set and body.expected_revision != current["revision"]:
                    raise HTTPException(409, "Preferences changed. Refresh before correcting them.")
                if role == "caregiver" and body.action == "consent" and body.enabled:
                    raise HTTPException(403, "Only the patient can enable personalization.")
                data = body.model_dump()
                data["actor"] = role
                if body.action == "consent" and body.enabled is None:
                    raise HTTPException(422, "Choose whether personalization is enabled.")
                if body.action == "set":
                    if body.choice_id is None or body.option is None or body.weight is None:
                        raise HTTPException(422, "Select an approved option and a weight.")
                    choice = self.io.get(db, patient, "choice", body.choice_id, True)
                    if body.option >= len(choice["options"]) or not choice["options"][body.option]["allowed"]:
                        raise HTTPException(422, "Choose an allowed option.")
                    data["choice_version"] = choice["version"]
                event = self.io.new(**data)
                self.io.put(db, patient, "choice_preference_event", event, "choice_preference_" + body.action, actor=role)
            result=self.preferences(db, patient)
            return {k:v for k,v in result.items() if k not in {'history','reset_sequence'}} | {
                'history':[{k:v for k,v in event.items() if k!='sequence'} for event in result['history']]}

    def context(self, patient, db):
        # Reuse Phase 04A rather than inventing task, timezone, weather or memory context.
        data=ContextRepository(self.store).collect(patient, connection=db)
        data['approved_activities']=[{k:a[k] for k in ('id','title','version')} for a in
            ContextRepository(self.store).records(db,patient,'activity',time.time()) if all(a.get(k) for k in ('approved','visible','active'))]
        return data

    def recommend(self, patient, body):
        started=perf_counter()
        with self.store.connect(patient) as db:
            db.execute("BEGIN IMMEDIATE")
            context = self.context(patient, db)
            choice = self.io.get(db, patient, "choice", body.choice_id, True)
            pref = self.preferences(db, patient)
            evidence={}
            weights = self.weights(db, patient, choice, pref,evidence)
            period=self.period(getattr(body,'utc_offset_minutes',None))
            available_objects={d['label'].casefold() for s in context['active_tasks']
                for d in (s.get('observation') or {}).get('detections',[])
                if time.time()-(s.get('observation') or {}).get('observed_at',0)<=30 and d['confidence']>=.6}
            activities={a['id'] for a in context['approved_activities']}
            routine_words = " ".join(s.get("title", "") for s in context["active_tasks"])
            tags = set((body.context + " " + body.environment + " " + routine_words).casefold().split())
            request_tags=set(body.context.casefold().split())
            routine_tags=set(routine_words.casefold().split())
            environment_tags=set(body.environment.casefold().split())
            loaded=perf_counter()
            candidates = []
            seen_labels=set()
            conflicts=0
            for index, option in enumerate(choice["options"]):
                if (not option["allowed"] or not option.get("available", True)
                    or any(v.casefold() not in available_objects for v in option.get('required_objects',[]))
                    or (option.get('activity_id') and option['activity_id'] not in activities)):
                    conflicts+=int(weights.get(index,0)>0)
                    continue
                label=option.get("simple_label") or option["label"]
                if label.strip().casefold() in seen_labels:
                    continue
                seen_labels.add(label.strip().casefold())
                matches = sum(tag.casefold() in tags for tag in option["contexts"])
                learned = weights.get(index, 0)
                time_score=2 if period and period in option.get('time_periods',[]) else 0
                samples,balance=evidence.get(index,(0,0))
                candidates.append(dict(index=index, label=option.get("simple_label") or option["label"],
                    reason=option["reason"], image=option.get("image"), image_alt=option.get("image_alt"),
                    context_matches=matches, feedback_adjustment=learned, score=option["priority"] + 2 * matches + learned + time_score,
                    preference_evidence=dict(confirmed_feedback_samples=samples,strength=round(abs(balance)/(samples+3),3),
                        interpretation='Bounded feedback-consistency strength, not probability or clinical confidence.'),
                    reason_codes=["approved_available"]+
                        (["explicit_context_match"] if any(t.casefold() in request_tags for t in option["contexts"]) else [])+
                        (["routine_match"] if any(t.casefold() in routine_tags for t in option["contexts"]) else [])+
                        (["reported_environment_match"] if any(t.casefold() in environment_tags for t in option["contexts"]) else [])+
                        (["voluntary_preference"] if learned else [])+(['time_of_day_match'] if time_score else [])+
                        (['observed_required_objects'] if option.get('required_objects') else [])+
                        (['approved_activity_available'] if option.get('activity_id') else []),
                    score_components=dict(approved_priority=option["priority"],context=2*matches,preference=learned,time_of_day=time_score)))
            filtered=perf_counter()
            candidates.sort(key=lambda c: (-c["score"], c["index"]))
            ranked=perf_counter()
            self.store.measure(patient,"choice_source_context_ms",(loaded-started)*1000)
            self.store.measure(patient,"choice_filter_ms",(filtered-loaded)*1000)
            self.store.measure(patient,"choice_rank_ms",(ranked-filtered)*1000)
            run = self.io.new(choice_id=choice["id"], choice_version=choice["version"], source=choice["source"],
                category=choice.get("category", "general"), title=choice["title"], candidates=candidates, offset=0,
                options=candidates[:2], status="pending", selected=None, feedback=None, expires_at=time.time()+300,
                review_required=body.review_required, rejected=[], seen=[c["index"] for c in candidates[:2]],
                restriction_conflicts=conflicts,
                preference_revision=pref["revision"], learning_consent=pref["enabled"],
                utc_offset_minutes=getattr(body,'utc_offset_minutes',None),time_period=period,
                context_digest=ContextService.digest(context),
                context_summary=dict(collected_at=datetime.now(timezone.utc).isoformat(),
                    active_routines=len(context["active_tasks"]), approved_facts=len(context["approved_information"]),
                    environment_source="patient_reported" if body.environment else "unavailable",
                    time_source='server_utc_with_reported_device_offset' if period else 'unavailable',weather_source='unavailable'),
                llm_status=getattr(body, "llm_status", "deterministic"))
            return self.view(self.io.put(db, patient, "choice_run", run, "choice_recommend"))

    @staticmethod
    def view(run):
        result = {k:v for k,v in run.items() if k not in {"candidates", "context_digest"}}
        result["has_alternatives"] = any(c['index'] not in run.get('seen',[]) and c['index'] not in run.get('rejected',[]) for c in run.get('candidates',[]))
        result['options']=[dict(o,position_label='Recommended option' if i==0 else 'Alternative') for i,o in enumerate(run['options'])]
        explanations={'explicit_context_match':'Matches words you provided.',
            'routine_match':'Related to your current approved activity.',
            'reported_environment_match':'Matches conditions you reported, not verified weather.',
            'voluntary_preference':'Uses explicit preference feedback or corrections.',
            'time_of_day_match':'Fits the time of day using your reported device offset.',
            'observed_required_objects':'Required object labels were recently detected. Please check them yourself.',
            'approved_activity_available':'The linked activity is approved and available.'}
        for option in result['options']:
            option['explanation']=' '.join([option['reason']]+[explanations[c] for c in option.get('reason_codes',[]) if c in explanations])
        result["message"] = ("No approved available options. You can ask your caregiver." if not run["options"]
            else "Only one approved available option. You can decline it." if len(run["options"]) == 1
            else "Choose either option, see another, or decline.")
        if not run['options'] and run.get('seen'):
            result['message']='No new approved alternatives remain. You can ask your caregiver, cancel or request fresh choices.'
        return result

    def check(self, db, patient, run, version=None):
        choice = self.io.get(db, patient, "choice", run["choice_id"], True)
        if (choice["version"] != run["choice_version"] or run["status"] not in {"pending","review"}
                or time.time() >= run.get("expires_at", 0) or (version is not None and version != run["version"])):
            raise HTTPException(409, "Choices changed, expired or already answered. Request fresh choices.")
        if run.get("preference_revision") != self.preferences(db, patient)["revision"]:
            raise HTTPException(409, "Preferences changed. Request fresh choices.")
        if run.get('time_period')!=self.period(run.get('utc_offset_minutes')):
            raise HTTPException(409,'Time context changed. Request fresh choices.')
        return choice

    def language_result(self,patient,identity,version,status):
        with self.store.connect(patient) as db:
            db.execute('BEGIN IMMEDIATE')
            run=self.io.get(db,patient,'choice_run',identity)
            self.check(db,patient,run,version)
            if run.get('context_digest')!=ContextService.digest(self.context(patient,db)):
                raise HTTPException(409,'Context changed. Request fresh choices.')
            run.update(llm_status=status,updated=time.time())
            return self.view(self.io.put(db,patient,'choice_run',run,'choice_language'))

    def change(self, patient, identity, body=None, selection=None):
        with self.store.connect(patient) as db:
            db.execute("BEGIN IMMEDIATE")
            context = self.context(patient, db)
            run = self.io.get(db, patient, "choice_run", identity)
            if (body and body.action == "confirm" and run["status"] == "selected"
                    and body.version == run.get("confirmed_from_version")):
                return self.view(run)
            if body and body.action == "cancel":
                if run["version"] != body.version or run["status"] not in {"pending","review"}:
                    raise HTTPException(409, "Choice session changed or already closed.")
                run["status"] = "cancelled"
            else:
                choice = self.check(db, patient, run, body.version if body else selection.version if selection else None)
                if selection and selection.version is None and run["version"] != 1:
                    raise HTTPException(409, "Supply the displayed session version after changing choices.")
                if run.get("context_digest") != ContextService.digest(context):
                    raise HTTPException(409, "Context changed. Request fresh choices.")
                if body is None and selection is None:
                    return self.view(run)
                if body and body.action == "confirm":
                    if run["status"] != "review":
                        raise HTTPException(409, "Select and review a choice before confirming.")
                    run.update(status="selected",selected=run["pending_option"],feedback=run.get("pending_feedback"),
                               confirmed_from_version=run["version"])
                elif body and body.action == "back":
                    run.update(status="pending",pending_option=None,pending_feedback=None)
                elif run["status"] == "review":
                    raise HTTPException(409, "Confirm, go back or cancel the reviewed choice.")
                elif selection is not None or body.action in {"first", "second", "reject"}:
                    option = selection.option if selection else (None if body.action == "reject" else
                        run["options"][0 if body.action == "first" else 1]["index"] if len(run["options"]) > (0 if body.action == "first" else 1) else -1)
                    feedback = selection.feedback if selection else None
                    if (option is None and feedback) or (option is not None and option not in [o["index"] for o in run["options"]]):
                        raise HTTPException(422, "Choose a displayed option or reject all.")
                    if option is not None and (run.get("review_required") or (selection and selection.review_only)):
                        run.update(status="review",pending_option=option,pending_feedback=feedback,
                            pending_label=next(o["label"] for o in run["options"] if o["index"]==option))
                    else:
                        run.update(selected=option, feedback=feedback, status="rejected" if option is None else "selected")
                elif body.action in {"another","reject_first","reject_second"}:
                    if body.action.startswith("reject_"):
                        position=0 if body.action=="reject_first" else 1
                        if len(run["options"])<=position:
                            raise HTTPException(422,"That option is not displayed.")
                        run.setdefault("rejected",[]).append(run["options"][position]["index"])
                    remaining=[c for c in run["candidates"] if c["index"] not in run.get("rejected",[])]
                    unseen=[c for c in remaining if c["index"] not in run.get("seen",[])]
                    run["options"] = unseen[:2] if body.action=="another" else ([c for c in run["options"] if c["index"] not in run["rejected"]]+unseen)[:2]
                    run.setdefault("seen",[]).extend(c["index"] for c in run["options"])
                    run["alternatives_exhausted"]=not unseen
                    run["offer_caregiver"]=len(run["seen"])>=4 or not run["options"]
                elif body.action == "caregiver":
                    if not body.contact_id:
                        raise HTTPException(422, "Choose an approved in-app caregiver contact.")
                    contact = self.io.get(db, patient, "contact", body.contact_id, True)
                    message = self.io.new(contact_id=contact["id"], contact_version=contact["version"],
                        recipient=contact["name"], text="Please help me choose: " + choice["title"], intent="request",
                        generator="approved_choice_template", status="draft", expires_at=time.time()+300, delivery="not_sent")
                    previous=None
                    if run.get('caregiver_draft_id'):
                        try: previous=self.io.get(db,patient,'message',run['caregiver_draft_id'])
                        except HTTPException as exc:
                            if exc.status_code!=404:raise
                    if (not previous or previous['status']=='cancelled' or previous['contact_id']!=contact['id']
                        or previous['contact_version']!=contact['version'] or (previous['status']=='draft' and previous['expires_at']<=time.time())):
                        self.io.put(db, patient, "message", message, "message_draft")
                        run["caregiver_draft_id"] = message["id"]
                elif body.action == "simpler":
                    run["simple_explanation"]=True
                elif body.action not in {"repeat", "explain"}:
                    raise HTTPException(422, "Unsupported choice action.")
            run.update(version=run["version"]+1, updated=time.time())
            return self.view(self.io.put(db, patient, "choice_run", run, "choice_select" if run["status"] in {"selected","rejected"} else "choice_action"))
