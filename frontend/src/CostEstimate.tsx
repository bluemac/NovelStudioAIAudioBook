import React,{useState} from 'react';
import {timedRead} from './timedRead';
import {Estimate,validCostEstimate} from './costEstimateData';
const names:Record<string,string>={language_model:'Language model',voice:'Voice',image:'Image',video:'Video',sound:'Sound'};
export default function CostEstimate({chapterId,revision,dirty}:{chapterId:number;revision:number;dirty:boolean}){
 const [result,setResult]=useState<Estimate|null>(null),[busy,setBusy]=useState(false),[error,setError]=useState('');
 const [tokens,setTokens]=useState(''),[video,setVideo]=useState(''),[sound,setSound]=useState(''),[bad,setBad]=useState<Set<string>>(new Set());
 const valid=(value:string,max:number,integer=false)=>value===''||(Number.isFinite(Number(value))&&Number(value)>=0&&Number(value)<=max&&(!integer||Number.isSafeInteger(Number(value))));
 const validInputs=bad.size===0&&valid(tokens,10000000,true)&&valid(video,3600)&&valid(sound,3600);
 function change(key:string,input:HTMLInputElement,setValue:(value:string)=>void){const invalid=Boolean(input.validity?.badInput),value=input.value;setBad(current=>{const next=new Set(current);if(invalid)next.add(key);else next.delete(key);return next});setValue(value);setResult(null)}
 async function load(){if(!validInputs||dirty||busy)return;setBusy(true);setError('');setResult(null);try{
  const params=new URLSearchParams();if(tokens)params.set('llm_tokens',tokens);if(video)params.set('video_seconds',video);if(sound)params.set('sound_seconds',sound);
  const {response,data}=await timedRead(`/api/chapters/${chapterId}/estimate${params.size?'?'+params.toString():''}`);
  if(!response.ok){const body=data as {detail?:unknown};throw new Error(typeof body?.detail==='string'?body.detail:'Check the planning quantities')}
  if(!validCostEstimate(data,revision))throw new Error('The estimate response was invalid or out of date. Reload the saved plan and try again.');setResult(data)
 }catch(e){setError(e instanceof Error?e.message:'Could not estimate this episode')}finally{setBusy(false)}}
 return <section><h3>Production estimate</h3><p>Estimates use the saved plan and optional user-entered planning rates in Settings. Paid generation requires explicit backend opt-in and approval. Provider invoices may exceed estimates. Blank quantities or prices remain unknown; quantities are assumptions, not measured usage.</p>
  <label htmlFor="cost-tokens">Estimated language-model tokens (optional)</label><input id="cost-tokens" type="number" min="0" max="10000000" step="1" disabled={busy} value={tokens} onChange={e=>change('tokens',e.target,setTokens)}/>
  <label htmlFor="cost-video">Estimated animation seconds (optional)</label><input id="cost-video" type="number" min="0" max="3600" step="0.1" disabled={busy} value={video} onChange={e=>change('video',e.target,setVideo)}/>
  <label htmlFor="cost-sound">Estimated generated sound seconds (optional)</label><input id="cost-sound" type="number" min="0" max="3600" step="0.1" disabled={busy} value={sound} onChange={e=>change('sound',e.target,setSound)}/>
  <button className="secondary" disabled={busy||dirty||!validInputs} type="button" onClick={load}>Estimate saved plan</button>{dirty&&<p>Save your plan before estimating.</p>}{!validInputs&&<p role="alert">Enter valid nonnegative quantities within the displayed limits, or leave them blank.</p>}{error&&<p role="alert" className="error">{error}</p>}{result&&!dirty&&<><ul>{Object.entries(result.category_estimates).map(([key,item])=><li key={key}>{names[key]||key}: {item.estimated_micros===null?'Not estimated':`$${(item.estimated_micros/1_000_000).toFixed(6)}`} · {item.status}</li>)}</ul><p>{result.total_estimate_complete?'Estimated planning subtotal':'Partial planning subtotal'}: ${(result.partial_planning_total_micros/1_000_000).toFixed(6)}. This is not a confirmed invoice or spending cap.</p><p>Outstanding monthly exposure: ${(result.monthly_reserved_micros/1_000_000).toFixed(6)} (includes unresolved prior months).</p><p>{result.note}</p></>}</section>
}
