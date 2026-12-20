"""Fictional deterministic ranking, persistence and explicit preference contracts."""
import os
import tempfile
import time
import unittest
from datetime import datetime,timezone
from unittest.mock import patch,AsyncMock
from cryptography.fernet import Fernet
os.environ['DEXTOX_DEMO']='1'
import app as backend
from fastapi.testclient import TestClient
from memory import Store

P={'Authorization':'Bearer demo-patient'}
C={'Authorization':'Bearer demo-caregiver'}

class PersonalizedChoiceTests(unittest.TestCase):
    def setUp(self):
        self.client=self.enterContext(TestClient(backend.app))

    def post(self,path,body,role=P):
        r=self.client.post('/api/intelligence/'+path,headers=role,json=body)
        self.assertEqual(r.status_code,200,r.text);return r.json()

    def create(self,options=None):
        return self.post('choice',dict(title='Synthetic choice',category='clothing',source='Synthetic fixture',approved=True,visible=True,
            options=options or [dict(label='Night shirt',reason='Approved for evening',priority=1,time_periods=['night']),
                               dict(label='Morning shirt',reason='Approved for daytime',time_periods=['morning'])]),C)

    def start(self,choice,**extra):return self.post('recommend',dict(choice_id=choice['id'],review_required=True,**extra))
    def act(self,run,action,**extra):return self.post('choices/'+run['id']+'/actions',dict(version=run['version'],action=action,**extra))

    def test_time_context_missing_weather_and_boundary_staleness(self):
        choice=self.create()
        instant=datetime(2027,1,1,11,59,tzinfo=timezone.utc).timestamp()
        with patch('choice_support.time.time',return_value=instant):
            unknown=self.start(choice)
            self.assertEqual(unknown['options'][0]['label'],'Night shirt')
            self.assertEqual(unknown['context_summary']['weather_source'],'unavailable')
            known=self.start(choice,utc_offset_minutes=0)
            self.assertEqual(known['options'][0]['label'],'Morning shirt')
            self.assertEqual(known['options'][0]['score_components']['time_of_day'],2)
        with patch('choice_support.time.time',return_value=instant+120):
            r=self.client.get('/api/intelligence/choices/'+known['id'],headers=P)
            self.assertEqual(r.status_code,409);self.assertIn('Time context',r.json()['detail'])

    def test_object_and_activity_constraints_are_not_fabricated(self):
        definition=self.client.post('/api/activities',headers=C,json=dict(title='Approved walk',source='Fixture',approved=True,visible=True,steps=[dict(text='Read the fictional card.')])).json()
        choice=self.create([dict(label='Book',reason='Needs a detected book',required_objects=['book']),
            dict(label='Walk',reason='Approved routine',activity_id=definition['id']),dict(label='Rest',reason='Approved alternative')])
        run=self.start(choice,context='book',environment='book')
        self.assertNotIn('Book',[o['label'] for o in run['options']])
        self.assertIn('Walk',[o['label'] for o in run['options']])
        self.client.put('/api/activities/'+definition['id'],headers=C,json=dict(title='Approved walk',source='Fixture',approved=False,visible=True,steps=[dict(text='Read the fictional card.')]))
        self.assertEqual(self.client.get('/api/intelligence/choices/'+run['id'],headers=P).status_code,409)

    def test_feedback_evidence_requires_confirmed_persistent_intent(self):
        choice=self.create();run=self.start(choice)
        review=self.post('choices/'+run['id']+'/select',dict(version=run['version'],option=0,feedback='like',review_only=True))
        self.assertEqual(self.start(choice)['options'][0]['preference_evidence']['confirmed_feedback_samples'],0)
        self.act(review,'confirm')
        learned=self.start(choice)['options'][0]
        self.assertEqual(learned['preference_evidence']['confirmed_feedback_samples'],1)
        self.assertEqual(learned['preference_evidence']['strength'],.25)
        temporary=self.start(choice);self.act(self.act(temporary,'first'),'confirm')
        self.assertEqual(self.start(choice)['options'][0]['preference_evidence']['confirmed_feedback_samples'],1)
        contrary=self.start(choice)
        review=self.post('choices/'+contrary['id']+'/select',dict(version=contrary['version'],option=0,feedback='dislike',review_only=True))
        self.act(review,'confirm')
        self.assertEqual(self.start(choice)['options'][0]['preference_evidence']['strength'],0)

    def test_disabled_personalization_survives_memory_retention_purge(self):
        state=self.post('choice-preferences',dict(action='consent',enabled=False))
        with patch('choice_support.time.time',return_value=time.time()+backend.store.retention+1):
            backend.store.purge()
            r=self.client.get('/api/intelligence/choice-preferences',headers=P).json()
        self.assertFalse(r['enabled']);self.assertEqual(r['revision'],state['revision'])

    def test_preference_events_follow_commit_order_not_uuid_order(self):
        identities=iter(['z','a'])
        def event(**fields):return dict(fields,id=next(identities),created=100,updated=100,version=1)
        with patch('intelligence.Intelligence.new',side_effect=event):
            self.post('choice-preferences',dict(action='consent',enabled=True))
            last=self.post('choice-preferences',dict(action='consent',enabled=False))
        self.assertFalse(last['enabled']);self.assertEqual(last['revision'],'a')

    def test_cancelled_help_draft_can_be_renewed_without_sending(self):
        contact=self.post('contact',dict(name='Fictional caregiver',source='Fixture',approved=True,visible=True),C)
        run=self.act(self.start(self.create()),'caregiver',contact_id=contact['id'])
        old=run['caregiver_draft_id']
        self.assertEqual(self.client.get('/api/intelligence/choice-management',headers=C).json()['assistance'],[])
        self.post('messages/'+old+'/actions',dict(version=1,action='cancel'))
        new=self.act(run,'caregiver',contact_id=contact['id'])
        self.assertNotEqual(old,new['caregiver_draft_id'])
        self.assertEqual(self.client.get('/api/intelligence/messages',headers=C).json()['messages'],[])

    def test_pending_review_survives_store_restart_and_scope_isolation(self):
        directory=self.enterContext(tempfile.TemporaryDirectory());key=Fernet.generate_key()
        self.enterContext(patch.object(backend,'store',Store(directory,key,90)))
        run=self.act(self.start(self.create()),'first')
        backend.store=Store(directory,key,90)
        sessions=self.client.get('/api/intelligence/choice-sessions',headers=P).json()['sessions']
        self.assertEqual(sessions[0]['id'],run['id']);self.assertEqual(sessions[0]['status'],'review')
        self.assertEqual(self.client.get('/api/intelligence/choice-sessions',headers=C).status_code,403)
        with patch.object(backend,'accounts',{'other':{'patient':'other-p','caregiver':'other-c'}}):
            self.assertEqual(self.client.get('/api/intelligence/choice-sessions',headers={'Authorization':'Bearer other-p'}).json()['sessions'],[])

    def test_llm_receives_only_approved_explanations_and_cannot_change_candidates(self):
        seen=[]
        async def provider(payload):seen.append(payload);return [payload],'message'
        with patch.object(backend,'structured_message',AsyncMock(side_effect=provider)):
            run=self.start(self.create(),context='Do not send these patient words',use_llm=True)
        self.assertNotIn('patient words',seen[0]);self.assertEqual(run['llm_status'],'validated_approved_explanations')
        self.assertEqual(len(run['options']),2)
