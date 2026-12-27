import { numericInputAllowed } from './numericInput';
import React,{useEffect,useRef,useState} from 'react';
import {LatestRequest} from './latestRequest';
import {timedRead} from './timedRead';
import {ActionGate,actionFailureMessage,runWorkspaceAction} from './actionResult';
import {Series,validRecurringSeries} from './recurringData';
import {UncertainMutationError} from './actionResult';
import {readPendingCreations,clearPendingCreation,inspectPendingCreation,cancelPendingCreation,resolveUnverifiedCreation,newCreationToken,submitPersistedCreation,watchPendingCreations} from './pendingCreation';
import {withOptionalCreationLock} from './creationLock';

function pendingSeries():number[] {
 return Object.keys(readPendingCreations(window.localStorage)).filter(key=>key.startsWith('recurring:')).map(key=>Number(key.split(':')[1]));
}
async function mutation(url:string,body:object,token?:string):Promise<unknown> {
 const response=await fetch(url,{method:'POST',headers:{'Content-Type':'application/json',...(token?{'Idempotency-Key':token}:{})},body:JSON.stringify(body)});
 let data:unknown;try{data=await response.json()}catch{if(response.ok||response.status>=500)throw new UncertainMutationError('The request may have completed, but its response was unreadable.');throw new Error('The request was rejected.')}
 if(!response.ok){const detail=(data as {detail?:unknown})?.detail;if(response.status>=500)throw new UncertainMutationError('The request may have completed; check its receipt.');throw new Error(typeof detail==='string'?detail:'The request was rejected.')}
 return data;
}

type Job={id:number;chapter_id:number;status:string;scheduled_at?:string|null};

