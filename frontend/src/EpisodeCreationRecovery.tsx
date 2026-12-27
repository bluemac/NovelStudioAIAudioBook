import React,{useRef,useState} from 'react';
import {ActionGate,actionFailureMessage} from './actionResult';
import {timedRead} from './timedRead';
import {cancelPendingCreation,clearPendingCreation,inspectPendingCreation,resolveUnverifiedCreation} from './pendingCreation';
import {withOptionalCreationLock} from './creationLock';

/** Resolve a paid job creation whose response may have been lost. */
export default function EpisodeCreationRecovery({chapterId,onCleared,onChanged}:{chapterId:number;onCleared:()=>void;onChanged:()=>Promise<void>}){
 const label=`episode-job:${chapterId}`;
 const [busy,setBusy]=useState(false),[missing,setMissing]=useState(false),[unverified,setUnverified]=useState(false),[message,setMessage]=useState('');
 const gate=useRef(new ActionGate());
 const checkedToken=useRef<string|null>(null);
 async function check(){
  if(!gate.current.begin())return;setBusy(true);setMessage('');
  try{await withOptionalCreationLock('novelstudio.creation-recovery.v1',async()=>{
   const found=await inspectPendingCreation(window.localStorage,label,async token=>{const {response,data}=await timedRead(`/api/creation-receipts/${token}`);return {status:response.status,data}});
   if(!found)throw new Error('The pending operation changed. Reload the page.');
   checkedToken.current=found.pending.token;
   if(found.unverifiable){setUnverified(true);setMissing(false);throw new Error('The receipt cannot be verified. Review episode history before releasing it.')}
   if(found.resourceIds===null){setMissing(true);setUnverified(false);throw new Error('The request may still be processing. Cancel the pending operation before trying again.')}
   if(found.resourceIds.length){const {response,data}=await timedRead(`/api/jobs/${found.resourceIds[0]}`);if(!response.ok||!data||typeof data!=='object'||((data as {id?:unknown}).id!==found.resourceIds[0]||(data as {chapter_id?:unknown}).chapter_id!==chapterId))throw new Error('The created episode could not be confirmed.')}
   await onChanged();clearPendingCreation(window.localStorage,label,found.pending.token);onCleared();
  })}catch(e){setMessage(actionFailureMessage(e))}finally{gate.current.end();setBusy(false)}
 }
 async function release(manual:boolean){
  if(!gate.current.begin())return;setBusy(true);setMessage('');
  try{await withOptionalCreationLock('novelstudio.creation-recovery.v1',async()=>{if(!checkedToken.current)throw new Error('Check the request again before releasing it.');const call=async(token:string,scope:string)=>{const response=await fetch(`/api/creation-receipts/${token}/${manual?'resolve-unverified':'abandon'}`,{method:'POST',headers:{'Content-Type':'application/json'},body:JSON.stringify({scope,...(manual?{acknowledge_manual_review:true}:{})})});if(!response.ok)throw new Error('Could not release the pending operation');return response.json()};if(manual)await resolveUnverifiedCreation(window.localStorage,label,call,checkedToken.current);else await cancelPendingCreation(window.localStorage,label,call,checkedToken.current);onCleared()})}
  catch(e){setMessage(actionFailureMessage(e))}finally{gate.current.end();setBusy(false)}
 }
 return <div role="alert"><p>A paid episode request may have started. Check its status before submitting another.</p><button type="button" disabled={busy} onClick={check}>Check episode request</button>{missing&&<button type="button" disabled={busy} onClick={()=>release(false)}>Cancel pending request</button>}{unverified&&<><p>Review episode history and billing before releasing an unverifiable request; another submission may incur charges.</p><button type="button" disabled={busy} onClick={()=>release(true)}>I reviewed it; release request</button></>}{message&&<p>{message}</p>}</div>;
}
