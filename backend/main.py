"""Patient API and WebSocket snapshots. Run from the repository root."""
import asyncio
from contextlib import asynccontextmanager
from datetime import datetime, timezone
import hashlib
import json
import logging
from pathlib import Path
import time
import uuid

import pandas as pd
from fastapi import FastAPI, HTTPException, Request, WebSocket, WebSocketDisconnect, Query
from fastapi.staticfiles import StaticFiles
from fastapi.responses import HTMLResponse, JSONResponse
from fastapi.exceptions import RequestValidationError
from pydantic import BaseModel, Field

from alert_history import sync
from alerts import changes, describe
from detector import VITALS
from patients import patient_ids
from backend.store import Store
from backend.presentation import presentation
from backend.setup import load_settings, SetupRequest, SetupFailure, provision, save_settings, setup_html, SETUP_TOKEN
import secrets
import os

load_settings()
log = logging.getLogger(__name__)
store = Store()
lock = asyncio.Lock()
state = {'replay_id':None,'patients':[],'incidents':[],'storage':'supabase' if store.hosted else 'local',
         'error':None,'revision':'initial'}
folder = None
file_cache = {}


def latest_folder():
    files = [p for p in Path('outputs/live').glob('*/*/*.parquet') if p.stem.isascii() and p.stem.isdecimal()]
    return max(files,key=lambda p:p.stat().st_mtime).parent if files else None


def collect():
    current = latest_folder()
    if current is None:
        return current, {'replay_id':None,'patients':[],'incidents':[],'storage':state['storage'],'error':None}
    replay = str(uuid.uuid5(uuid.NAMESPACE_URL,str(current)))
    ids = patient_ids()
    changed_paths = [p for p in current.glob('*.parquet')
                     if p.stem.isascii() and p.stem.isdecimal()
                     and file_cache.get(str(p),{}).get('signature') != (p.stat().st_mtime_ns,p.stat().st_size)]
    for detector in ('Hybrid','Isolation Forest','One-Class SVM','Sequence'):
        sync(current,ids,detector,paths=changed_paths)
    patients = []
    for case,pid in sorted(ids.items()):
        p = current/f'{case}.parquet'
        if not p.exists():
            patients.append(dict(case_id=case,patient_id=pid,second=None,vitals={},changes='Awaiting readings',
                                 change_second=None,provisional=False,training=False,status='Waiting',chart=[],updated_at=None))
            continue
        signature = (p.stat().st_mtime_ns,p.stat().st_size)
        cached = file_cache.get(str(p))
        if cached and cached['signature'] == signature:
            patient = dict(cached['patient'])
            if patient['status'] != 'Complete' and time.time()-p.stat().st_mtime > 15:
                patient['status'] = 'Stalled'
            patients.append(patient)
            continue
        df = pd.read_parquet(p).reset_index(drop=True)
        diff = changes(df)
        hits = df.index[diff.any(axis=1)]
        j = int(hits[-1]) if len(hits) else 0
        updated = p.stat().st_mtime
        patients.append(dict(case_id=case,patient_id=pid,second=int(df.time_index.iat[-1]),
            vitals={c.split('/')[-1]:float(df[c].iat[-1]) for c in VITALS},
            changes=describe(df,diff,j),change_second=int(df.time_index.iat[j]),
            provisional=not bool(df.finalized.iat[-1]),training=bool(df.training_replay.iat[-1]) if 'training_replay' in df else False,
            status='Complete' if df.finalized.all() else 'Receiving' if time.time()-updated<15 else 'Stalled',
            updated_at=datetime.fromtimestamp(updated,timezone.utc).isoformat(),
            chart=df.tail(300)[['time_index',VITALS[0],'anomaly']].rename(columns={VITALS[0]:'hr'}).to_dict('records')))
        patients[-1].update(presentation(df,case))
        file_cache[str(p)] = {'signature':signature, 'patient':patients[-1]}
    local_incidents = []
    # Publish local detector events idempotently. Hosted acknowledgment is never overwritten.
    from alert_history import history
    from backend.store import incident_id
    for method in ('Hybrid','Isolation Forest','One-Class SVM','Sequence'):
        for x in history(current,method).itertuples():
            local_incidents.append(dict(id=incident_id(str(current),x.caseid,x.detector,x.second),
                case_id=x.caseid,detector=x.detector,second=x.second,vitals=x.vitals,
                addressed_at=None if pd.isna(x.acknowledged) else x.acknowledged))
    store.publish(replay,patients,local_incidents)
    incidents = store.incidents(current,replay)
    pid_map = {p['case_id']:p['patient_id'] for p in patients}
    for item in incidents:
        item['patient_id'] = pid_map.get(item['case_id'])
    return current, dict(replay_id=replay,patients=patients,incidents=incidents,storage=state['storage'],error=None)


async def refresh():
    global state, folder
    async with lock:
        try:
            new_folder, payload = await asyncio.to_thread(collect)
            revision = hashlib.sha256(json.dumps(payload,sort_keys=True,allow_nan=False).encode()).hexdigest()
            folder = new_folder
            state = {**payload,'revision':revision}
        except Exception:
            log.exception('Patient snapshot refresh failed')
            state = {**state,'error':'Live updates interrupted. Last received readings remain visible.',
                     'revision':str(time.time())}


async def worker():
    while True:
        await refresh()
        await asyncio.sleep(2)


@asynccontextmanager
async def lifespan(app):
    await refresh()
    task = asyncio.create_task(worker())
    yield
    task.cancel()
    try:
        await task
    except asyncio.CancelledError:
        pass
    store.client.close()


