import { numericInputAllowed } from './numericInput';
import React,{useRef,useState} from 'react';
import {ActionGate,actionFailureMessage} from './actionResult';
import {timedRead} from './timedRead';

export type CharacterBasicsData={id:number;name:string;voice_id:string;voice_provider:string|null;description:string;speaking_rate:number;revision:number};
function validCharacter(value:unknown):value is CharacterBasicsData {
 if(!value||typeof value!=='object')return false;
 const item=value as Record<string,unknown>;
 return typeof item.id==='number'&&Number.isSafeInteger(item.id)&&item.id>0
  &&typeof item.revision==='number'&&Number.isSafeInteger(item.revision)&&item.revision>=0
  &&typeof item.name==='string'&&typeof item.voice_id==='string'&&typeof item.description==='string'
  &&(item.voice_provider===null||['system','piper','local_http','openai_realtime','elevenlabs','runpod_voice'].includes(String(item.voice_provider)))
  &&typeof item.speaking_rate==='number'&&Number.isFinite(item.speaking_rate)&&item.speaking_rate>=.65&&item.speaking_rate<=1.5;
}

export default function CharacterBasics({character,voices,defaultProvider,onChanged}:{character:CharacterBasicsData;voices:string[];defaultProvider:string;onChanged:()=>Promise<void>}) {
 const [draft,setDraft]=useState(character),[rate,setRate]=useState(String(character.speaking_rate)),[busy,setBusy]=useState(false),[blocked,setBlocked]=useState(false),[error,setError]=useState('');
 const gate=useRef(new ActionGate());
 const selectedProvider=draft.voice_provider||defaultProvider;
 const minimumRate=selectedProvider==='elevenlabs'?.7:.65,maximumRate=selectedProvider==='elevenlabs'?1.2:1.5;
 const rateValid=rate!==''&&Number.isFinite(Number(rate))&&Number(rate)>=minimumRate&&Number(rate)<=maximumRate;
 const directEleven=draft.voice_id.startsWith('elevenlabs:'),directRunpod=draft.voice_id.startsWith('runpod:'),directOpenai=draft.voice_id.startsWith('openai:');
 const direct=directEleven||directRunpod||directOpenai;
 const voiceValid=!direct||(directEleven&&selectedProvider==='elevenlabs'&&/^elevenlabs:[A-Za-z0-9_-]{1,88}$/.test(draft.voice_id))||(directRunpod&&selectedProvider==='runpod_voice'&&/^runpod:[A-Za-z0-9_-]{1,93}$/.test(draft.voice_id))||(directOpenai&&selectedProvider==='openai_realtime'&&/^openai:(alloy|ash|ballad|coral|echo|sage|shimmer|verse|marin|cedar)$/.test(draft.voice_id));
 const conflict=blocked||!validCharacter(character)||!Number.isSafeInteger(draft.revision)||draft.revision<0||draft.revision!==character.revision;
 async function save(){
  if(conflict||!rateValid||!voiceValid||!gate.current.begin())return;
  setBusy(true);setError('');
  try {
   let response:Response;
   try {response=await fetch(`/api/characters/${character.id}`,{method:'PUT',headers:{'Content-Type':'application/json'},body:JSON.stringify({expected_revision:draft.revision,voice_id:draft.voice_id,voice_provider:draft.voice_provider,description:draft.description,speaking_rate:Number(rate)})});}
   catch(e){setBlocked(true);setError(actionFailureMessage(e));return}
   if(!response.ok){if(response.status>=500){setBlocked(true);setError('The character may have saved. Reload and check before retrying.');return}const data:unknown=await response.json().catch(()=>null);const detail=data&&typeof data==='object'&&'detail' in data?(data as {detail:unknown}).detail:null;if(response.status===409)setBlocked(true);setError(typeof detail==='string'?detail:'Could not save character');return}
   const saved:unknown=await response.json().catch(()=>null);
   if(!validCharacter(saved)||saved.id!==character.id||saved.revision<=draft.revision){setBlocked(true);setError('The character may have saved, but its response was invalid. Reload before retrying.');return}
   setDraft(saved);setRate(String(saved.speaking_rate));
   try {await onChanged()} catch {setError('Character saved, but the workspace could not refresh. Reload before editing again.')}
  } finally {gate.current.end();setBusy(false)}
 }
 async function reload(){
  if(!gate.current.begin())return;
  setBusy(true);setError('');
  try {
   const {response,data}=await timedRead(`/api/characters/${character.id}`);
   if(!response.ok||!validCharacter(data)||data.id!==character.id)throw new Error('Could not reload the character');
   setDraft(data);setRate(String(data.speaking_rate));setBlocked(false);
   await onChanged();
  } catch(e){setError(actionFailureMessage(e))}
  finally {gate.current.end();setBusy(false)}
 }
 return <section className="character-basics">
  <label htmlFor={`voice-provider-${character.id}`}>VOICE PROVIDER</label><select id={`voice-provider-${character.id}`} value={draft.voice_provider||''} disabled={busy||conflict} onChange={e=>setDraft({...draft,voice_provider:e.target.value||null})}><option value="">Use default provider</option><option value="system">System speech</option><option value="piper">Piper</option><option value="local_http">Local voice service</option><option value="openai_realtime">OpenAI Realtime (paid)</option><option value="elevenlabs">ElevenLabs (paid)</option><option value="runpod_voice">RunPod speech (paid)</option></select>
  <label htmlFor={`voice-${character.id}`}>VOICE SLOT</label><select id={`voice-${character.id}`} value={draft.voice_id} disabled={busy||conflict} onChange={e=>setDraft({...draft,voice_id:e.target.value})}>{direct&&<option value={draft.voice_id}>Custom provider voice</option>}{voices.map(voice=><option key={voice}>{voice}</option>)}</select>
  {['elevenlabs','runpod_voice'].includes(selectedProvider)&&<div><label htmlFor={`direct-voice-${character.id}`}>LICENSED {selectedProvider==='elevenlabs'?'ELEVENLABS':'RUNPOD'} VOICE ID (OPTIONAL)</label><input id={`direct-voice-${character.id}`} maxLength={selectedProvider==='elevenlabs'?88:93} value={(selectedProvider==='elevenlabs'&&directEleven)?draft.voice_id.slice('elevenlabs:'.length):(selectedProvider==='runpod_voice'&&directRunpod)?draft.voice_id.slice('runpod:'.length):''} disabled={busy||conflict} onChange={e=>setDraft({...draft,voice_id:e.target.value?(selectedProvider==='elevenlabs'?'elevenlabs:':'runpod:')+e.target.value:'en-us'})}/><p className="hint">Enter a licensed or original synthetic voice ID for this character, or leave it blank and select a shared slot.</p></div>}
  {selectedProvider==='openai_realtime'&&<div><label htmlFor={`openai-voice-${character.id}`}>OPENAI BUILT-IN VOICE (OPTIONAL)</label><select id={`openai-voice-${character.id}`} value={directOpenai?draft.voice_id.slice('openai:'.length):''} disabled={busy||conflict} onChange={e=>setDraft({...draft,voice_id:e.target.value?'openai:'+e.target.value:'en-us'})}><option value="">Use shared voice slot</option>{['alloy','ash','ballad','coral','echo','sage','shimmer','verse','marin','cedar'].map(voice=><option key={voice} value={voice}>{voice}</option>)}</select></div>}
  {!voiceValid&&<p role="alert">Select the matching provider and enter a valid voice ID, or choose a shared voice slot.</p>}
  <label htmlFor={`rate-${character.id}`}>SPEAKING SPEED ({minimumRate}–{maximumRate}×)</label><input id={`rate-${character.id}`} type="number" min={minimumRate} max={maximumRate} step="0.05" value={rate} disabled={busy||conflict} onChange={e=>setRate(numericInputAllowed(e.target)?e.target.value:'')}/>
  {selectedProvider==='elevenlabs'&&<p className="hint">ElevenLabs episode speech requires a speed from 0.7 to 1.2.</p>}
  {!rateValid&&<p role="alert">Choose a speaking speed between {minimumRate} and {maximumRate} for this provider.</p>}
  <label htmlFor={`description-${character.id}`}>DESCRIPTION</label><textarea id={`description-${character.id}`} value={draft.description} disabled={busy} readOnly={conflict} onChange={e=>setDraft({...draft,description:e.target.value})}/>
  <button type="button" disabled={busy||conflict||!rateValid||!voiceValid||!validCharacter(draft)} onClick={save}>Save character</button>
  {conflict&&<p role="alert">This character may have changed elsewhere. Your draft is retained. <button type="button" disabled={busy} onClick={reload}>Discard draft and reload character</button></p>}
  {error&&<p className="error" role="alert">{error}</p>}
 </section>;
}
