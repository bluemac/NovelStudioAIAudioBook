import React,{useState} from 'react';
import {timedRead} from './timedRead';
import {withOptionalCreationLock} from './creationLock';

type Quote={estimate_token:string;estimate_micros:number;monthly_limit_micros:number;monthly_reserved_micros:number};
type Attempt={token:string;character_id:number;status:string;estimate_micros:number;remote_id?:string|null;created_at?:string};
const safe=(value:unknown):value is number=>typeof value==='number'&&Number.isSafeInteger(value)&&value>=0;
const money=(micros:number)=>`$${(micros/1000000).toFixed(6)}`;
function quoteValid(value:unknown):value is Quote {
 if(!value||typeof value!=='object')return false;const x=value as Record<string,unknown>;
 return typeof x.estimate_token==='string'&&/^[0-9a-f]{64}$/.test(x.estimate_token)&&safe(x.estimate_micros)&&x.estimate_micros>0&&safe(x.monthly_limit_micros)&&x.monthly_limit_micros>0&&safe(x.monthly_reserved_micros);
}
function attemptValid(value:unknown,token:string,characterId:number):value is Attempt {
 if(!value||typeof value!=='object')return false;const x=value as Record<string,unknown>;
 return x.token===token&&x.character_id===characterId&&['intent','completed','uncertain'].includes(String(x.status))&&safe(x.estimate_micros)&&(x.remote_id===undefined||x.remote_id===null||(typeof x.remote_id==='string'&&/^[A-Za-z0-9_-]{1,128}$/.test(x.remote_id)))&&(x.created_at===undefined||(typeof x.created_at==='string'&&Number.isFinite(Date.parse(x.created_at))));
}
export default function PaidVoicePreview({characterId,provider}:{characterId:number;provider:string}) {
 const storageKey=`novelstudio-paid-voice-preview:${characterId}`;
 const [token,setToken]=useState(()=>{try{return localStorage.getItem(storageKey)||''}catch{return ''}});
 const [quote,setQuote]=useState<Quote|null>(null),[attempt,setAttempt]=useState<Attempt|null>(null),[recent,setRecent]=useState<Attempt[]>([]),[error,setError]=useState(''),[busy,setBusy]=useState(false),[emotion,setEmotion]=useState('neutral');
 async function estimate(){setBusy(true);setError('');setQuote(null);try{const {response,data}=await timedRead(`/api/characters/${characterId}/paid-voice-preview/estimate?emotion=${encodeURIComponent(emotion)}`);if(!response.ok||!quoteValid(data))throw new Error('Could not estimate this preview. Check backend voice settings and budget.');setQuote(data)}catch(e){setError(e instanceof Error?e.message:'Could not estimate the preview.')}finally{setBusy(false)}}
 async function recover(){if(!token)return;setBusy(true);setError('');try{const {response,data}=await timedRead(`/api/paid-voice-previews/${encodeURIComponent(token)}`);if(!response.ok||!attemptValid(data,token,characterId))throw new Error('The request is not yet visible. Check again and inspect provider billing before starting another.');setAttempt(data)}catch(e){setError(e instanceof Error?e.message:'Could not check the request.')}finally{setBusy(false)}}
 async function findRecent(){setBusy(true);setError('');try{const {response,data}=await timedRead(`/api/characters/${characterId}/paid-voice-previews`);if(!response.ok||!Array.isArray(data)||!data.every(x=>typeof x?.token==='string'&&/^[0-9a-f-]{36}$/.test(x.token)&&attemptValid(x,x.token,characterId)))throw new Error('Could not load preview history.');setRecent(data)}catch(e){setError(e instanceof Error?e.message:'Could not load preview history.')}finally{setBusy(false)}}
 function useRecent(item:Attempt){try{if(localStorage.getItem(storageKey))throw new Error('An existing recovery record needs review.');localStorage.setItem(storageKey,item.token);if(localStorage.getItem(storageKey)!==item.token)throw new Error('Browser storage is unavailable.');setToken(item.token);setAttempt(item);setRecent([])}catch(e){setError(e instanceof Error?e.message:'Could not retain recovery record.')}}
 async function generate(){
  if(!quote||token)return;
  if(!window.confirm(`Generate a paid voice preview estimated at ${money(quote.estimate_micros)}? Provider charges may differ.`))return;
  setBusy(true);setError('');try{
   await withOptionalCreationLock(`novelstudio.paid-voice:${characterId}`,async()=>{
   let key:string;
   try{const existing=localStorage.getItem(storageKey);if(existing){setToken(existing);throw new Error('An existing preview request needs review before another can start.')}key=crypto.randomUUID();localStorage.setItem(storageKey,key);if(localStorage.getItem(storageKey)!==key)throw new Error('storage');setToken(key)}catch(e){if(e instanceof Error&&e.message.startsWith('An existing'))throw e;throw new Error('Browser storage is unavailable; preview creation is disabled because recovery would be unsafe.')}
   const response=await fetch(`/api/characters/${characterId}/paid-voice-preview`,{method:'POST',headers:{'Content-Type':'application/json','Idempotency-Key':key},body:JSON.stringify({estimate_token:quote.estimate_token,max_cost:(quote.estimate_micros/1000000).toFixed(6),paid_confirmed:true,emotion})});
   const data:unknown=await response.json().catch(()=>null);
   const activeMessage='Another preview request for this character may still be running. Check its history and provider status before starting another.';
   if(response.status===409&&data&&typeof data==='object'&&'detail' in data&&data.detail===activeMessage){if(localStorage.getItem(storageKey)===key){localStorage.removeItem(storageKey);if(localStorage.getItem(storageKey)===null)setToken('')}throw new Error(activeMessage)}
   if(!response.ok||!attemptValid(data,key,characterId))throw new Error('The request may have been submitted. Check its status before starting another.');setAttempt(data);
   });
  }catch(e){setError(e instanceof Error?e.message:'The request may have been submitted. Check its status before starting another.')}finally{setBusy(false)}
 }
 function dismiss(){if(!window.confirm('Have you checked the provider and billing for this request? Dismissing it allows a new paid request.'))return;try{localStorage.removeItem(storageKey);if(localStorage.getItem(storageKey)!==null)throw new Error('storage');setToken('');setAttempt(null);setQuote(null);setError('')}catch{setError('Could not clear the recovery record in browser storage.')}}
 return <section><h4>Generate a voice preview</h4><p className="hint">Requires an explicitly enabled paid provider. Estimates are not confirmed charges; provider bills may differ. If a preview remains in progress after interruption, check the provider, then review its exposure in Settings after 24 hours to permit another attempt.</p>
  {!token&&provider==='runpod_voice'&&<><label htmlFor={`paid-preview-emotion-${characterId}`}>PREVIEW DELIVERY</label><select id={`paid-preview-emotion-${characterId}`} disabled={busy} value={emotion} onChange={e=>{setEmotion(e.target.value);setQuote(null)}}>{['neutral','anger','fear','sadness','excitement','surprise'].map(value=><option key={value}>{value}</option>)}</select></>}
  {!token&&<><button type="button" className="secondary" disabled={busy} onClick={estimate}>Review preview cost</button><button type="button" className="secondary" disabled={busy} onClick={findRecent}>Find recent preview requests</button>{recent.map(item=><p key={item.token}>{item.status} · {money(item.estimate_micros)}{item.created_at?` · ${new Date(item.created_at).toLocaleString()}`:""} <button type="button" className="secondary" onClick={()=>useRecent(item)}>Open request</button></p>)}{quote&&<><p>Estimated: {money(quote.estimate_micros)}. Monthly reservations: {money(quote.monthly_reserved_micros)} / {money(quote.monthly_limit_micros)}.</p><button type="button" disabled={busy} onClick={generate}>Generate paid preview</button></>}</>}
  {token&&<><p role="status">{attempt?.status==='completed'?'Preview ready.':attempt?.status==='uncertain'?'The outcome is uncertain and may be billed.':'Request in progress or awaiting recovery.'}</p>{attempt?.created_at&&<p>Requested {new Date(attempt.created_at).toLocaleString()}.</p>}{attempt?.remote_id&&<p>Provider request ID: {attempt.remote_id}</p>}<button type="button" className="secondary" disabled={busy} onClick={recover}>Check request status</button>{attempt?.status==='completed'&&<audio controls preload="none" src={`/api/paid-voice-previews/${encodeURIComponent(token)}/audio`}/>}<button type="button" className="secondary" disabled={busy} onClick={dismiss}>Dismiss recovery record</button></>}
  {error&&<p className="error" role="alert">{error}</p>}
 </section>;
}