app = FastAPI(title='Vital Observatory API',lifespan=lifespan)


async def authorize(token):
    if not store.hosted:
        return 'local-reviewer'
    if not token:
        raise HTTPException(401,'Sign in to continue')
    response = await asyncio.to_thread(store.client.get,f'{store.url}/auth/v1/user',
                                       headers={'Authorization':f'Bearer {token}'})
    if response.status_code != 200 or response.json().get('id') != store.owner:
        raise HTTPException(403,'This account cannot access this replay')
    return response.json()['id']


def require_local_setup(request: Request):
    if store.hosted:
        raise HTTPException(409,'Supabase is already connected')
    if not request.client or request.client.host not in ('127.0.0.1','::1'):
        raise HTTPException(403,'Setup is available only from this computer')
    if request.headers.get('host') not in ('127.0.0.1:8600','localhost:8600','[::1]:8600'):
        raise HTTPException(403,'Open setup from the local dashboard address')
    origin = request.headers.get('origin')
    if origin and origin != str(request.base_url).rstrip('/'):
        raise HTTPException(403,'Origin not allowed')


@app.exception_handler(RequestValidationError)
async def validation_error(request: Request, error: RequestValidationError):
    # Setup fields can contain credentials. Never echo invalid input values.
    return JSONResponse(status_code=422,content={'detail':'Please check the required fields and their format.'})


@app.get('/setup',response_class=HTMLResponse)
async def setup_page(request: Request):
    require_local_setup(request)
    return HTMLResponse(setup_html(),headers={'Cache-Control':'no-store',
        'Referrer-Policy':'no-referrer','X-Frame-Options':'DENY'})


@app.post('/api/setup')
async def configure(body: SetupRequest, request: Request):
    global store, state
    require_local_setup(request)
    if not secrets.compare_digest(body.setup_token,SETUP_TOKEN):
        raise HTTPException(403,'Setup session expired. Reload the setup page.')
    async with lock:
        if store.hosted:
            raise HTTPException(409,'Supabase is already connected')
        try:
            values = await asyncio.to_thread(provision,body)
        except SetupFailure as error:
            raise HTTPException(400,str(error)) from None
        await asyncio.to_thread(save_settings,values)
        os.environ.update(values)
        new_store = Store()
        old_store = store
        store = new_store
        state = {**state,'storage':'supabase','revision':str(time.time())}
        old_store.client.close()
    await refresh()
    return {'connected':True,'storage':'supabase'}


@app.get('/health')
async def health():
    return {'ready':state['error'] is None,'storage':state['storage']}


@app.get('/api/config')
async def config():
    import os
    return {'auth_required':store.hosted,'supabase_url':store.url,
            'supabase_publishable_key':os.getenv('SUPABASE_PUBLISHABLE_KEY','')}


@app.get('/api/snapshot')
async def snapshot(request: Request):
    await authorize(request.headers.get('Authorization','').removeprefix('Bearer '))
    return state


@app.get('/api/cases/{case_id}/readings')
async def readings(case_id: int, request: Request, signal: str = 'HR',
                   limit: int = Query(default=300,ge=10,le=1800)):
    await authorize(request.headers.get('Authorization','').removeprefix('Bearer '))
    column = 'Solar8000/' + signal
    if column not in VITALS:
        raise HTTPException(422,'Unknown vital sign')
    current = folder
    if current is None or case_id not in patient_ids():
        raise HTTPException(404,'Patient case not available')
    path = current/f'{case_id}.parquet'
    if not path.exists():
        raise HTTPException(404,'Awaiting readings')
    def read():
        frame = pd.read_parquet(path,columns=['time_index',column,'anomaly']).tail(limit)
        return frame.rename(columns={column:'hr'}).to_dict('records')
    return {'replay_id':state['replay_id'],'signal':signal,'points':await asyncio.to_thread(read)}


class Address(BaseModel):
    replay_id: uuid.UUID
    incident_ids: list[uuid.UUID] = Field(min_length=1,max_length=200)


@app.post('/api/incidents/address')
async def address(body: Address, request: Request):
    # Same-origin requests only for local mutation endpoints.
    origin = request.headers.get('origin')
    if origin and origin != str(request.base_url).rstrip('/'):
        raise HTTPException(403,'Origin not allowed')
    reviewer = await authorize(request.headers.get('Authorization','').removeprefix('Bearer '))
    async with lock:
        if str(body.replay_id) != state['replay_id'] or folder is None:
            raise HTTPException(409,'Replay changed; refresh and review the current patient')
        await asyncio.to_thread(store.address,folder,state['replay_id'],
                                [str(i) for i in body.incident_ids],reviewer)
    await refresh()
    return state


@app.websocket('/api/live')
async def live(ws: WebSocket):
    if ws.headers.get('origin') not in (None,f'http://{ws.headers.get("host")}',f'https://{ws.headers.get("host")}'):
        await ws.close(code=1008)
        return
    await ws.accept()
    try:
        # Token is sent as a message, never as a URL parameter.
        auth = await asyncio.wait_for(ws.receive_json(),timeout=15)
        await authorize(auth.get('token',''))
        last = None
        while True:
            if state['revision'] != last:
                await ws.send_json(state)
                last = state['revision']
            try:
                await asyncio.wait_for(ws.receive_text(),timeout=1)
            except asyncio.TimeoutError:
                pass
    except (WebSocketDisconnect, asyncio.TimeoutError):
        pass
    except HTTPException:
        await ws.close(code=1008)


dist = Path('web/dist')
if dist.exists():
    app.mount('/',StaticFiles(directory=dist,html=True),name='dashboard')
