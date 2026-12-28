"""Storage adapter for the working local database and optional hosted Supabase."""
import os
import uuid
from datetime import datetime, timezone
import httpx
import pandas as pd
from alert_history import connect, history


def incident_id(replay: str, case: int, detector: str, second: int) -> str:
    return str(uuid.uuid5(uuid.NAMESPACE_URL, f'{replay}/{case}/{detector}/{second}'))


class Store:
    def __init__(self):
        self.url = os.getenv('SUPABASE_URL', '').rstrip('/')
        self.key = os.getenv('SUPABASE_SECRET_KEY', '') or os.getenv('SUPABASE_SERVICE_ROLE_KEY', '')
        self.owner = os.getenv('SUPABASE_OWNER_ID', '')
        values = [self.url, self.key, self.owner]
        if any(values) and not all(values):
            raise ValueError('Set SUPABASE_URL, SUPABASE_SECRET_KEY and SUPABASE_OWNER_ID together')
        self.hosted = all(values)
        auth_headers = {'apikey': self.key}
        # Current secret keys are API keys, not JWT bearer tokens.
        if self.key and not self.key.startswith('sb_secret_'):
            auth_headers['Authorization'] = f'Bearer {self.key}'
        self.client = httpx.Client(timeout=15, headers=auth_headers)
        self._published_replays = set()
        self._patient_versions = {}
        self._published_incidents = set()

    def request(self, method, table, **kwargs):
        response = self.client.request(method, f'{self.url}/rest/v1/{table}', **kwargs)
        response.raise_for_status()
        return response.json() if response.content else []

    def publish(self, replay, patients, incidents, source="replay"):
        if not self.hosted:
            return
        if replay not in self._published_replays:
            self.request('POST', 'monitoring_replays', json={'id': replay, 'owner_id': self.owner, 'source':source},
                         headers={'Prefer':'resolution=ignore-duplicates'})
            self._published_replays.add(replay)
        rows = [{'replay_id':replay, 'case_id':p['case_id'], 'patient_id':p['patient_id'],
                 'last_second':p['second'], 'last_values':p['vitals'],
                 'provisional':p['provisional'], 'training_replay':p['training'],
                 'updated_at':p['updated_at'],
                 'display_state':{k:p.get(k) for k in ('changes','change_second','status','signal_windows','analysis')}}
                for p in patients if p['second'] is not None
                 and self._patient_versions.get((replay,p['case_id'])) != p['updated_at']]
        if rows:
            self.request('POST','patient_status',json=rows,headers={'Prefer':'resolution=merge-duplicates'})
            for row in rows:
                self._patient_versions[(replay,row['case_id'])] = row['updated_at']
        rows = [{'id':x['id'],'replay_id':replay,'case_id':x['case_id'],'detector':x['detector'],
                 'start_second':x['second'],'latest_second':x['second'],
                 'changed_vitals':[{'description':x['vitals']}],
                 'addressed_at':x.get('addressed_at'),
                 'addressed_by':self.owner if x.get('addressed_at') else None}
                for x in incidents if x['id'] not in self._published_incidents]
        if rows:
            self.request('POST','patient_incidents',json=rows,headers={'Prefer':'resolution=ignore-duplicates'})
            self._published_incidents.update(row['id'] for row in rows)

    def incidents(self, folder, replay):
        rows = []
        if self.hosted:
            # Paginate instead of silently truncating at the hosted API row limit.
            offset = 0
            while True:
                page = self.request('GET','patient_incidents',params={'replay_id':f'eq.{replay}',
                    'order':'created_at.desc,id.asc','limit':500,'offset':offset})
                rows.extend(page)
                if len(page)<500:
                    break
                offset += len(page)
            return [{'id':x['id'],'case_id':x['case_id'],'detector':x['detector'],
                     'second':x['start_second'],'vitals':' · '.join(v.get('description','') for v in x['changed_vitals']),
                     'addressed_at':x['addressed_at']} for x in rows]
        for detector in ['Hybrid','Isolation Forest','One-Class SVM','Sequence']:
            for x in history(folder,detector).itertuples():
                rows.append({'id':incident_id(str(folder),x.caseid,x.detector,x.second),
                    'case_id':x.caseid,'detector':x.detector,'second':x.second,'vitals':x.vitals,
                    'addressed_at':None if pd.isna(x.acknowledged) else x.acknowledged})
        return rows

    def address(self, folder, replay, ids, reviewer):
        now = datetime.now(timezone.utc).isoformat(timespec='seconds')
        if self.hosted:
            return self.request('PATCH','patient_incidents',
                params={'replay_id':f'eq.{replay}','id':'in.('+','.join(ids)+')','addressed_at':'is.null'},
                json={'addressed_at':now,'addressed_by':reviewer},headers={'Prefer':'return=representation'})
        with connect() as db:
            rows = db.execute('SELECT caseid,detector,second FROM incidents WHERE replay=? AND acknowledged IS NULL',
                              (str(folder),)).fetchall()
            matched = [(now,str(folder),case,detector,second) for case,detector,second in rows
                       if incident_id(str(folder),case,detector,second) in ids]
            db.executemany('UPDATE incidents SET acknowledged=? WHERE replay=? AND caseid=? AND detector=? AND second=? AND acknowledged IS NULL',matched)
        return matched
