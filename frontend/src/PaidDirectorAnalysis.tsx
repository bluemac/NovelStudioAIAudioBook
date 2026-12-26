import React,{useEffect,useState} from 'react';
import {recoveryTokenFromEvent,removeOwnedRecovery} from './paidTabRecovery';
import {timedRead} from './timedRead';
import {withOptionalCreationLock} from './creationLock';

type Quote={estimate_token:string;estimated_micros:number;monthly_limit_micros:number;monthly_reserved_micros:number;request_count:number;plan_revision:number};
type Attempt={token:string;chapter_id:number;status:string;estimate_micros:number;plan_revision:number};
const safe=(v:unknown):v is number=>typeof v==='number'&&Number.isSafeInteger(v)&&v>=0;
const money=(v:number)=>`$${(v/1000000).toFixed(6)}`;
function validQuote(v:unknown,revision:number):v is Quote {if(!v||typeof v!=='object')return false;const x=v as Record<string,unknown>;return typeof x.estimate_token==='string'&&/^[0-9a-f]{64}$/.test(x.estimate_token)&&x.plan_revision===revision&&safe(x.estimated_micros)&&x.estimated_micros>0&&safe(x.request_count)&&x.request_count>0&&safe(x.monthly_limit_micros)&&x.monthly_limit_micros>0&&safe(x.monthly_reserved_micros)}
function validAttempt(v:unknown,key:string,chapterId:number):v is Attempt {if(!v||typeof v!=='object')return false;const x=v as Record<string,unknown>;return x.token===key&&x.chapter_id===chapterId&&['intent','completed','uncertain'].includes(String(x.status))&&safe(x.estimate_micros)&&safe(x.plan_revision)}
export default function PaidDirectorAnalysis({chapterId,revision,mode,disabled,paidEnabled,provider='runpod'}:{chapterId:number;revision:number;mode:'preserve'|'abridged';disabled:boolean;paidEnabled:boolean;provider?:string}) {
 const storageKey=`novelstudio-paid-analysis:${chapterId}`;
 const [token,setToken]=useState(()=>{try{return localStorage.getItem(storageKey)||''}catch{return ''}});
 const [quote,setQuote]=useState<Quote|null>(null),[attempt,setAttempt]=useState<Attempt|null>(null),[recent,setRecent]=useState<Attempt[]>([]),[busy,setBusy]=useState(false),[error,setError]=useState('');
 useEffect(()=>{const onStorage=(event:StorageEvent)=>{const incoming=recoveryTokenFromEvent(storageKey,event,localStorage);if(incoming){setToken(current=>current||incoming);setQuote(null)}};window.addEventListener('storage',onStorage);try{onStorage({key:storageKey,newValue:localStorage.getItem(storageKey)} as StorageEvent)}catch{}return ()=>window.removeEventListener('storage',onStorage)},[storageKey]);
 async function estimate(){setBusy(true);setError('');setQuote(null);try{const {response,data}=await timedRead(`/api/chapters/${chapterId}/paid-analysis/estimate?mode=${mode}`);if(!response.ok||!validQuote(data,revision))throw new Error('Could not estimate this analysis. Check the Director settings, budget, and the saved plan revision.');setQuote(data)}catch(e){setError(e instanceof Error?e.message:'Could not estimate analysis.')}finally{setBusy(false)}}
 async function recover(){if(!token)return;setBusy(true);setError('');try{const {response,data}=await timedRead(`/api/paid-analyses/${encodeURIComponent(token)}`);if(!response.ok||!validAttempt(data,token,chapterId))throw new Error('The request is not yet visible. Check again and inspect provider billing before starting another.');setAttempt(data)}catch(e){setError(e instanceof Error?e.message:'Could not check the request.')}finally{setBusy(false)}}
 async function history(){setBusy(true);setError('');try{const {response,data}=await timedRead(`/api/chapters/${chapterId}/paid-analysis`);if(!response.ok||!Array.isArray(data)||!data.every(x=>typeof x?.token==='string'&&/^[0-9a-f-]{36}$/.test(x.token)&&validAttempt(x,x.token,chapterId)))throw new Error('Could not load analysis history.');setRecent(data)}catch(e){setError(e instanceof Error?e.message:'Could not load history.')}finally{setBusy(false)}}
 function useRecent(item:Attempt){try{if(localStorage.getItem(storageKey))throw new Error('An existing request needs review.');localStorage.setItem(storageKey,item.token);if(localStorage.getItem(storageKey)!==item.token)throw new Error('Browser storage is unavailable.');setToken(item.token);setAttempt(item);setRecent([])}catch(e){setError(e instanceof Error?e.message:'Could not retain recovery record.')}}
 async function generate(){
  if(!quote||token||disabled||!paidEnabled)return;
  if(!window.confirm(`Start paid analysis estimated at ${money(quote.estimated_micros)} across ${quote.request_count} requests? Provider charges may differ.`))return;
  setBusy(true);setError('');try{
   await withOptionalCreationLock(`novelstudio.paid-analysis:${chapterId}`,async()=>{
    let key:string;
    try{const existing=localStorage.getItem(storageKey);if(existing){setToken(existing);throw new Error('An existing analysis request needs review.')}key=crypto.randomUUID();localStorage.setItem(storageKey,key);if(localStorage.getItem(storageKey)!==key)throw new Error('storage');setToken(key)}catch(e){if(e instanceof Error&&e.message.startsWith('An existing'))throw e;throw new Error('Browser storage is unavailable; analysis is disabled because recovery would be unsafe.')}
    const response=await fetch(`/api/chapters/${chapterId}/paid-analysis`,{method:'POST',headers:{'Content-Type':'application/json','Idempotency-Key':key},body:JSON.stringify({estimate_token:quote.estimate_token,expected_revision:revision,mode,max_cost:(quote.estimated_micros/1000000).toFixed(6),paid_confirmed:true})});
    const data:unknown=await response.json().catch(()=>null);
    const activeMessage='Another analysis request for this chapter may still be running. Check its history and provider status before starting another.';
    if(response.status===409&&data&&typeof data==='object'&&'detail' in data&&data.detail===activeMessage){
     if(localStorage.getItem(storageKey)===key){localStorage.removeItem(storageKey);if(localStorage.getItem(storageKey)===null)setToken('')}
     throw new Error(activeMessage);
    }
    if(!response.ok||!validAttempt(data,key,chapterId))throw new Error('The request may have been submitted. Check its status and the saved plan before starting another.');setAttempt(data);
   });
  }catch(e){setError(e instanceof Error?e.message:'The request may have been submitted.')}finally{setBusy(false)}
 }
 function dismiss(){if(!window.confirm('Have you checked the saved plan, provider and billing? Dismissing allows a new paid analysis.'))return;try{removeOwnedRecovery(localStorage,storageKey,token);setToken('');setAttempt(null);setQuote(null);setError('')}catch(e){setError(e instanceof Error?e.message:'Could not clear the recovery record.')}}
 return <section><p>{provider==='openai'?'OpenAI':provider==='anthropic'?'Anthropic':'RunPod'} analysis is paid and model output requires review. Token and infrastructure estimates may differ from provider charges. After checking an interrupted request and approving a new attempt, validated completed batches from the same plan can be reused; the estimate still reserves the full amount. If a request remains in progress after interruption, check the provider and saved plan, then review its exposure in Settings after 24 hours to permit another attempt.</p>{!paidEnabled&&<p role="status">Paid generation is disabled in backend configuration.</p>}
 {!token&&<><button type="button" className="secondary" disabled={busy||disabled} onClick={estimate}>Review analysis cost</button><button type="button" className="secondary" disabled={busy} onClick={history}>Find recent analysis requests</button>{recent.map(item=><p key={item.token}>{item.status} · {money(item.estimate_micros)} <button type="button" className="secondary" onClick={()=>useRecent(item)}>Open request</button></p>)}{quote&&<><p>{quote.request_count} requests, estimated {money(quote.estimated_micros)}; monthly reservations {money(quote.monthly_reserved_micros)} / {money(quote.monthly_limit_micros)}.</p><button type="button" disabled={busy||disabled||!paidEnabled} onClick={generate}>Approve and analyze</button></>}</>}
 {token&&<><p role="status">{attempt?.status==='completed'?'Analysis completed. Reload the saved plan below to review it.':attempt?.status==='uncertain'?'The outcome is uncertain and may be billed; check the saved plan.':'Request in progress or awaiting recovery.'}</p><button type="button" className="secondary" disabled={busy} onClick={recover}>Check request status</button><button type="button" className="secondary" disabled={busy} onClick={dismiss}>Dismiss recovery record</button></>}{error&&<p className="error" role="alert">{error}</p>}</section>;
}
