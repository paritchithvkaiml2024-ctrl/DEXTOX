"""Authentication coverage across all registered API operations and rotation races."""
import hashlib
import json
import os
import unittest
from concurrent.futures import ThreadPoolExecutor
from unittest.mock import patch

os.environ['DEXTOX_DEMO'] = '1'
import app as backend
from fastapi.testclient import TestClient


class AuthStabilizationTests(unittest.TestCase):
    def test_every_api_operation_requires_authentication(self):
        with TestClient(backend.app) as client:
            operations = backend.app.openapi()['paths']
            checked = 0
            for path, methods in operations.items():
                if not path.startswith('/api/'):
                    continue
                for method in methods:
                    if method not in {'get', 'post', 'put', 'delete', 'patch'}:
                        continue
                    url = path
                    import re
                    url = re.sub(r'\{[^}]+\}', 'fictional-id', url)
                    result = client.request(method, url, content=b'{}', headers={'Content-Type': 'application/json'})
                    self.assertEqual(result.status_code, 401, (method, path, result.status_code))
                    checked += 1
            self.assertGreaterEqual(checked, 56)

    def test_concurrent_rotation_keeps_roles_independent(self):
        with TestClient(backend.app) as client:
            headers = {'Authorization': 'Bearer demo-patient'}
            with ThreadPoolExecutor(max_workers=2) as pool:
                results = list(pool.map(lambda _: client.post('/api/token/rotate', headers=headers), range(2)))
            self.assertEqual(sorted(r.status_code for r in results), [200, 401])
            fresh = next(r.json()['token'] for r in results if r.status_code == 200)
            self.assertEqual(client.get('/api/session', headers=headers).status_code, 401)
            self.assertEqual(client.get('/api/session', headers={'Authorization': 'Bearer '+fresh}).status_code, 200)
            self.assertEqual(client.get('/api/caregiver', headers={'Authorization': 'Bearer demo-caregiver'}).status_code, 200)
            self.assertNotIn(fresh.encode(), backend.store.path.read_bytes())

    def test_malformed_expiry_fails_closed_before_storage(self):
        config = {'fictional': {role: {'sha256': hashlib.sha256(role.encode()).hexdigest(), 'expires_at': 'invalid'}
                                for role in ('patient', 'caregiver')}}
        with patch.object(backend, 'demo', False), patch.dict(os.environ, {'DEXTOX_ACCOUNTS': json.dumps(config)}):
            with self.assertRaisesRegex(ValueError, 'expiry'):
                with TestClient(backend.app):
                    pass
