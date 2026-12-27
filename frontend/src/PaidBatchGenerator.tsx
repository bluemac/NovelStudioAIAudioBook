import {isPaidVideoProvider} from './paidVideo';
import React,{useRef,useState} from 'react';
import {estimatePaidBatch,queuePaidBatch,type BatchChapter,type BatchQuote,type BatchAnimation} from './paidBatch';
import {actionFailureMessage} from './actionResult';
import {withOptionalCreationLock} from './creationLock';

type Options={resolution:string;render_quality:string;video_encoder:string;embed_subtitles:boolean;normalize_audio:boolean;aspect_ratio:string;max_images:number;music_volume:number;ducking_ratio:number;narrator_volume:number;scheduled_at:string;approval_expires_at:string};
const money=(micros:number)=>`$${(micros/1000000).toFixed(6)}`;
function requestOptions(options:Options):Record<string,unknown>{
 const date=(value:string)=>{if(!value)return null;const parsed=new Date(value);if(!Number.isFinite(parsed.getTime()))throw new Error('Enter a valid batch schedule and approval expiry.');return parsed.toISOString()};
 return {...options,scheduled_at:date(options.scheduled_at),approval_expires_at:date(options.approval_expires_at)};
}
export default function PaidBatchGenerator({novelId,chapters,provider,videoProvider,lipAvailable,paidEnabled,options,disabled,load,loadAnimation,submit,onQueued,onUncertain,onRefresh,onBusyChange}:{
 novelId:number;chapters:BatchChapter[];provider:string;videoProvider:string;lipAvailable:boolean;paidEnabled:boolean;options:Options;disabled:boolean;
 load:(id:number,animation?:BatchAnimation)=>Promise<unknown>;loadAnimation:(chapter:BatchChapter,request:BatchAnimation)=>Promise<unknown>;submit:(id:number,body:Record<string,unknown>,key:string)=>Promise<unknown>;
 onQueued:(id:number)=>void;onUncertain:(id:number)=>void;onRefresh:()=>Promise<void>;onBusyChange:(busy:boolean)=>void;
}){
 const [mode,setMode]=useState<'economy'|'cinematic'|'full'>('economy'),[seconds,setSeconds]=useState('30'),[budget,setBudget]=useState('0'),[lipSync,setLipSync]=useState(false);
 const fingerprint=JSON.stringify({chapters:chapters.map(c=>[c.id,c.plan_revision]),provider,videoProvider,lipAvailable,options,mode,seconds,budget,lipSync});
 const current=useRef(fingerprint);current.current=fingerprint;const gate=useRef(false);
 const [quote,setQuote]=useState<{data:BatchQuote;fingerprint:string;options:Record<string,unknown>}|null>(null);
 const [busy,setBusy]=useState(false),[message,setMessage]=useState(''),[progress,setProgress]=useState<{done:number;total:number}|null>(null);
 const animationValid=mode==='economy'||(isPaidVideoProvider(videoProvider)&&options.resolution!=='preview'&&seconds.trim()!==''&&Number.isFinite(Number(seconds))&&Number(seconds)>=6&&Number(seconds)<=3600&&budget.trim()!==''&&Number.isFinite(Number(budget))&&Number(budget)>0&&Number(budget)<=1000000&&Number.isSafeInteger(Math.round(Number(budget)*1000000))&&Math.round(Number(budget)*1000000)>0);
 async function review(){
  if(gate.current||disabled||!chapters.length||!animationValid)return;gate.current=true;setBusy(true);onBusyChange(true);setMessage('');setQuote(null);
  try{const snapshot={...requestOptions(options),lip_sync:mode!=='economy'&&lipAvailable&&lipSync,lip_sync_authorized:mode!=='economy'&&lipAvailable&&lipSync};const animation:BatchAnimation|undefined=mode==='economy'?undefined:{mode,seconds:Number(seconds),budgetMicros:Math.round(Number(budget)*1000000)};
   const result=await estimatePaidBatch(chapters,provider,window.localStorage,load,options.max_images,animation,loadAnimation);
   if(current.current!==fingerprint)throw new Error('Selection or settings changed; review the batch again.');
   setQuote({data:result,fingerprint,options:snapshot});
  }catch(e){setMessage(actionFailureMessage(e))}finally{gate.current=false;setBusy(false);onBusyChange(false)}
 }
 async function queue(){
  if(gate.current||disabled||!quote||quote.fingerprint!==current.current)return;
  if(quote.data.items.some(item=>item.estimate.paid_required)&&!paidEnabled){setMessage('Paid generation is disabled in backend configuration.');return}
  if(!window.confirm(`Queue ${quote.data.items.length} episodes with a combined estimate of ${money(quote.data.total)}? Jobs are submitted one at a time, and provider charges may differ.`))return;
  gate.current=true;setBusy(true);onBusyChange(true);setMessage('');let queued=0;setProgress({done:0,total:quote.data.items.length});
  try{await withOptionalCreationLock(`novelstudio.paid-batch:${novelId}`,()=>queuePaidBatch(quote.data,window.localStorage,quote.options,submit,id=>{queued++;setProgress({done:queued,total:quote.data.items.length});onQueued(id)},onUncertain));setMessage(`${queued} episodes queued.`);setQuote(null)}
  catch(e){setMessage(`${queued} episodes queued; batch stopped. ${actionFailureMessage(e)} Open the affected chapter to review any pending request before retrying.`);setQuote(null)}
  finally{try{await onRefresh()}catch{setMessage(previous=>`${previous} The workspace could not refresh; check episode history before retrying.`)}setProgress(null);gate.current=false;setBusy(false);onBusyChange(false)}
 }
 const currentQuote=quote?.fingerprint===fingerprint?quote:null;
 return <section><h4>Paid batch review</h4><p>Estimates use saved plans. Episodes are queued one at a time; if one fails or is uncertain, remaining episodes are not submitted. Cancel queued jobs individually if needed. Check episode history before retrying. Provider invoices may exceed estimates.</p>
  {!paidEnabled&&<p role="status">Paid generation is disabled in backend configuration.</p>}
  {(isPaidVideoProvider(videoProvider)||mode!=='economy')&&<><label htmlFor="paid-batch-animation">ANIMATION PER EPISODE</label><select id="paid-batch-animation" disabled={busy||disabled} value={mode} onChange={e=>{setMode(e.target.value as typeof mode);setLipSync(false)}}><option value="economy">Economy</option><option value="cinematic" disabled={!isPaidVideoProvider(videoProvider)}>Cinematic</option><option value="full" disabled={!isPaidVideoProvider(videoProvider)}>Full Animation</option></select>{mode!=='economy'&&<><label htmlFor="paid-batch-seconds">MAXIMUM ANIMATED SECONDS PER EPISODE</label><input id="paid-batch-seconds" type="number" min="6" max="3600" step="0.1" disabled={busy||disabled} value={seconds} onChange={e=>setSeconds(e.target.value)}/><label htmlFor="paid-batch-video-budget">ANIMATION RESERVATION PER EPISODE (USD)</label><input id="paid-batch-video-budget" type="number" min="0" max="1000000" step="0.000001" disabled={busy||disabled} value={budget} onChange={e=>setBudget(e.target.value)}/><p>Paid clips use configured prices; Full mode may use multiple clips. Later clips use near-end frames, but motion may jump. Longer speech holds the last frame.</p>{lipAvailable&&<><label className="effect-toggle"><input type="checkbox" disabled={busy||disabled} checked={lipSync} onChange={e=>setLipSync(e.target.checked)}/> Enable local lip sync. I am authorized to use these synthetic voices and visual assets.</label><p>Only eligible single-dialogue scenes with one complete clip are synchronized. The local service must be trusted not to forward requests to a paid provider.</p></>}</>}</>}
  {!animationValid&&<p role="alert">For paid animation, select a final resolution and enter positive animation limits.</p>}
  <button type="button" className="secondary" disabled={busy||disabled||!animationValid||!chapters.length||chapters.length>20} onClick={review}>Review selected episode costs</button>
  {progress&&<p role="status">Queued {progress.done} of {progress.total} approved episodes.</p>}
  {currentQuote&&<><p>Combined estimate: {money(currentQuote.data.total)}{currentQuote.data.limit!==null?` · monthly reservations ${money(currentQuote.data.reserved)} / ${money(currentQuote.data.limit)}`:''}.</p><ul>{currentQuote.data.items.map(item=><li key={item.chapter.id}>{item.chapter.title}: {money(item.estimate.estimated_paid_total_micros)}{item.animation?` · animation ${money(item.animation.estimate.estimated_cost_micros)}`:''} · saved revision {item.chapter.plan_revision}{item.animation&&<ul>{item.animation.estimate.allocations.map(allocation=><li key={allocation.scene_index}>Scene {allocation.scene_index+1}: {allocation.allocated_seconds.toFixed(1)} seconds in {allocation.clips.length} {allocation.clips.length===1?'clip':'clips'} · priority {allocation.priority}{allocation.partial?' · partial':''}</li>)}</ul>}</li>)}</ul><p>Settings: {options.resolution}, {options.aspect_ratio}, {options.render_quality}; maximum {options.max_images} image attempts per episode.</p>{currentQuote.data.items.some(item=>item.animation&&!item.animation.estimate.generation_available)&&<p role="alert">Animation is not enabled or configured; check the backend before queueing.</p>}<button type="button" disabled={busy||disabled||(!paidEnabled&&currentQuote.data.items.some(item=>item.estimate.paid_required))||currentQuote.data.items.some(item=>item.animation&&!item.animation.estimate.generation_available)} onClick={queue}>Confirm and queue {currentQuote.data.items.length} episodes</button></>}
  {message&&<p role="status">{message}</p>}
 </section>;
}
