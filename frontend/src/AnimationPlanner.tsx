import {isPaidVideoProvider} from './paidVideo';
import { numericInputAllowed } from './numericInput';
import React, {useEffect,useRef,useState} from 'react';
import {timedRead} from './timedRead';
type Allocation = {scene_id:string;scene_index:number;priority:number;allocated_seconds:number;estimated_cost_micros:number;partial:boolean;clips?:number[];continuation?:'previous_frame'};
type Result = {allocations:Allocation[];estimated_seconds:number;estimated_cost_micros:number;plan_revision:number;estimate_token:string;generation_available:boolean;video_quality?:'fast'|'quality'|null};
function validEstimate(value:unknown,revision:number,mode:string,maxSeconds:number,maxCost:number):value is Result {
 if(!value||typeof value!=='object'||Array.isArray(value))return false;
 const result=value as Record<string,unknown>;
 const finiteNonnegative=(v:unknown):v is number=>typeof v==='number'&&Number.isFinite(v)&&v>=0;
 const integerAmount=(v:unknown):v is number=>finiteNonnegative(v)&&Number.isSafeInteger(v);
 if(result.plan_revision!==revision||result.mode!==mode||typeof result.estimate_token!=='string'||! /^[0-9a-f]{64}$/.test(result.estimate_token)||typeof result.generation_available!=='boolean'||
  !finiteNonnegative(result.estimated_seconds)||!integerAmount(result.estimated_cost_micros)||!Array.isArray(result.allocations))return false;
 if(result.video_quality!==undefined&&result.video_quality!==null&&result.video_quality!=='fast'&&result.video_quality!=='quality')return false;
 let sumSeconds=0,sumCost=0;const sceneIds=new Set<string>(),indices=new Set<number>();
 for(const item of result.allocations){
  if(!item||typeof item!=='object'||Array.isArray(item))return false;const a=item as Record<string,unknown>;
  if(typeof a.scene_id!=='string'||!a.scene_id||sceneIds.has(a.scene_id)||!Number.isSafeInteger(a.scene_index)||Number(a.scene_index)<0||indices.has(Number(a.scene_index))||!finiteNonnegative(a.priority)||!finiteNonnegative(a.allocated_seconds)||a.allocated_seconds===0||!integerAmount(a.estimated_cost_micros)||typeof a.partial!=='boolean')return false;
  if(a.clips!==undefined&&(!Array.isArray(a.clips)||a.clips.length<1||a.clips.length>20||!a.clips.every(clip=>clip===6||clip===10)||a.clips.reduce((sum,clip)=>sum+clip,0)!==a.allocated_seconds))return false;
  if(a.continuation!==undefined&&a.continuation!=='previous_frame')return false;
  sceneIds.add(a.scene_id);indices.add(Number(a.scene_index));sumSeconds+=a.allocated_seconds;sumCost+=a.estimated_cost_micros;
 }
 return Number.isSafeInteger(sumCost)&&sumCost===result.estimated_cost_micros&&sumCost<=maxCost&&Math.abs(sumSeconds-result.estimated_seconds)<0.000001&&sumSeconds<=maxSeconds+0.000001&&(mode!=='economy'||result.allocations.length===0);
}
export default function AnimationPlanner({chapterId, revision, dirty, provider, selectedSceneIds, onApprove}: {chapterId:number;revision:number;dirty:boolean;provider:string;selectedSceneIds:string[];onApprove:(approval:{mode:'cinematic'|'full';seconds:number;budgetMicros:number;token:string}|null)=>void}) {
  const [mode,setMode]=useState<'economy'|'cinematic'|'full'>('cinematic');
  const [seconds,setSeconds]=useState('30'), [budget,setBudget]=useState('0'), [price,setPrice]=useState('0');
  const [result,setResult]=useState<Result|null>(null),[error,setError]=useState(''),[busy,setBusy]=useState(false);
  const selectionKey=[...selectedSceneIds].sort().join(',');
  const previousSelection=useRef(selectionKey);
  useEffect(()=>{if(previousSelection.current!==selectionKey){previousSelection.current=selectionKey;setResult(null);onApprove(null)}},[selectionKey]);
  const paid=isPaidVideoProvider(provider);
  const validNumber=(value:string,max:number)=>value.trim()!==''&&Number.isFinite(Number(value))&&Number(value)>=0&&Number(value)<=max;
  const inputsValid=validNumber(seconds,3600)&&validNumber(budget,1000000)&&validNumber(price,1000);
  async function calculate() {
    if(!inputsValid)return;
    onApprove(null);setBusy(true);setError('');setResult(null);
    try {
      // This endpoint calculates a preview only and has no side effects.
      const {response,data}=await timedRead(`/api/chapters/${chapterId}/animation-estimate`,15000,undefined,{headers:{'Content-Type':'application/json'},body:JSON.stringify({mode,max_seconds:Number(seconds),max_cost_micros:Math.round(Number(budget)*1_000_000),price_per_second_micros:paid?0:Math.round(Number(price)*1_000_000),expected_plan_revision:revision,preferred_scene_ids:selectedSceneIds})});
      const body=data as {detail?:unknown}|null;if(!response.ok)throw new Error(typeof body?.detail==='string'?body.detail:'Could not estimate animation');if(!validEstimate(data,revision,mode,Number(seconds),Math.round(Number(budget)*1_000_000)))throw new Error('Animation estimate response was invalid or out of date. Reload and try again.');setResult(data);
    } catch (e) {setError(e instanceof Error?e.message:String(e))} finally {setBusy(false)}
  }
  return <details id="animation-planner" className="panel"><summary>Animation allocation preview</summary>
    <p>{paid?'RunPod uses configured 6- and 10-second clip prices. Full mode can use up to 20 clips per scene; each uses a frame near the end of the previous clip, but motion may still jump. Longer scenes hold the last frame after the allocated clips. Incompatible scene effects use a still-image fallback. Provider invoices may exceed estimates.':'Plan against the saved revision. A separately installed and explicitly configured local animation service is required. Lip sync requires a separate configured local service and authorization.'}</p>
    {selectedSceneIds.length>0&&<p role="status">{selectedSceneIds.length} selected scene(s) will be considered first, without changing their saved priorities. Limits and scene compatibility still apply.</p>}
    <label htmlFor="animation-mode">PLANNING MODE</label><select id="animation-mode" disabled={busy} value={mode} onChange={e=>{setMode(e.target.value as typeof mode);setResult(null);onApprove(null)}}><option value="economy">Economy</option><option value="cinematic">Cinematic</option><option value="full">Full Animation</option></select>
    <label htmlFor="animation-seconds">MAXIMUM ANIMATED SECONDS</label><input id="animation-seconds" disabled={busy} type="number" min="0" max="3600" step="0.1" value={seconds} onChange={e=>{setSeconds(numericInputAllowed(e.target)?e.target.value:'');setResult(null);onApprove(null)}}/>
    <label htmlFor="animation-budget">{paid?'ANIMATION RESERVATION LIMIT':'HYPOTHETICAL ANIMATION BUDGET'} (USD)</label><input id="animation-budget" disabled={busy} type="number" min="0" max="1000000" step="0.000001" value={budget} onChange={e=>{setBudget(numericInputAllowed(e.target)?e.target.value:'');setResult(null);onApprove(null)}}/>
    {!paid&&<div><label htmlFor="animation-price">ASSUMED PRICE PER SECOND (USD)</label><input id="animation-price" disabled={busy} type="number" min="0" max="1000" step="0.000001" value={price} onChange={e=>{setPrice(numericInputAllowed(e.target)?e.target.value:'');setResult(null);onApprove(null)}}/></div>}
    <p>{paid?'Configured prices are estimates, not confirmed charges.':'A zero price is an assumption, not a provider quote.'} Scene lengths are estimates and must be checked against measured speech.</p>
    <button type="button" disabled={busy||dirty||!inputsValid} onClick={calculate}>Estimate saved plan</button>
    {dirty&&<p>Save your edits before estimating the saved plan.</p>}
    {!inputsValid&&<p role="alert">Enter a valid value for each animation estimate field.</p>}
    {error&&<p className="error">{error}</p>}
    {result&&!dirty&&<div>{selectedSceneIds.some(id=>!result.allocations.some(item=>item.scene_id===id))&&<p className="error" role="alert">Some selected scenes could not be allocated. Increase the animation limits or check their animation prompts and incompatible effects before approving.</p>}<p>Revision {result.plan_revision}: {result.estimated_seconds.toFixed(3)} seconds, ${(result.estimated_cost_micros/1_000_000).toFixed(6)} estimated. No confirmed charges.</p>{result.video_quality&&<p>Hailuo mode: {result.video_quality==='quality'?'quality (fast mode off)':'fast'}. This choice is bound to the estimate.</p>}{result.generation_available && mode !== 'economy' && (paid||(Number(budget)===0&&Number(price)===0)) && result.allocations.length>0 && selectedSceneIds.every(id=>result.allocations.some(item=>item.scene_id===id)) && <button type="button" onClick={()=>onApprove({mode,seconds:Number(seconds),budgetMicros:paid?Math.round(Number(budget)*1_000_000):0,token:result.estimate_token})}>{paid?'Approve paid animation allocation':'Approve local animation allocation'}</button>}{result.allocations.length ? result.allocations.map(item=><p key={item.scene_id}>Scene {item.scene_index+1}{selectedSceneIds.includes(item.scene_id)?' · selected':''}: {item.allocated_seconds.toFixed(3)}s{item.clips?` in ${item.clips.length} clip${item.clips.length===1?'':'s'}`:''}, priority {item.priority}{item.partial?' (partial)':''}</p>):<p>No scenes allocated under these assumptions.</p>}</div>}
  </details>;
}
