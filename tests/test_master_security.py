"""Local disposable security/fault probes, not an exhaustive penetration test."""
import os
os.environ['DEXTOX_DEMO']='1'
import sqlite3,unittest
from unittest.mock import patch
from fastapi.testclient import TestClient
import app as backend

class MasterSecurityTests(unittest.TestCase):
    def test_database_failure_is_retryable_and_does_not_leak_exception(self):
        with TestClient(backend.app,raise_server_exceptions=False) as client:
            with patch.object(backend.store,'list',side_effect=sqlite3.OperationalError('Synthetic secret database path')):
                response=client.get('/api/payments/reviews',headers={'Authorization':'Bearer demo-patient'})
            self.assertEqual(response.status_code,503,response.text)
            self.assertNotIn('secret',response.text)
            self.assertIn('temporarily',response.json()['detail'])
    def test_sql_identity_is_data_and_origin_is_not_authentication(self):
        with TestClient(backend.app) as client:
            before=len(backend.store.list('demo','memory'))
            response=client.get('/api/communication/sessions/' + "' OR 1=1--",headers={'Authorization':'Bearer demo-patient'})
            self.assertEqual(response.status_code,404)
            self.assertEqual(len(backend.store.list('demo','memory')),before)
            self.assertEqual(client.get('/api/communication/sessions',headers={'Origin':'https://example.invalid'}).status_code,401)