export default function RecurringSchedules({jobs,onChanged}:{jobs:Job[];onChanged:()=>Promise<void>}) {
 const [series,setSeries]=useState<Series[]>([]),[template,setTemplate]=useState(''),[hours,setHours]=useState('24'),[count,setCount]=useState('3'),[error,setError]=useState(''),[loadError,setLoadError]=useState(''),[loaded,setLoaded]=useState(false),[busy,setBusy]=useState(false);
 const [pending,setPending]=useState<number[]>(()=>{try{return pendingSeries()}catch{return [-1]}}),[missing,setMissing]=useState<number[]>([]),[unverified,setUnverified]=useState<number[]>([]);
 const latest=useRef(new LatestRequest()),gate=useRef(new ActionGate());
 const checkedTokens=useRef<Record<number,string>>({});
 useEffect(()=>{const sync=()=>{setMissing([]);setUnverified([]);try{setPending(pendingSeries())}catch{setPending([-1])}};sync();return watchPendingCreations(window,sync)},[]);
 async function refresh(){const token=latest.current.start();try{const {response,data}=await timedRead('/api/recurring-series');if(!response.ok||!validRecurringSeries(data))throw new Error('Could not refresh recurring schedules');if(latest.current.isCurrent(token)){setSeries(data);setLoaded(true);setLoadError('')}}catch(e){if(latest.current.isCurrent(token)){setLoadError('Could not refresh recurring schedules; displayed status may be out of date.');throw e}}}
 useEffect(()=>{let active=true;let timer:ReturnType<typeof setTimeout>;async function poll(){try{await refresh()}catch{}if(active)timer=setTimeout(poll,3000)}poll();return()=>{active=false;clearTimeout(timer);latest.current.invalidate()}},[]);
 async function run(url:string,body?:object){if(!gate.current.begin())return;setError('');setBusy(true);try{const result=await runWorkspaceAction(async()=>{const r=await fetch(url,{method:'POST',...(body?{headers:{'Content-Type':'application/json'},body:JSON.stringify(body)}:{})});if(!r.ok){const data=await r.json().catch(()=>({}));throw new Error(typeof data.detail==='string'?data.detail:'Could not update recurring schedule')}},async()=>{await Promise.all([onChanged(),refresh()])});if(result.status==='action_failed'){setError(actionFailureMessage(result.error));try{await Promise.all([onChanged(),refresh()])}catch{setLoadError('Could not refresh recurring schedules; controls are disabled until refresh succeeds.')}}else if(result.status==='refresh_failed')setError('Schedule was updated, but the lists could not refresh. Check the schedule before repeating the action.')}finally{gate.current.end();setBusy(false)}}
 async function createSeries(){
  if(!gate.current.begin())return;setBusy(true);setError('');const templateId=Number(template),label=`recurring:${templateId}`;
  try{
   const result=await runWorkspaceAction(async()=>{
    const value=await submitPersistedCreation(window.localStorage,label,label,newCreationToken(),async key=>{
     const data=await mutation('/api/recurring-series',{template_job_id:templateId,interval_hours:Number(hours),max_occurrences:Number(count)},key);
     if(!validRecurringSeries([data])||(data as Series).template_job_id!==templateId)throw new UncertainMutationError('The series may have been created, but its response was invalid.');return data as Series;
    },()=>setPending(current=>[...new Set([...current,templateId])]));
    latest.current.invalidate();setSeries(current=>[value,...current.filter(item=>item.id!==value.id)]);
   },async()=>{await Promise.all([onChanged(),refresh()])});
   if(result.status==='action_failed')setError(actionFailureMessage(result.error));else if(result.status==='refresh_failed')setError('The series was created, but the lists could not refresh.');
  }finally{gate.current.end();setBusy(false)}
 }
 async function recover(templateId:number){
  if(!gate.current.begin())return;setBusy(true);setError('');const label=`recurring:${templateId}`;
  try{await withOptionalCreationLock('novelstudio.creation-recovery.v1',async()=>{
   const found=await inspectPendingCreation(window.localStorage,label,async token=>{const {response,data}=await timedRead(`/api/creation-receipts/${token}`);return {status:response.status,data}});
   if(!found)throw new Error('The pending operation changed; reload the page.');
   checkedTokens.current[templateId]=found.pending.token;
   if(found.unverifiable){setUnverified(current=>[...new Set([...current,templateId])]);setMissing(current=>current.filter(id=>id!==templateId));throw new Error('The receipt cannot be verified. Review the series before releasing this operation.')}
   if(found.resourceIds===null){setMissing(current=>[...new Set([...current,templateId])]);throw new Error('The request may still complete; cancel it before retrying.')}
   if(found.resourceIds.length){const id=found.resourceIds[0],{response,data}=await timedRead(`/api/recurring-series/${id}`);if(!response.ok||!validRecurringSeries([data])||(data as Series).id!==id||(data as Series).template_job_id!==templateId)throw new Error('The created series could not be confirmed.');const saved=data as Series;latest.current.invalidate();setSeries(current=>[saved,...current.filter(item=>item.id!==id)]);}
   clearPendingCreation(window.localStorage,label,found.pending.token);setPending(current=>current.filter(id=>id!==templateId));setMissing(current=>current.filter(id=>id!==templateId));setUnverified(current=>current.filter(id=>id!==templateId));
  })}catch(e){setError(actionFailureMessage(e))}finally{gate.current.end();setBusy(false)}
 }
 async function release(templateId:number,manual:boolean){
  if(!gate.current.begin())return;setBusy(true);setError('');const label=`recurring:${templateId}`;
  try{await withOptionalCreationLock('novelstudio.creation-recovery.v1',async()=>{const expected=checkedTokens.current[templateId];if(!expected)throw new Error('Check the request again before releasing it.');const call=(token:string,scope:string)=>mutation(`/api/creation-receipts/${token}/${manual?'resolve-unverified':'abandon'}`,{scope,...(manual?{acknowledge_manual_review:true}:{})});if(manual)await resolveUnverifiedCreation(window.localStorage,label,call,expected);else await cancelPendingCreation(window.localStorage,label,call,expected);setPending(current=>current.filter(id=>id!==templateId));setMissing(current=>current.filter(id=>id!==templateId));setUnverified(current=>current.filter(id=>id!==templateId))})}catch(e){setError(actionFailureMessage(e))}finally{gate.current.end();setBusy(false)}
 }
 const eligible=jobs.filter(job=>job.status==='scheduled'&&job.scheduled_at);
 return <section><h3>Recurring production</h3><p>Repeat a future scheduled job using its saved production settings. Approval must last beyond the final occurrence; missed intervals are skipped. Local, zero-budget providers only. Pausing or cancelling a series affects future scheduled occurrences, not jobs already running or queued.</p>
 <label htmlFor="recurring-template">Scheduled template</label><select id="recurring-template" value={template} onChange={e=>setTemplate(e.target.value)}><option value="">Select a scheduled job</option>{eligible.map(job=><option key={job.id} value={job.id}>Job #{job.id} · chapter #{job.chapter_id} · {new Date(job.scheduled_at!).toLocaleString()}</option>)}</select>
 <label htmlFor="recurring-hours">Interval in hours</label><input id="recurring-hours" type="number" min={1} max={720} value={hours} onChange={e=>setHours(numericInputAllowed(e.target)?e.target.value:'')}/><label htmlFor="recurring-count">Maximum occurrences, including the first</label><input id="recurring-count" type="number" min={2} max={100} value={count} onChange={e=>setCount(numericInputAllowed(e.target)?e.target.value:'')}/>
 <button className="secondary" disabled={busy||pending.length>0||!template||hours===''||!Number.isInteger(Number(hours))||Number(hours)<1||Number(hours)>720||count===''||!Number.isInteger(Number(count))||Number(count)<2||Number(count)>100} onClick={createSeries}>Create recurring series</button>
 {pending.map(id=>id===-1?<p role="alert" key={id}>Saved creation recovery data is unavailable. Repair browser storage before creating a series.</p>:<p role="alert" key={id}>Creation for template job #{id} may have completed. <button type="button" disabled={busy} onClick={()=>recover(id)}>Check creation status</button>{missing.includes(id)&&<> The request may still be in progress. <button type="button" disabled={busy} onClick={()=>release(id,false)}>Cancel pending operation</button></>}{unverified.includes(id)&&<> Review the series first; releasing an unverifiable operation can permit a duplicate if its record was replaced. <button type="button" disabled={busy} onClick={()=>release(id,true)}>I reviewed the series; release operation</button></>}</p>)}
 {error&&<p role="alert" className="error">{error}</p>}{loadError&&<p role="alert" className="error">{loadError}</p>}{series.map(item=><div className="row" key={item.id}><div><strong>Series #{item.id} · {item.status}</strong><p>Job #{item.template_job_id} · every {item.interval_hours} hours · up to {item.max_occurrences} occurrences · {item.occurrences.length} created</p></div><div className="actions">{['active','paused'].includes(item.status)&&<><button className="secondary" disabled={busy||!!loadError} onClick={()=>run(`/api/recurring-series/${item.id}/${item.status==='active'?'pause':'resume'}`,{expected_revision:item.revision})}>{item.status==='active'?'Pause':'Resume'}</button><button className="secondary" disabled={busy||!!loadError} onClick={()=>run(`/api/recurring-series/${item.id}/cancel`,{expected_revision:item.revision})}>Cancel series</button></>}</div></div>)}{!loaded&&!loadError&&<p>Loading recurring schedules…</p>}{loaded&&!series.length&&!loadError&&<p>No recurring series.</p>}</section>;
}
