import {useEffect,useMemo,useRef,useState} from 'react';
import Plotly from 'plotly.js-dist-min';
import research from './research-data.json';
import type {Patient,Detector,Row,WindowData} from './types';
const units:Record<string,string>={HR:'bpm',ART_SBP:'mmHg',ART_DBP:'mmHg',ART_MBP:'mmHg',BT:'°C',RR:'br/min',FEO2:'%',FIO2:'%',ETCO2:'mmHg'};
const names:Record<string,string>={HR:'Heart rate',ART_SBP:'Arterial systolic pressure',ART_DBP:'Arterial diastolic pressure',ART_MBP:'Mean arterial pressure',BT:'Body temperature',RR:'Respiratory rate',FEO2:'Expired oxygen',FIO2:'Inspired oxygen',ETCO2:'End-tidal CO₂'};
const palette=['#1c5676','#287b65','#bd8044','#7965a0','#4c92b3','#bd5349','#758c44','#505e6b','#ae7c32'];
function text(v:unknown):string{if(v===null||v===undefined)return '—';if(typeof v==='number')return Number.isInteger(v)?v.toLocaleString():v.toFixed(3);return typeof v==='object'?JSON.stringify(v):String(v)}
export function Table({rows}:{rows:Row[]}){
 if(!rows.length)return <p className="muted">No records in this view.</p>;
 const cols=Object.keys(rows[0]);
 return <div className="table-scroll"><table><thead><tr>{cols.map(c=><th key={c}>{c}</th>)}</tr></thead><tbody>{rows.map((r,i)=><tr key={String(r.id??r.Second??r.episode_id??i)}>{cols.map(c=><td key={c}>{text(r[c])}</td>)}</tr>)}</tbody></table></div>;
}
function Plot({traces,layout={},dark=false,identity,height=240}:{traces:Record<string,unknown>[];layout?:Record<string,unknown>;dark?:boolean;identity:string;height?:number}){
 const element=useRef<HTMLDivElement>(null);
 useEffect(()=>{
  const node=element.current;if(!node)return;
  const observer=new ResizeObserver(()=>{void Plotly.Plots.resize(node)});
  observer.observe(node);
  return ()=>{observer.disconnect();Plotly.purge(node)};
 },[]);
 useEffect(()=>{
  if(!element.current)return;
  const color=dark?'#e3e8e6':'#333b40',grid=dark?'#30383f':'#ecebe5';
  void Plotly.react(element.current,traces,{height,margin:{l:65,r:60,t:20,b:45},
   paper_bgcolor:'transparent',plot_bgcolor:'transparent',font:{family:'IBM Plex Sans, sans-serif',size:12,color},
   xaxis:{title:{text:'Elapsed seconds'},gridcolor:grid,zeroline:false},
   yaxis:{gridcolor:grid,zeroline:false},hovermode:'x unified',showlegend:false,
   uirevision:identity,...layout},{responsive:true,displaylogo:false,scrollZoom:false,
    modeBarButtonsToRemove:['select2d','lasso2d'],toImageButtonOptions:{format:'png',filename:'patient-signals'}});
 },[traces,layout,dark,identity,height]);
 return <div className="plot" ref={element} role="img" aria-label={identity}/>;
}
export function ResearchPanel({patient,patients,method,signals,dark,source}:{patient:Patient;patients:Patient[];method:Detector;signals:string[];dark:boolean;source:string}){
 const [tab,setTab]=useState('Overview'),[view,setView]=useState('Latest 300 seconds'),[events,setEvents]=useState('Detector flags');
 const [search,setSearch]=useState(''),[device,setDevice]=useState('All devices');
 const analysis=patient.analysis,detector=analysis?.detectors[method];
 const window:WindowData|undefined=view==='Entire case'?analysis?.windows.entire:
  view==='Around a flag'?analysis?.windows.context:patient.signal_windows;
 const latest=detector?.latest;
 const traces=useMemo(()=>signals.map(signal=>{
  const vals=window?.values[signal]||[],times=window?.times||[];
  const flags=window?.detector_flags?.[method]||window?.flags||[];
  const scores=window?.scores?.[method]||[];
  return [{x:times,y:vals,type:'scatter',mode:'lines',name:names[signal],line:{color:dark?'#80b6d2':'#245e83',width:1.5}},
   {x:times.filter((_,i)=>flags[i]),y:vals.filter((_,i)=>flags[i]),type:'scatter',mode:'markers',name:'Flagged second',marker:{color:'#d34f47',size:6}},
   {x:times,y:scores,type:'scatter',mode:'lines',name:'Decision score',yaxis:'y2',line:{color:dark?'#70bc99':'#398865',width:1,dash:'dash'}}]
 }),[signals,window,method,dark]);
 const overlay=useMemo(()=>signals.map((signal,i)=>{
   const base=analysis?.baselines[signal];
   return {x:window?.times||[],y:(window?.values[signal]||[]).map(v=>base?.std?(v-base.mean)/base.std:0),
    name:signal,type:'scatter',mode:'lines',line:{color:palette[i%palette.length],width:1.5}};
 }),[signals,window,analysis]);
 const devices=Array.from(new Set(research.catalog.map(x=>x.Device))).sort();
 const filtered=research.catalog.filter(x=>(device==='All devices'||x.Device===device)&&JSON.stringify(x).toLowerCase().includes(search.toLowerCase()));
 const rawFlagCount=detector?.flags||0,rate=detector?.rate||0;
 const metricRows=analysis?.metrics||[];
 const sequenceScores=window?.scores?.Sequence||[];
 const shapes:Record<string,unknown>[]=[];
 let start:number|null=null;
 (window?.times||[]).forEach((t,i,arr)=>{
  if(sequenceScores[i]>0&&start===null)start=t;
  if(start!==null&&(sequenceScores[i]<=0||i===arr.length-1)){
   shapes.push({type:'rect',xref:'x',yref:'paper',x0:start,x1:t,y0:0,y1:1,fillcolor:'rgba(188,66,54,.13)',line:{width:0}});
   start=null;
  }
 });
 function exportJson(){
  const blob=new Blob([JSON.stringify({patient_id:patient.patient_id,case_id:patient.case_id,detector:method,analysis},null,2)],{type:'application/json'});
  const url=URL.createObjectURL(blob);const a=document.createElement('a');a.href=url;a.download='patient-'+patient.patient_id+'-diagnostics.json';a.click();URL.revokeObjectURL(url);
 }
 function exportCsv(){
  if(!window)return;
  const cols=['patient_id','case_id','second',...Object.keys(window.values),'flag'];
  const rows=window.times.map((t,i)=>[patient.patient_id,patient.case_id,t,...Object.values(window.values).map(v=>v[i]),window.detector_flags?.[method]?.[i]||false]);
  const blob=new Blob([cols.join(',')+'\n'+rows.map(r=>r.join(',')).join('\n')],{type:'text/csv'});
  const url=URL.createObjectURL(blob);const a=document.createElement('a');a.href=url;a.download='patient-'+patient.patient_id+'-chart-window.csv';a.click();URL.revokeObjectURL(url);
 }
 return <section className="patient-review">
 <div className="case-eyebrow">DE-IDENTIFIED PATIENT RECORD · SUBJECTID {patient.patient_id} · CASEID {patient.case_id}</div>
 <h1>Patient ID {patient.patient_id} · Case ID {patient.case_id}</h1>
 <p className="muted">Solar8000 nine-channel telemetry · 1 Hz resolution · Active detector <code>{method}</code></p>
 <div className="selected-metrics">
  <div><small>ELAPSED SECONDS</small><strong>{(analysis?.seconds??(patient.second||0)+1).toLocaleString()}</strong><span>0 to {patient.second?.toLocaleString()} s</span></div>
  <div><small>FLAGGED SECONDS</small><strong>{rawFlagCount.toLocaleString()}</strong><span>{detector?.episode_count||0} episodes · {method}</span></div>
  <div><small>FLAG RATE</small><strong>{(rate*100).toFixed(2)}%</strong><span>IF/SVM Jaccard {analysis?.agreement.jaccard_if_svm?.toFixed(2)||'—'}</span></div>
  <div><small>CASE THRESHOLD</small><strong>{analysis?.case_alert?'Exceeded':'Below'}</strong><span>&gt;30% model or &gt;20% sequence</span></div>
  <div><small>PROVISIONAL</small><strong>{analysis?.pending||0}</strong><span>Awaiting sequence closure</span></div>
 </div>
 <div role="tablist" aria-label="Patient analysis" className="analysis-tabs">{['Overview','Episodes & drivers','Data quality & cohort','Parameter catalog (196)','Thesis benchmark'].map(t=><button key={t} role="tab" aria-selected={tab===t} onClick={()=>setTab(t)}>{t}</button>)}</div>
 <div role="tabpanel">
 {tab==='Overview'&&<>
 <div className="incident-grid"><article className={'incident-card '+(latest?'alert':'clear')}>
 <div className="incident-kicker">ANOMALY ALERT · {method}<span>{latest?(latest.final?'FINAL':'PROVISIONAL'):'CLEAR'}</span></div>
 <h2>{latest?'Patient ID '+patient.patient_id+' · Case ID '+patient.case_id:'No '+method+' flags recorded'}</h2>
 <p>{latest?'Latest flag at '+latest.second+' s · score '+latest.score.toFixed(4):'No point-level flags in the received data.'}</p>
 <div className="delta-row">{(latest?.changes||'').split(' · ').filter(Boolean).map((x,i)=><span key={i}>{x}</span>)}</div>
 </article><article className="incident-card change"><div className="incident-kicker">LATEST READING CHANGE<span>{patient.change_second} S</span></div>
 <h2>Signal delta from previous second</h2><p>Comparing all nine Solar8000 channels against t − 1 s.</p>
 <div className="delta-row">{patient.changes.split(' · ').map((x,i)=><span key={i}>{x}</span>)}</div></article></div>
 <p className="micro">The alert card shows the latest raw model flag. Red patient cards use grouped, unaddressed incidents. A changed value alone does not establish an anomaly.</p>
 <details><summary>Review changes and alerts</summary><div className="segmented">{['Detector flags','All changes'].map(e=><button aria-pressed={events===e} key={e} onClick={()=>setEvents(e)}>{e}</button>)}</div>
 <Table rows={events==='Detector flags'?detector?.events||[]:analysis?.changes||[]}/><p className="micro">Latest 100 events, newest first.</p></details>
 <div className="section-head"><h2>Waveforms</h2><span className="legend">Measurement <b className="red-text">● Flagged second</b> <b className="green-text">┄ Score (right axis)</b></span></div>
 <div className="channel-strip">{signals.map(s=><div key={s}><small>{s} <span>{analysis?.coverage[s]===undefined?'n/a':analysis.coverage[s].toFixed(1)+'% obs.'}</span></small><strong>{patient.vitals[s]?.toFixed(s==='BT'?1:0)} <i>{units[s]}</i></strong></div>)}</div>
 <div className="segmented">{['Latest 300 seconds','Entire case','Around a flag'].map(v=><button key={v} aria-pressed={view===v} onClick={()=>setView(v)}>{v}</button>)}</div>
 {!signals.length?<p>Select vital signs from the sidebar.</p>:signals.map((s,i)=><div className="wave-row" key={s}><div className="wave-label">{names[s]} <span>{units[s]}</span></div>
 <Plot traces={traces[i]} identity={'wave-'+patient.case_id+'-'+s+'-'+method+'-'+view} dark={dark}
 layout={{yaxis:{title:{text:s+' ('+units[s]+')'},gridcolor:dark?'#30383f':'#ecebe5'},yaxis2:{overlaying:'y',side:'right',showgrid:false,zeroline:false,tickfont:{color:dark?'#70bc99':'#398865'}}}}/></div>)}
 <p className="micro">Counts, scores, and diagnostics use full-resolution readings. Charts use bounded samples for online delivery. Around-a-flag shows the latest Hybrid flag context.</p>
 <div className="section-head"><h2>Multivariate patterns</h2><span className="legend">Sequence window ≥60 / 100 s</span></div>
 <Plot traces={overlay} identity={'overlay-'+patient.case_id+'-'+view} dark={dark} height={350}
 layout={{showlegend:true,legend:{orientation:'h',y:-.2},yaxis:{title:{text:'Standard deviations (z)'}},shapes}}/>
 </>}
 {tab==='Episodes & drivers'&&<>
 <div className="section-head"><h2>Detector agreement</h2><span>Full received case · descriptive comparison</span></div>
 <Plot dark={dark} identity={'agreement-'+patient.case_id} height={280}
 traces={[{type:'bar',x:['Forest','SVM','Sequence','Hybrid'],y:[analysis?.agreement.forest_flags||0,analysis?.agreement.svm_flags||0,analysis?.agreement.sequence_flags||0,analysis?.agreement.hybrid_flags||0],marker:{color:palette}}]}/>
 <h2>Detected episodes</h2><p className="muted">Nearby point flags are grouped for inspection. Incident acknowledgments are recorded separately.</p>
 <Table rows={(detector?.episodes||[]).map(e=>({'Episode':e.episode_id,'Start s':e.start_s,'End s':e.end_s,'Duration s':e.duration_s,'Flagged seconds':e.flagged_seconds,'Peak score':e.peak_score,'Status':e.status,'Top deviations':e.top_drivers}))}/>
 <h2 className="section-head">Latest flag · Channel deviation context</h2><p className="muted">Univariate deviations explain context, not model causation.</p>
 <Plot dark={dark} identity={'drivers-'+patient.case_id+'-'+method} height={300}
 traces={[{type:'bar',x:detector?.drivers.map(x=>x.signal)||[],y:detector?.drivers.map(x=>x.z_score)||[],marker:{color:'#547e9c'}}]}/>
 <Table rows={detector?.drivers||[]}/>
 </>}
 {tab==='Data quality & cohort'&&<>
 <h2>Signal quality · Patient {patient.patient_id}</h2><p className="muted">Coverage is measured before filling. Plausibility checks identify possible sensor artifacts.</p>
 <Table rows={analysis?.quality||[]}/>
 <div className="section-head"><h2>Cohort comparison</h2></div>
 <Table rows={patients.map(p=>({'Patient ID':p.patient_id,'Case ID':p.case_id,'Seconds':p.analysis?.seconds||0,
  'Hybrid flags':p.analysis?.agreement.hybrid_flags||0,'Flag rate %':(p.analysis?.agreement.hybrid_rate||0)*100,
  'IF/SVM Jaccard':p.analysis?.agreement.jaccard_if_svm||0,'Training replay':p.training?'Yes':'No'}))}/>
 </>}
 {tab==='Parameter catalog (196)'&&<>
 <h2>VitalDB parameter catalog</h2><p className="muted">All {research.catalog.length} catalog entries from the same local track catalog.</p>
 <div className="tools"><input aria-label="Search parameter" placeholder="Search SPO2, BIS, PEEP…" value={search} onChange={e=>setSearch(e.target.value)}/>
 <select aria-label="Device filter" value={device} onChange={e=>setDevice(e.target.value)}><option>All devices</option>{devices.map(d=><option key={d}>{d}</option>)}</select></div>
 <Table rows={filtered}/>
 </>}
 {tab==='Thesis benchmark'&&<>
 <h2>Thesis benchmark & audit</h2><p className="muted">Full-resolution {source==='evaluation'?'held-out evaluation':'active replay'} metrics against transparent rule-based reference labels. These are not clinician ground truth.</p>
 <Table rows={metricRows}/><h3>Thesis-reported Table 4.1</h3><Table rows={research.thesis}/>
 <details><summary>Reference rule breakdown</summary><Table rows={analysis?.rules||[]}/></details>
 <div className="section-head"><h2>Correlation and redundancy</h2></div><Table rows={analysis?.high_correlations||[]}/>
 <h3>Feature fallback audit</h3><Table rows={analysis?.fallback||[]}/>
 <h3>V2 ablation study · Saved local results</h3><Table rows={research.ablation}/>
 <details><summary>Implementation audit and limitations</summary><Table rows={research.audit}/></details>
 </>}
 </div>
 <div className="export-actions"><span>VitalDB Open Dataset · Local research prototype</span><button onClick={exportJson}>Export report JSON</button><button onClick={exportCsv}>Export displayed chart CSV</button></div>
 </section>;
}
