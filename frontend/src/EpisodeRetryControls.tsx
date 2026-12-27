import React,{useEffect,useRef,useState} from 'react';
import {ActionGate,actionFailureMessage} from './actionResult';
import {timedRead} from './timedRead';
import {beginPendingCreation,cancelPendingCreation,clearPendingCreation,inspectPendingCreation,newCreationToken,readPendingCreations,resolveUnverifiedCreation,watchPendingCreations} from './pendingCreation';
import {withOptionalCreationLock} from './creationLock';

/** A retry remains pending until its durable receipt and job are checked. */
export default function EpisodeRetryControls({jobId,chapterId,retryable,disabled,maxImages,limitValid=true,onChanged}:{jobId:number;chapterId:number;retryable:boolean;disabled:boolean;maxImages:number;limitValid?:boolean;onChanged:()=>Promise<void>}){
 const label=`episode-retry:${jobId}`;
 const [state,setState]=useState<'pending'|'clear'|'storage-error'>(()=>{try{return readPendingCreations(window.localStorage)[label]?'pending':'clear'}catch{return 'storage-error'}});
 const [busy,setBusy]=useState(false),[missing,setMissing]=useState(false),[unverified,setUnverified]=useState(false),[message,setMessage]=useState('');
 const gate=useRef(new ActionGate());
 const checkedToken=useRef<string|null>(null);
 useEffect(()=>{
  const refresh=()=>{setMissing(false);setUnverified(false);try{setState(readPendingCreations(window.localStorage)[label]?'pending':'clear')}catch{setState('storage-error')}};
  refresh();return watchPendingCreations(window,refresh);
 },[label]);
 async function post(url:string,body:object,key?:string){
  const response=await fetch(url,{method:'POST',headers:{'Content-Type':'application/json',...(key?{'Idempotency-Key':key}:{})},body:JSON.stringify(body)});
  let data:unknown;try{data=await response.json()}catch{throw new Error('The response was unreadable. Check the operation status before retrying.')}
  if(!response.ok){const detail=data&&typeof data==='object'&&'detail' in data?(data as {detail:unknown}).detail:null;throw new Error(typeof detail==='string'?detail:'The operation could not be confirmed.')}
  return data;
 }
 async function start(limit:boolean){
  if((limit&&!limitValid)||!gate.current.begin())return;setBusy(true);setMessage('');
  try{await withOptionalCreationLock('novelstudio.creation-recovery.v1',async()=>{
   const token=newCreationToken();beginPendingCreation(window.localStorage,label,label,token);setState('pending');
   const result=await post(`/api/jobs/${jobId}/retry`,limit?{max_images:maxImages}:{},token);
   if(!result||typeof result!=='object'||(result as {id?:unknown}).id!==jobId||(result as {chapter_id?:unknown}).chapter_id!==chapterId)throw new Error('The retry response was invalid. Check the operation status.');
   setMessage('Retry submitted. Check its status to finish recovery.');
   try{await onChanged()}catch{setMessage('Retry submitted, but the job list could not refresh. Check its status.')}
  })}catch(e){setMessage(actionFailureMessage(e))}finally{gate.current.end();setBusy(false)}
 }
 async function check(){
  if(!gate.current.begin())return;setBusy(true);setMessage('');
  try{await withOptionalCreationLock('novelstudio.creation-recovery.v1',async()=>{
   const found=await inspectPendingCreation(window.localStorage,label,async token=>{const {response,data}=await timedRead(`/api/creation-receipts/${token}`);return {status:response.status,data}});
   if(!found)throw new Error('The pending retry changed. Reload the page.');
   checkedToken.current=found.pending.token;
   if(found.unverifiable){setUnverified(true);setMissing(false);throw new Error('The retry receipt cannot be verified. Review the job history before releasing it.')}
   if(found.resourceIds===null){setMissing(true);setUnverified(false);throw new Error('The retry may still be processing. Cancel the pending operation before starting another.')}
   if(found.resourceIds.length){
    if(found.resourceIds[0]!==jobId)throw new Error('The retry receipt does not match this job.');
    const {response,data}=await timedRead(`/api/jobs/${jobId}`);
    if(!response.ok||!data||typeof data!=='object'||(data as {id?:unknown}).id!==jobId||(data as {chapter_id?:unknown}).chapter_id!==chapterId||typeof (data as {status?:unknown}).status!=='string')throw new Error('The retried job could not be confirmed.');
   }
   await onChanged();clearPendingCreation(window.localStorage,label,found.pending.token);setState('clear');setMissing(false);setUnverified(false);setMessage('Retry status checked.');
  })}catch(e){setMessage(actionFailureMessage(e))}finally{gate.current.end();setBusy(false)}
 }
 async function release(manual:boolean){
  if(!gate.current.begin())return;setBusy(true);setMessage('');
  try{await withOptionalCreationLock('novelstudio.creation-recovery.v1',async()=>{if(!checkedToken.current)throw new Error('Check the retry again before releasing it.');const call=(token:string,scope:string)=>post(`/api/creation-receipts/${token}/${manual?'resolve-unverified':'abandon'}`,{scope,...(manual?{acknowledge_manual_review:true}:{})});if(manual)await resolveUnverifiedCreation(window.localStorage,label,call,checkedToken.current);else await cancelPendingCreation(window.localStorage,label,call,checkedToken.current);setState('clear');setMissing(false);setUnverified(false);setMessage('Pending retry released.')})}
  catch(e){setMessage(actionFailureMessage(e))}finally{gate.current.end();setBusy(false)}
 }
 if(!retryable&&state==='clear')return null;
 return <div className="actions">
  {state==='clear'&&retryable&&<><button type="button" disabled={busy||disabled} onClick={()=>start(false)}>Retry with existing limit</button><button type="button" className="secondary" disabled={busy||disabled||!limitValid} onClick={()=>start(true)}>Approve image attempt limit &amp; retry</button></>}
  {state==='storage-error'&&<p role="alert">Retry recovery storage is unavailable. Reload or repair browser storage before retrying.</p>}
  {state==='pending'&&<p role="alert">This retry may have started. <button type="button" disabled={busy} onClick={check}>Check retry status</button>{missing&&<> <button type="button" disabled={busy} onClick={()=>release(false)}>Cancel pending retry</button></>}{unverified&&<> Review the job history first; releasing an unverifiable retry could permit duplicate work. <button type="button" disabled={busy} onClick={()=>release(true)}>I reviewed the job; release retry</button></>}</p>}
  {message&&<p role="status">{message}</p>}
 </div>;
}
