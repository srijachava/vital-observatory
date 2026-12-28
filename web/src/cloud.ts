import type {SupabaseClient} from '@supabase/supabase-js';
import type {Patient,Incident,Snapshot} from './types';

export const cloudConfig=import.meta.env.MODE==='cloud'
 ? {auth_required:true,supabase_url:import.meta.env.VITE_SUPABASE_URL||'',supabase_publishable_key:import.meta.env.VITE_SUPABASE_PUBLISHABLE_KEY||''}:null;

export function cloudPoints(patient:Patient|undefined,signal:string):Patient['chart']{
 const window=patient?.signal_windows;
 if(!window?.values?.[signal])return [];
 return window.times.map((time_index,index)=>({time_index,hr:window.values[signal][index],anomaly:window.flags[index]}));
}

export async function readCloudSnapshot(client:SupabaseClient,preferred='latest',source='replay'):Promise<Snapshot>{
 const replays=await client.from('monitoring_replays').select('id,created_at').eq('source',source).order('created_at',{ascending:false}).limit(100);
 if(replays.error)throw replays.error;
 const replay=(preferred==='latest'?replays.data?.[0]?.id:preferred)||null;
 if(!replay)return {replay_id:null,patients:[],incidents:[],storage:'supabase',error:null,revision:'empty'};
 const response=await client.from('patient_status').select('*').eq('replay_id',replay).order('case_id');
 if(response.error)throw response.error;
 const patients:Patient[]=response.data.map(row=>{
   const display=row.display_state||{};
   const status=display.status==='Complete'?'Complete':
     Date.now()-Date.parse(row.updated_at)<20000?'Receiving':'Stalled';
   return {case_id:row.case_id,patient_id:row.patient_id,second:row.last_second,
     vitals:row.last_values,changes:display.changes||'Awaiting updated signal context',
     change_second:display.change_second??row.last_second,provisional:row.provisional,
     training:row.training_replay,status,updated_at:row.updated_at,chart:[],signal_windows:display.signal_windows,analysis:display.analysis};
 });
 const ids=new Map(patients.map(p=>[p.case_id,p.patient_id]));
 const incidents:Incident[]=[];
 for(let offset=0;;offset+=500){
   const page=await client.from('patient_incidents').select('*').eq('replay_id',replay)
     .order('created_at',{ascending:false}).order('id').range(offset,offset+499);
   if(page.error)throw page.error;
   incidents.push(...page.data.map(row=>({id:row.id,case_id:row.case_id,patient_id:ids.get(row.case_id)||0,
     detector:row.detector,second:row.start_second,
     vitals:row.changed_vitals.map((v:{description?:string})=>v.description||'').join(' · '),
     addressed_at:row.addressed_at})));
   if(page.data.length<500)break;
 }
 const payload={replay_id:replay,patients,incidents,storage:'supabase',error:null,replays:replays.data||[]};
 return {...payload,revision:JSON.stringify(payload)};
}

export async function addressCloud(client:SupabaseClient,replay:string,ids:string[]){
 const result=await client.rpc('address_patient_incidents',{p_replay_id:replay,p_incident_ids:ids});
 if(result.error)throw result.error;
}

export function watchCloud(client:SupabaseClient,install:(s:Snapshot)=>void,
 status:(s:string)=>void,error:(s:string)=>void,onReconnect:()=>void,preferred='latest',source='replay'){
 let stopped=false,loading=false,again=false,connectedOnce=false;
 let debounce:ReturnType<typeof setTimeout>|undefined;
 async function load(){
   if(stopped)return;
   if(loading){again=true;return}
   loading=true;
   try{
     const snapshot=await readCloudSnapshot(client,preferred,source);
     if(!stopped)install(snapshot);
   }catch(e){if(!stopped){status('Reconnecting');error((e as Error).message||'Live connection interrupted')}}
   finally{loading=false;if(again&&!stopped){again=false;void load()}}
 }
 function queue(){clearTimeout(debounce);debounce=setTimeout(()=>void load(),500)}
 status('Connecting');
 void load();
 const channel=client.channel('patient-monitor-'+crypto.randomUUID())
   .on('postgres_changes',{event:'*',schema:'public',table:'patient_status'},queue)
   .on('postgres_changes',{event:'*',schema:'public',table:'patient_incidents'},queue)
   .on('postgres_changes',{event:'*',schema:'public',table:'monitoring_replays'},queue)
   .subscribe(state=>{
     if(stopped)return;
     if(state==='SUBSCRIBED'){
       if(connectedOnce)onReconnect();
       connectedOnce=true;status('Connected');void load();
     }else if(state==='CHANNEL_ERROR'||state==='TIMED_OUT'||state==='CLOSED')status('Reconnecting');
   });
 // Reconcile missed events after sleep or a temporary socket disconnect.
 const check=setInterval(()=>void load(),60000);
 const visible=()=>{if(document.visibilityState==='visible'){onReconnect();void load()}};
 document.addEventListener('visibilitychange',visible);
 return ()=>{stopped=true;clearInterval(check);clearTimeout(debounce);
   document.removeEventListener('visibilitychange',visible);void client.removeChannel(channel)};
}
