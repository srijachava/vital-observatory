import React, {memo, useEffect, useRef, useState} from 'react';
import {createRoot} from 'react-dom/client';
import {createClient, type SupabaseClient} from '@supabase/supabase-js';
import './style.css';

import type {Patient,Incident,Snapshot,Detector} from './types';
import {ResearchPanel,Table} from './ResearchPanel';
import {cloudConfig,readCloudSnapshot,watchCloud,addressCloud,cloudPoints} from './cloud';
type Config={auth_required:boolean;supabase_url:string;supabase_publishable_key:string};
type Toast={id:string;text:string};
const showTime=(s:number|null)=>s===null?'—':s.toLocaleString()+' s';
const headers=(token:string):Record<string,string>=>token?{Authorization:'Bearer '+token}:{};
const format=(n:number|undefined)=>n===undefined?'—':Number(n.toFixed(1)).toString();

const Wave=memo(function Wave({points}:{points:Patient['chart']}){
 if(points.length<2)return <div className="empty">Waiting for heart-rate readings</div>;
 const min=Math.min(...points.map(p=>p.hr))-3,max=Math.max(...points.map(p=>p.hr))+3;
 const x=(i:number)=>i/(points.length-1)*900,y=(v:number)=>180-(v-min)/(max-min)*150;
 return <svg viewBox="0 0 900 210" role="img" aria-label="Selected vital sign over the latest received seconds">
 {[30,80,130,180].map(n=><line key={n} x1="0" x2="900" y1={n} y2={n} stroke="#25343a"/>)}
 <polyline fill="none" stroke="#67d9c2" strokeWidth="2" points={points.map((p,i)=>x(i)+','+y(p.hr)).join(' ')}/>
 {points.map((p,i)=>p.anomaly?<circle key={p.time_index} cx={x(i)} cy={y(p.hr)} r="3" fill="#fb826e"/>:null)}
 <text x="0" y="205" fill="#90a5af" fontSize="12">{showTime(points[0].time_index)}</text>
 <text x="800" y="205" fill="#90a5af" fontSize="12">{showTime(points.at(-1)!.time_index)}</text></svg>;
});

const Card=memo(function Card({patient,open,onSelect,onAddress,busy,selected,method}:{
 patient:Patient;open:Incident[];onSelect:()=>void;onAddress:()=>void;busy:boolean;selected:boolean;method:Detector}){
 const changed=patient.second!==null&&patient.change_second!==null&&patient.second-patient.change_second<=10;
 const count=patient.analysis?.detectors[method]?.flags||0;
 return <article className={'patient '+(open.length?'red ':changed?'changed ':'')+(selected?'selected':'')} aria-label={'Patient '+patient.patient_id}>
 <div className="card-head"><button className="patient-id-button" onClick={onSelect}>Patient ID {patient.patient_id}</button><span>Case {patient.case_id}</span></div>
 <div className="patient-card-status">{open.length?open.length+' unaddressed concern'+(open.length>1?'s':''):'No unaddressed concerns'}</div>
 <p className="case-line">{patient.status==='Complete'?'Replay complete':patient.status} · {showTime(patient.second)} received · {count} total flags</p>
 <div className="change"><b>{changed?'Vitals changed':'Last change'} · {showTime(patient.change_second)}</b><p>{patient.changes}</p></div>
 <div className="card-meta"><span>{patient.provisional?'Recent predictions provisional':'Finalized'}</span><span>{patient.training?'Training-data replay':'Held-out replay'}</span></div>
 <button className="address" onClick={onAddress} disabled={!open.length||busy}>{busy?'Saving…':'✓ Concern addressed'}</button>
 </article>;
});

