import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch
import httpx
import alert_history
from backend.store import Store, incident_id


class StorageTests(unittest.TestCase):
    def test_explicit_ids_do_not_clear_newer_incidents(self):
        with tempfile.TemporaryDirectory() as tmp, patch.object(alert_history,'DB',Path(tmp)/'a.sqlite'), patch.dict('os.environ',{},clear=True):
            store=Store()
            with alert_history.connect() as db:
                db.executemany('INSERT INTO incidents VALUES (?,?,?,?,?,?,?,NULL)',
                  [('run',10,'2175','Hybrid',s,'HR 70 → 80','now') for s in [1,80]])
            store.address('run','replay',[incident_id('run',10,'Hybrid',1)],'reviewer')
            records=store.incidents('run','replay')
            self.assertIsNotNone(next(x for x in records if x['second']==1)['addressed_at'])
            self.assertIsNone(next(x for x in records if x['second']==80)['addressed_at'])
            store.address('run','replay',[incident_id('run',10,'Hybrid',1)],'reviewer')
            self.assertEqual(len(store.incidents('run','replay')),2)
            store.client.close()

    def test_supabase_writes_do_not_overwrite_acknowledgment(self):
        with patch.dict('os.environ',{'SUPABASE_URL':'https://test.supabase.co','SUPABASE_SERVICE_ROLE_KEY':'test','SUPABASE_OWNER_ID':'owner'},clear=True):
            store=Store()
            calls=[]
            def handle(request):
                calls.append(request)
                return httpx.Response(201,json=[])
            store.client.close()
            store.client=httpx.Client(transport=httpx.MockTransport(handle))
            store.publish('run',[],[
                dict(id='incident',case_id=10,detector='Hybrid',second=2,vitals='HR 70 → 80'),
                dict(id='addressed',case_id=24,detector='Hybrid',second=3,vitals='HR 80 → 90',
                     addressed_at='2026-12-27T00:00:00+00:00')])
            self.assertEqual(calls[-1].headers['prefer'],'resolution=ignore-duplicates')
            import json
            batch=json.loads(calls[-1].content)
            self.assertIsNone(batch[0]['addressed_at'])
            self.assertEqual(set(batch[0]),set(batch[1]))
            self.assertEqual(batch[1]['addressed_by'],'owner')
            store.client.close()


class ApiTests(unittest.TestCase):
    def test_snapshot_websocket_and_stale_acknowledgment(self):
        from fastapi.testclient import TestClient
        import backend.main as api
        payload={'replay_id':'00000000-0000-0000-0000-000000000001','patients':[],
                 'incidents':[],'storage':'local','error':None,'revision':'test'}
        with patch.object(api,'state',payload), patch.object(api.store,'hosted',False):
            client=TestClient(api.app)
            self.assertEqual(client.get('/api/snapshot').json()['revision'],'test')
            with client.websocket_connect('/api/live') as ws:
                ws.send_json({'token':''})
                self.assertEqual(ws.receive_json()['revision'],'test')
            body={'replay_id':'00000000-0000-0000-0000-000000000002',
                  'incident_ids':['00000000-0000-0000-0000-000000000003']}
            self.assertEqual(client.post('/api/incidents/address',json=body).status_code,409)
            self.assertEqual(client.post('/api/incidents/address',json=body,
                             headers={'origin':'https://unrelated.example'}).status_code,403)
