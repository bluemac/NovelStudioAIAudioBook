import React,{useRef,useState} from 'react';
import {estimatePaidBatch,queuePaidBatch,type BatchChapter,type BatchQuote} from './paidBatch';
import {actionFailureMessage} from './actionResult';
import {withOptionalCreationLock} from './creationLock';

type Options={resolution:string;render_quality:string;video_encoder:string;embed_subtitles:boolean;normalize_audio:boolean;aspect_ratio:string;max_images:number;music_volume:number;ducking_ratio:number;narrator_volume:number;scheduled_at:string;approval_expires_at:string};
const money=(micros:number)=>`$${(micros/1000000).toFixed(6)}`;
function requestOptions(options:Options):Record<string,unknown>{
 const date=(value:string)=>{if(!value)return null;const parsed=new Date(value);if(!Number.isFinite(parsed.getTime()))throw new Error('Enter a valid batch schedule and approval expiry.');return parsed.toISOString()};
 return {...options,scheduled_at:date(options.scheduled_at),approval_expires_at:date(options.approval_expires_at)};
}
export default function PaidBatchGenerator({novelId,chapters,provider,paidEnabled,options,disabled,load,submit,onQueued,onUncertain,onRefresh,onBusyChange}:{
 novelId:number;chapters:BatchChapter[];provider:string;paidEnabled:boolean;options:Options;disabled:boolean;
 load:(id:number)=>Promise<unknown>;submit:(id:number,body:Record<string,unknown>,key:string)=>Promise<unknown>;
 onQueued:(id:number)=>void;onUncertain:(id:number)=>void;onRefresh:()=>Promise<void>;onBusyChange:(busy:boolean)=>void;
}){
 const fingerprint=JSON.stringify({chapters:chapters.map(c=>[c.id,c.plan_revision]),provider,options});
 const current=useRef(fingerprint);current.current=fingerprint;const gate=useRef(false);
 const [quote,setQuote]=useState<{data:BatchQuote;fingerprint:string;options:Record<string,unknown>}|null>(null);
 const [busy,setBusy]=useState(false),[message,setMessage]=useState('');
 async function review(){
  if(gate.current||disabled||!chapters.length)return;gate.current=true;setBusy(true);onBusyChange(true);setMessage('');setQuote(null);
  try{const snapshot=requestOptions(options);const result=await estimatePaidBatch(chapters,provider,window.localStorage,load,options.max_images);
   if(current.current!==fingerprint)throw new Error('Selection or settings changed; review the batch again.');
   setQuote({data:result,fingerprint,options:snapshot});
  }catch(e){setMessage(actionFailureMessage(e))}finally{gate.current=false;setBusy(false);onBusyChange(false)}
 }
 async function queue(){
  if(gate.current||disabled||!quote||quote.fingerprint!==current.current)return;
  if(quote.data.items.some(item=>item.estimate.paid_required)&&!paidEnabled){setMessage('Paid generation is disabled in backend configuration.');return}
  if(!window.confirm(`Queue ${quote.data.items.length} episodes with a combined estimate of ${money(quote.data.total)}? Jobs are submitted one at a time, and provider charges may differ.`))return;
  gate.current=true;setBusy(true);onBusyChange(true);setMessage('');let queued=0;
  try{await withOptionalCreationLock(`novelstudio.paid-batch:${novelId}`,()=>queuePaidBatch(quote.data,window.localStorage,quote.options,submit,id=>{queued++;onQueued(id)},onUncertain));setMessage(`${queued} episodes queued.`);setQuote(null)}
  catch(e){setMessage(`${queued} episodes queued; batch stopped. ${actionFailureMessage(e)} Open the affected chapter to review any pending request before retrying.`);setQuote(null)}
  finally{try{await onRefresh()}catch{setMessage(previous=>`${previous} The workspace could not refresh; check episode history before retrying.`)}gate.current=false;setBusy(false);onBusyChange(false)}
 }
 const currentQuote=quote?.fingerprint===fingerprint?quote:null;
 return <section><h4>Paid batch review</h4><p>Estimates use saved plans and Economy animation. Episodes are queued one at a time; if one fails or is uncertain, remaining episodes are not submitted. Cancel queued jobs individually if needed. Check episode history before retrying. Provider invoices may exceed estimates.</p>
  {!paidEnabled&&<p role="status">Paid generation is disabled in backend configuration.</p>}
  <button type="button" className="secondary" disabled={busy||disabled||!chapters.length||chapters.length>20} onClick={review}>Review selected episode costs</button>
  {currentQuote&&<><p>Combined estimate: {money(currentQuote.data.total)}{currentQuote.data.limit!==null?` · monthly reservations ${money(currentQuote.data.reserved)} / ${money(currentQuote.data.limit)}`:''}.</p><ul>{currentQuote.data.items.map(item=><li key={item.chapter.id}>{item.chapter.title}: {money(item.estimate.estimated_paid_total_micros)} · saved revision {item.chapter.plan_revision}</li>)}</ul><p>Settings: {options.resolution}, {options.aspect_ratio}, {options.render_quality}; maximum {options.max_images} image attempts per episode.</p><button type="button" disabled={busy||disabled||(!paidEnabled&&currentQuote.data.items.some(item=>item.estimate.paid_required))} onClick={queue}>Confirm and queue {currentQuote.data.items.length} episodes</button></>}
  {message&&<p role="status">{message}</p>}
 </section>;
}