function App(){
 const [config,setConfig]=useState<Config|null>(null),[auth,setAuth]=useState<SupabaseClient|null>(null);
 const [token,setToken]=useState(''),[email,setEmail]=useState(''),[password,setPassword]=useState('');
 const [data,setData]=useState<Snapshot|null>(null),[connection,setConnection]=useState('Connecting');
 const [error,setError]=useState(''),[toasts,setToasts]=useState<Toast[]>([]);
 const [selected,setSelected]=useState<number|null>(10),[busy,setBusy]=useState<number|null>(null);
 const [filter,setFilter]=useState('all'),[search,setSearch]=useState(''),[historyPage,setHistoryPage]=useState(0);
 const [notice,setNotice]=useState('');
 const seen=useRef(new Set<string>()), baseline=useRef<string|null>(null);
 const received=useRef<Snapshot|null>(null), timers=useRef(new Set<ReturnType<typeof setTimeout>>());
 const historyRef=useRef<HTMLElement>(null);
 const [dark,setDark]=useState(()=>localStorage.getItem('vital-theme')==='dark');
 const [method,setMethod]=useState<Detector>('Hybrid');
 const [signals,setSignals]=useState(['HR','ART_SBP','ART_DBP','BT','RR','ETCO2']);
 const [source,setSource]=useState('replay'),[replayChoice,setReplayChoice]=useState('latest');
 const [auto,setAuto]=useState(true),[mobile,setMobile]=useState(false);
 const autoRef=useRef(true);
 useEffect(()=>{document.documentElement.dataset.theme=dark?'dark':'light';localStorage.setItem('vital-theme',dark?'dark':'light')},[dark]);

 const [signal,setSignal]=useState('HR'),[signalPoints,setSignalPoints]=useState<Patient['chart']>([]);
 const signalSecond=data?.patients.find(p=>p.case_id===selected)?.second;
 useEffect(()=>{
   if(selected===null){setSignalPoints([]);return;}
   if(cloudConfig){
     setSignalPoints(cloudPoints(data?.patients.find(p=>p.case_id===selected),signal));
     return;
   }
   const controller=new AbortController();
   fetch('/api/cases/'+selected+'/readings?signal='+encodeURIComponent(signal),
         {headers:headers(token),signal:controller.signal})
     .then(r=>{if(!r.ok)throw Error('Could not load signal');return r.json()})
     .then(result=>setSignalPoints(result.points))
     .catch(e=>{if(e.name!=='AbortError')setError(e.message)});
   return ()=>controller.abort();
 },[selected,signal,signalSecond,token,data?.replay_id]);
 function install(s:Snapshot,force=false){
   received.current=s;
   if(!autoRef.current&&!force)return;
   if(baseline.current===s.replay_id){
     const fresh=s.incidents.filter(i=>i.detector===method&&!seen.current.has(i.id)&&!i.addressed_at);
     if(fresh.length){
       const grouped=new Map<number,Incident[]>();
       fresh.forEach(i=>grouped.set(i.case_id,[...(grouped.get(i.case_id)||[]),i]));
       grouped.forEach(items=>{
         const item=items.sort((a,b)=>b.second-a.second)[0];
         const toast={id:item.id,text:'Patient '+item.patient_id+' · Case '+item.case_id+' · '+showTime(item.second)+' · '+item.vitals};
         setToasts(old=>[...old,toast].slice(-3));
         const timer=setTimeout(()=>{setToasts(old=>old.filter(t=>t.id!==toast.id));timers.current.delete(timer)},10000);
         timers.current.add(timer);
       });
     }
   }else{
     baseline.current=s.replay_id;
     seen.current.clear();
     setToasts([]);
     setHistoryPage(0);
   }
   s.incidents.forEach(i=>seen.current.add(i.id));
   received.current=s;
   setData(old=>old?.revision===s.revision?old:s);
 }
 useEffect(()=>{
   (cloudConfig?Promise.resolve(cloudConfig):fetch('/api/config').then(r=>{if(!r.ok)throw Error('Cannot load configuration');return r.json()})).then((c:Config)=>{
     setConfig(c);
     if(c.auth_required){
       if(!c.supabase_publishable_key)throw Error('Server needs SUPABASE_PUBLISHABLE_KEY for sign-in');
       const client=createClient(c.supabase_url,c.supabase_publishable_key);
       setAuth(client);
     }
   }).catch(e=>setError(e.message));
   return ()=>timers.current.forEach(clearTimeout);
 },[]);
 useEffect(()=>{
   if(!auth)return;
   const {data:{subscription}}=auth.auth.onAuthStateChange((_event,session)=>{
     setToken(session?.access_token||'');
     if(!session){setData(null);received.current=null;baseline.current=null;setConnection('Signed out');setToasts([])}
   });
   auth.auth.getSession().then(({data})=>setToken(data.session?.access_token||''));
   return ()=>subscription.unsubscribe();
 },[auth]);
 useEffect(()=>{
   if(!config||(config.auth_required&&!token))return;
   if(cloudConfig && auth){
     baseline.current=null;
     return watchCloud(auth, install, setConnection, message=>setError(message),
                       ()=>{baseline.current=null;},replayChoice,source);
   }
   let socket:WebSocket|undefined,stopped=false,retry:ReturnType<typeof setTimeout>|undefined,attempt=0;
   function connect(){
     baseline.current=null; // A reconnection loads missed state silently.
     setConnection('Connecting');
     socket=new WebSocket((location.protocol==='https:'?'wss://':'ws://')+location.host+'/api/live');
     socket.onopen=()=>{attempt=0;socket!.send(JSON.stringify({token}));setConnection('Connected')};
     socket.onmessage=e=>{try{install(JSON.parse(e.data))}catch{setError('Could not read a live update')}};
     socket.onclose=()=>{if(!stopped){setConnection('Reconnecting');retry=setTimeout(connect,Math.min(1000*2**attempt++,15000))}};
     socket.onerror=()=>socket?.close();
   }
   connect();
   return ()=>{stopped=true;clearTimeout(retry);socket?.close()};
 },[config,token,auth,replayChoice,source,method]);
 async function address(patient:Patient){
   const current=received.current;
   if(!current?.replay_id)return;
   const ids=current.incidents.filter(i=>i.case_id===patient.case_id&&i.detector===method&&!i.addressed_at).map(i=>i.id);
   if(!ids.length)return;
   setBusy(patient.case_id);setError('');
   try{
     if(cloudConfig && auth){
       await addressCloud(auth,current.replay_id,ids);
       install(await readCloudSnapshot(auth,replayChoice,source),true);
       setNotice('Patient '+patient.patient_id+' · Current concerns marked as addressed.');
       return;
     }
     const response=await fetch('/api/incidents/address',{method:'POST',headers:{'Content-Type':'application/json',...headers(token)},
       body:JSON.stringify({replay_id:current.replay_id,incident_ids:ids})});
     if(!response.ok)throw Error(response.status===409?'Replay changed. Review the latest patient before retrying.':'Could not save acknowledgment. Please retry.');
     install(await response.json());
     setNotice('Patient '+patient.patient_id+' · Current concerns marked as addressed.');
   }catch(e){setError((e as Error).message)}
   finally{setBusy(null)}
 }
 async function signIn(e:React.FormEvent){
   e.preventDefault();setError('');
   if(!auth)return;
   const {error}=await auth.auth.signInWithPassword({email,password});
   if(error)setError(error.message);
   setPassword('');
 }
 const patients=data?.patients||[],incidents=data?.incidents||[];
 const selectedIncidents=incidents.filter(i=>i.detector===method);
 const open=selectedIncidents.filter(i=>!i.addressed_at);
 const chosen=patients.find(p=>p.case_id===selected)||patients[0];
 const counts=new Map<number,number>();
 open.forEach(i=>counts.set(i.case_id,(counts.get(i.case_id)||0)+1));
 // Stable case ordering prevents cards jumping under the pointer as data arrives.
 // Open concerns occupy a separate section, each keyed by case ID.
 const visible=patients.filter(p=>(p.patient_id+' '+p.case_id).includes(search)&&(filter!=='open'||counts.has(p.case_id)));
 const attention=visible.filter(p=>counts.has(p.case_id)),others=visible.filter(p=>!counts.has(p.case_id));
 const allCards=[...attention,...others];
 const toggleSignal=(signal:string)=>setSignals(old=>old.includes(signal)?old.filter(s=>s!==signal):[...old,signal]);
 const active=patients.some(p=>p.status==='Receiving'),stalled=patients.some(p=>p.status==='Stalled');
 function refreshNow(){baseline.current=null;if(received.current)install(received.current,true)}
 return <div className="app">
 <button className="mobile-menu" aria-label="Toggle sidebar" onClick={()=>setMobile(!mobile)}>☰</button>
 <aside className={mobile?'open':''}><a className="brand" href="./?reviewer=1">◈ <span>Vital Observatory</span></a><p className="tag">SIGNALS · PATTERNS · INSIGHT</p>
 <label className="toggle"><input type="checkbox" checked={dark} onChange={e=>setDark(e.target.checked)}/><span>DARK MODE</span></label>
 <div className="control-section"><label className="control-label">DATA SOURCE</label>
 <label className="radio"><input type="radio" checked={source==='replay'} onChange={()=>{setSource('replay');setReplayChoice('latest')}}/>Kafka replay</label>
 <label className="radio"><input type="radio" checked={source==='evaluation'} onChange={()=>{setSource('evaluation');setReplayChoice('latest')}}/>Incremental evaluation</label></div>
 <div className="control-section"><label className="toggle"><input type="checkbox" checked={auto} onChange={e=>{autoRef.current=e.target.checked;setAuto(e.target.checked);if(e.target.checked)refreshNow()}}/><span>AUTO-UPDATE VIEW</span></label>
 <button className="quiet" onClick={refreshNow}>Refresh readings now</button><p className="sidebar-note">Updates arrive in place without reloading the page. {auto?'Live view is on.':'View paused; streaming continues.'}</p></div>
 <label className="control-label" htmlFor="detector">DETECTOR</label><select id="detector" value={method} onChange={e=>setMethod(e.target.value as Detector)}>{['Hybrid','Isolation Forest','One-Class SVM','Sequence'].map(m=><option key={m}>{m}</option>)}</select>
 <label className="control-label">VITAL SIGNS</label><div className="signal-chips">{signals.map(s=><button key={s} onClick={()=>toggleSignal(s)} aria-label={'Remove '+s}>{s} ×</button>)}</div>
 <details className="signal-picker"><summary>Choose vital signs</summary>{['HR','ART_SBP','ART_DBP','ART_MBP','BT','RR','FEO2','FIO2','ETCO2'].map(s=><label className="radio" key={s}><input type="checkbox" checked={signals.includes(s)} onChange={()=>toggleSignal(s)}/>{s}</label>)}</details>
 <div className="sidebar-caveats"><span className="control-label">METHODOLOGY & CAVEATS</span>
 <p><strong>Research prototype only.</strong> Flags represent unsupervised model outputs on recorded telemetry.</p>
 <p>Imputed gaps may mask sensor loss. Case 32 contains sparse arterial pressure readings.</p>
 <p>Identifiers use VitalDB de-identified subjectid and caseid.</p></div>
 {token&&<button className="quiet" onClick={()=>auth?.auth.signOut()}>Sign out</button>}
 </aside>
 <main><header className="masthead"><div><strong>Patient monitoring</strong><p>Anomaly detection · Powered by Spark and Kafka</p></div>
 <div className="masthead-status"><span className="status-badge">{source==='evaluation'?'Offline evaluation':active?'Receiving readings':stalled?'Waiting for readings':'Replay finished'}</span><span>Replay ID <code>{data?.replay_id?.slice(0,12)||'—'}</code></span><span>{patients.some(p=>p.provisional)?'Recent predictions provisional':'All predictions finalized'}</span><span>{connection} · {auto?'Live updates':'View paused'}</span></div></header>
 {error&&<div className="banner error" role="alert">{error}<button onClick={()=>setError('')}>×</button></div>}
 {data?.error&&<div className="banner error">{data.error}</div>}
 {notice&&<div className="banner success" role="status">{notice}<button onClick={()=>setNotice('')}>×</button></div>}
 {config?.auth_required&&!token?<form className="login" onSubmit={signIn}><h2>Sign in to your workspace</h2>
 <label>Email<input required type="email" autoComplete="username" value={email} onChange={e=>setEmail(e.target.value)}/></label>
 <label>Password<input required type="password" autoComplete="current-password" value={password} onChange={e=>setPassword(e.target.value)}/></label>
 <button className="address">Sign in</button></form>:<>
 <div className="workspace-selectors"><label><span className="control-label">REPLAY</span><select value={replayChoice} onChange={e=>setReplayChoice(e.target.value)}><option value="latest">Most recent</option>{data?.replays?.map(r=><option key={r.id} value={r.id}>{r.id.slice(0,12)} · {new Date(r.created_at).toLocaleDateString()}</option>)}</select></label>
 <label><span className="control-label">PATIENT AND PROCEDURE</span><select value={chosen?.case_id||''} onChange={e=>setSelected(Number(e.target.value))}>{patients.map(p=><option key={p.case_id} value={p.case_id}>Patient ID {p.patient_id} · Case ID {p.case_id}</option>)}</select></label></div>
 <div className="toolbar"><div><h2>All patients · Live overview</h2><p>Red cards stay red until you mark the concern as addressed. New incidents turn them red again. Amber marks recent vital changes.</p></div></div>
 <div className="overview-tools"><input aria-label="Search patient or case ID" placeholder="Search patient ID…" value={search} onChange={e=>setSearch(e.target.value)}/>
 <select aria-label="Patient filter" value={filter} onChange={e=>setFilter(e.target.value)}><option value="all">All patients</option><option value="open">Needs attention</option></select>
 <span>{patients.length} patients · {counts.size} need attention · {selectedIncidents.length-open.length} addressed</span></div>
 {!patients.length&&<div className="empty">{connection==='Connected'?'Waiting for data in this source.':'Connecting to patient data…'}</div>}
 <div className="grid">{allCards.map(p=><Card key={p.case_id} patient={p} method={method}
 open={open.filter(i=>i.case_id===p.case_id)} onSelect={()=>setSelected(p.case_id)}
 onAddress={()=>address(p)} busy={busy===p.case_id} selected={chosen?.case_id===p.case_id}/>)}</div>
 <details className="history" ref={historyRef as React.RefObject<HTMLDetailsElement>}><summary>Patient alert history</summary><p>Confirmed incidents and concern acknowledgments · {method}</p>
 <div className="table-scroll"><table><thead><tr><th>Patient / Case</th><th>At</th><th>Changed vitals</th><th>Status</th></tr></thead>
 <tbody>{selectedIncidents.slice(historyPage*20,historyPage*20+20).map(i=><tr key={i.id}><td><strong>{i.patient_id}</strong><small>Case {i.case_id}</small></td><td>{showTime(i.second)}</td>
 <td>{i.vitals}</td><td><span className={'pill '+(!i.addressed_at?'danger':'')}>{i.addressed_at?'Concern addressed':'Needs attention'}</span>{i.addressed_at&&<small>{new Date(i.addressed_at).toLocaleString()}</small>}</td></tr>)}</tbody></table></div>
 {!selectedIncidents.length&&<p className="muted">No confirmed incidents.</p>}
 {selectedIncidents.length>20&&<div className="pagination"><button disabled={!historyPage} onClick={()=>setHistoryPage(p=>p-1)}>Previous</button><span>Page {historyPage+1}</span><button disabled={(historyPage+1)*20>=selectedIncidents.length} onClick={()=>setHistoryPage(p=>p+1)}>Next</button></div>}</details>
 {chosen&&<><div className="selected-label">Selected patient · Detailed review</div><ResearchPanel patient={chosen} patients={patients} method={method} signals={signals} dark={dark} source={source}/></>}
 </>}
 <footer>VitalDB Open Dataset · Research prototype<span>Supabase shared storage · Reviewer access</span></footer>
 </main><div className="toasts" aria-live="polite">{toasts.map(t=><div className="toast" key={t.id}><b>New patient concern</b><button aria-label="Dismiss notification" onClick={()=>setToasts(old=>old.filter(x=>x.id!==t.id))}>×</button><p>{t.text}</p></div>)}</div>
 </div>;
}
createRoot(document.getElementById('root')!).render(<App/>);
