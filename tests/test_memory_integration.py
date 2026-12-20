"""Fictional Phase 03 contracts. These tests do not measure model accuracy."""
import os
import unittest
from unittest.mock import patch

os.environ['DEXTOX_DEMO']='1'
import app as backend
from fastapi.testclient import TestClient
from PIL import Image
from vision import Vision

P={'Authorization':'Bearer demo-patient'}
C={'Authorization':'Bearer demo-caregiver'}


class MemoryIntegrationTests(unittest.TestCase):
    def setUp(self):
        self.client=self.enterContext(TestClient(backend.app))

    def test_categories_filters_versions_and_tamil_repeat(self):
        for category in ('event','routine','relationship'):
            body=dict(subject='Fictional outing',description='Visit the fictional park.',category=category,
                      source='Synthetic audit',approved=True,visible=True)
            saved=self.client.post('/api/memories',headers=C,json=body)
            self.assertEqual(saved.status_code,201)
            identity=saved.json()['id']
            query=dict(message='Fictional outing',category=category,source='Synthetic audit')
            found=self.client.post('/api/turn',headers=P,json=query).json()
            self.assertEqual(found['memory_id'],identity)
            repeated=self.client.post('/api/turn',headers=P,json=dict(message='மீண்டும்',previous_id=identity,category=category)).json()
            self.assertEqual(repeated['memory_id'],identity)
            self.assertIsNone(self.client.post('/api/turn',headers=P,json=dict(query,source='Wrong source')).json()['memory_id'])
            self.client.put('/api/memories/'+identity,headers=C,json=dict(body,description='Corrected approved fact.'))
            self.assertEqual(len(self.client.get('/api/memories/'+identity+'/versions',headers=C).json()['versions']),1)
            self.client.delete('/api/memories/'+identity,headers=C)

    def test_reregistration_scoping_consent_and_deletion(self):
        class Camera:
            def enroll(self,image):return [1.,0.]
        with patch.object(backend,'vision',Camera()):
            first=self.client.post('/api/profiles',headers=C,json=dict(name='Fictional person',image='fixture',consent=True)).json()
            url='/api/profiles/'+first['id']
            self.assertEqual(self.client.put(url,headers=P,json=dict(name='No',image='fixture',consent=True)).status_code,403)
            self.assertEqual(self.client.put(url,headers=C,json=dict(name='No',image='fixture',consent=False)).status_code,422)
            fresh=self.client.put(url,headers=C,json=dict(name='Corrected person',image='fixture',consent=True))
            self.assertEqual(fresh.json()['version'],2)
            self.assertNotIn('embedding',fresh.json())
            other=backend.store.save('other','profile',dict(name='Private',embedding=[1.,0.],consent=True))
            self.assertEqual(self.client.put('/api/profiles/'+other['id'],headers=C,json=dict(name='No',image='fixture',consent=True)).status_code,404)
            self.assertEqual(self.client.delete(url,headers=C).status_code,204)
            self.assertEqual(backend.store.versions('demo','profile',first['id']),[])
            self.assertEqual(self.client.put(url,headers=C,json=dict(name='No',image='fixture',consent=True)).status_code,404)

    def test_lighting_and_identity_guards(self):
        for brightness in (0,255):
            self.assertFalse(Vision.lighting_ok(Image.new('RGB',(64,64),(brightness,)*3)))
        self.assertTrue(Vision.lighting_ok(Image.new('RGB',(64,64),(120,)*3)))
        profiles=[dict(id='fictional',embedding=[1.,0.])]
        for faces in ([],[[float('nan'),0.]],[[0.,1.]],[[1.,0.],[1.,0.]]):
            self.assertIsNone(Vision.match(faces,profiles)[0])

    def test_relationship_management_role_boundary(self):
        self.assertEqual(self.client.get('/api/caregiver/relationships',headers=P).status_code,403)
        backend.store.save('other','relationship',dict(subject='Private'))
        self.assertEqual(self.client.get('/api/caregiver/relationships',headers=C).json(),{'relationships':[]})

    def test_empty_database_has_no_personal_answer(self):
        for item in backend.store.list('demo','memory'):
            backend.store.delete('demo','memory',item['id'])
        result=self.client.post('/api/turn',headers=P,json=dict(message='Who is Jill?')).json()
        self.assertIsNone(result['memory_id'])
        self.assertEqual(result['sources'],[])
