import json
import os
from pathlib import Path
from tempfile import TemporaryDirectory
import unittest
from unittest.mock import patch
import httpx
from backend.setup import SetupRequest, SetupFailure, provision, save_settings


class SetupTests(unittest.TestCase):
    def test_creates_reviewer_and_never_persists_password(self):
        calls=[]
        def handle(request):
            calls.append(request)
            if '/rest/' in str(request.url):
                return httpx.Response(200,json=[])
            if '/admin/users' in str(request.url):
                return httpx.Response(201,json={'id':'reviewer'})
            if len(calls)<4:
                return httpx.Response(400,json={'error':'invalid'})
            return httpx.Response(200,json={'user':{'id':'reviewer'},'access_token':'discarded'})
        body=SetupRequest(setup_token='session',secret_key='sb_secret_example',email='reviewer@example.com',
                          password='a-test-password-123')
        with httpx.Client(transport=httpx.MockTransport(handle)) as client, patch('backend.setup.public_key',return_value='sb_publishable_example'):
            values=provision(body,client)
        self.assertEqual(values['SUPABASE_OWNER_ID'],'reviewer')
        self.assertNotIn('password',json.dumps(values))
        self.assertNotIn('access_token',json.dumps(values))
        self.assertTrue(json.loads(calls[2].content)['email_confirm'])

    def test_wrong_key_cannot_create_user(self):
        body=SetupRequest(setup_token='session',secret_key='sb_secret_invalid',
                          email='reviewer@example.com',password='a-test-password-123')
        with httpx.Client(transport=httpx.MockTransport(lambda r:httpx.Response(401))) as client, patch('backend.setup.public_key',return_value='public'):
            with self.assertRaises(SetupFailure):
                provision(body,client)

    def test_private_config_is_atomic_and_restricted(self):
        with TemporaryDirectory() as tmp, patch('backend.setup.PRIVATE_CONFIG',Path(tmp)/'config.json'):
            save_settings({'SUPABASE_OWNER_ID':'reviewer','SUPABASE_SECRET_KEY':'example'})
            path=Path(tmp)/'config.json'
            self.assertEqual(path.stat().st_mode & 0o777,0o600)
            self.assertEqual(json.loads(path.read_text())['SUPABASE_OWNER_ID'],'reviewer')
            self.assertFalse(path.with_suffix('.tmp').exists())
