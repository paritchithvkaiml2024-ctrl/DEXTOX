"""Object-aware activity contracts on fictional data; not native detector accuracy."""
import base64
import io
import os
import time
import unittest
from unittest.mock import patch, AsyncMock
from types import SimpleNamespace
from PIL import Image

os.environ['DEXTOX_DEMO']='1'
import app as backend
from fastapi.testclient import TestClient
from guidance import Guidance
from vision import Vision

P={'Authorization':'Bearer demo-patient'}
C={'Authorization':'Bearer demo-caregiver'}
ACTIVITY=dict(title='Fictional book routine',source='Synthetic fixture',approved=True,visible=True,
              session_minutes=5,steps=[dict(text='Put the book on the desk.',simple='Put book on desk.',
              required_objects=['book'],skip_allowed=True),dict(text='Close the empty box.')])


class ObjectGuidanceTests(unittest.TestCase):
    def setUp(self):
        self.client=self.enterContext(TestClient(backend.app))
        self.definition=self.client.post('/api/activities',headers=C,json=ACTIVITY).json()
        self.session=self.client.post('/api/activity-sessions',headers=P,json={'activity_id':self.definition['id']}).json()
        buffer=io.BytesIO();Image.new('RGB',(32,32),(120,120,120)).save(buffer,format='PNG')
        self.frame=base64.b64encode(buffer.getvalue()).decode()

    def action(self,session,action,code=200,**extra):
        result=self.client.post('/api/activity-sessions/'+session['id']+'/actions',headers=P,
                                json=dict(version=session['version'],action=action,**extra))
        self.assertEqual(result.status_code,code,result.text)
        return result.json()

    def observe(self,session,detections):
        class Camera:
            def detect_objects(self,image):return detections
        with patch.object(backend,'vision',Camera()):
            result=self.client.post('/api/activity-sessions/'+session['id']+'/observe',headers=P,
                                    json=dict(version=session['version'],frame=self.frame))
        self.assertEqual(result.status_code,200,result.text)
        return result.json()

    def test_observations_never_advance_and_manual_confirmation(self):
        for detections,expected in [([],['book']),([dict(label='cup',confidence=.95)],['book']),
                                    ([dict(label='book',confidence=.4)],['book']),([dict(label='book',confidence=.9)],[])]:
            self.session=self.observe(self.session,detections)
            self.assertEqual(self.session['observation']['missing'],expected)
            self.assertEqual(self.session['confirmed_steps'],0)
            self.assertEqual(self.session['workflow_state'],'AWAITING_CONFIRMATION')
        advanced=self.action(self.session,'confirm')
        self.assertEqual(advanced['confirmed_steps'],1)
        self.action(self.session,'confirm',409)

    def test_models_unavailable_invalid_image_and_role_scope(self):
        url='/api/activity-sessions/'+self.session['id']+'/observe'
        body=dict(version=self.session['version'],frame=self.frame)
        self.assertEqual(self.client.post(url,headers=C,json=body).status_code,403)
        self.assertEqual(self.client.post(url,headers=P,json=dict(body,frame='invalid')).status_code,422)
        with patch.object(backend,'vision',None):
            result=self.client.post(url,headers=P,json=body).json()
        self.assertEqual(result['observation']['status'],'models_unavailable')
        self.assertEqual(result['confirmed_steps'],0)
        with patch.object(backend,'accounts',{'other':{'patient':'other','caregiver':'other-c'}}):
            self.assertEqual(self.client.post(url,headers={'Authorization':'Bearer other'},json=body).status_code,404)

    def test_assistance_skip_cancel_and_complete(self):
        requested=self.action(self.session,'assist')
        self.assertEqual(requested['workflow_state'],'NEEDS_ASSISTANCE')
        self.action(requested,'confirm',409)
        history=self.client.get('/api/caregiver/activity-sessions',headers=C).json()['sessions']
        self.assertTrue(history[0]['needs_assistance'])
        resumed=self.action(requested,'resume')
        skipped=self.action(resumed,'skip')
        self.assertEqual(skipped['skipped_steps'],[0])
        context=self.client.get('/api/context',headers=P).json()
        self.assertIsNone(context['active_task']['last_confirmed_step'])
        self.action(skipped,'skip',409)
        completed=self.action(self.action(skipped,'confirm'),'complete')
        self.assertEqual(completed['workflow_state'],'COMPLETED')
        restarted=self.action(completed,'restart')
        self.assertEqual(self.action(restarted,'cancel')['workflow_state'],'CANCELLED')

    def test_expiry_stale_detection_and_restart(self):
        with patch('guidance.time.time',return_value=time.time()+301):
            self.action(self.session,'confirm',409)
            view=self.client.get('/api/activity-sessions',headers=P).json()['sessions'][0]
            self.assertTrue(view['expired']);self.assertIsNone(view['instruction'])
            renewed=self.action(self.session,'restart')
            self.assertFalse(renewed['expired'])
        old=self.session
        class Camera:
            def detect_objects(inner,image):
                Guidance(backend.store).change('demo',session_id=old['id'],action='pause',expected_version=renewed['version'])
                return [dict(label='book',confidence=.99)]
        with patch.object(backend,'vision',Camera()):
            result=self.client.post('/api/activity-sessions/'+old['id']+'/observe',headers=P,
                                    json=dict(version=renewed['version'],frame=self.frame))
        self.assertEqual(result.status_code,409)

    def test_observation_rollback(self):
        with patch.object(backend.store,'_event',side_effect=RuntimeError('synthetic rollback')):
            with self.assertRaises(RuntimeError):
                Guidance(backend.store).change('demo',session_id=self.session['id'],action='observe',
                    expected_version=self.session['version'],observation={'detections':[]})
        fresh=self.client.get('/api/activity-sessions',headers=P).json()['sessions'][0]
        self.assertEqual(fresh['version'],self.session['version']);self.assertIsNone(fresh['observation'])

    def test_provider_output_cannot_create_instructions(self):
        with patch.object(backend,'structured_message',AsyncMock(return_value=(['Invented unsafe instruction'],'request'))):
            result=self.action(self.session,'simpler',use_llm=True)
        self.assertEqual(result['instruction'],'Put book on desk.')
        self.assertEqual(result['language_status'],'deterministic_fallback')
        self.assertEqual(result['confirmed_steps'],0)

    def test_caregiver_preferences_are_explicit_and_audited(self):
        url='/api/caregiver/guidance-preference'
        self.assertEqual(self.client.put(url,headers=P,json=dict(level='guided')).status_code,403)
        self.assertEqual(self.client.put(url,headers=C,json=dict(level='guided',large_text=True)).status_code,200)
        event=next(e for e in backend.store.events_structured('demo') if e['action']=='assistance_preference')
        self.assertEqual(event['actor'],'caregiver')

    def test_yolo_adapter_failure_and_stale_observation(self):
        class Values:
            def __init__(self,values):self.values=values
            def tolist(self):return self.values
        model=SimpleNamespace(predict=lambda *args,**kwargs:[SimpleNamespace(names={0:'book',1:'cup'},
            boxes=SimpleNamespace(cls=Values([0,1,0]),conf=Values([.9,.2,float('nan')])) )])
        detector=Vision();detector.objects=model
        detections=detector.detect_objects(Image.new('RGB',(32,32),(120,120,120)))
        self.assertEqual(detections,[dict(label='book',confidence=.9),dict(label='cup',confidence=.2)])
        observed=self.observe(self.session,detections)
        with patch('guidance.time.time',return_value=time.time()+31):
            view=self.client.get('/api/activity-sessions',headers=P).json()['sessions'][0]
            self.assertEqual(view['observation']['status'],'stale')
        class BrokenCamera:
            def detect_objects(self,image):raise RuntimeError('Synthetic model failure')
        with patch.object(backend,'vision',BrokenCamera()):
            result=self.client.post('/api/activity-sessions/'+observed['id']+'/observe',headers=P,
                json=dict(version=observed['version'],frame=self.frame))
        self.assertEqual(result.status_code,200)
        self.assertEqual(result.json()['observation']['status'],'camera_or_model_failure')
        self.assertEqual(result.json()['confirmed_steps'],0)
