import os
os.environ['DEXTOX_DEMO']='1'
import unittest
from fastapi.testclient import TestClient
import app as backend
from demo_release import seed

class ReleaseTests(unittest.TestCase):
    def test_seed_is_scoped_and_idempotent_and_health(self):
        with TestClient(backend.app) as client:
            self.assertEqual(client.get('/healthz').json(),{'status':'ready'})
            seed(backend.store,'fictional-release');seed(backend.store,'fictional-release')
            for kind in ('memory','contact','choice','activity'):
                self.assertEqual(len(backend.store.list('fictional-release',kind)),1)
            self.assertEqual(backend.store.list('demo','activity'),[])
