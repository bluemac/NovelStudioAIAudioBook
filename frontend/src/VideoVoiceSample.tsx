import CharacterClipSuggestion from './CharacterClipSuggestion';
import React,{useEffect,useRef,useState} from 'react';

/** Locally audition an uploaded video and select one clip for a character. */
export default function VideoVoiceSample({novelId,chapters,characterId,revision,disabled,onUse,onVoiceAssigned}:{novelId:number;chapters:{id:number;title:string;plan:string|null}[];characterId:number;revision:number;disabled:boolean;onUse:(file:File)=>void;onVoiceAssigned:()=>Promise<void>}){
 const [video,setVideo]=useState<File|null>(null),[videoUrl,setVideoUrl]=useState(''),[sample,setSample]=useState<File|null>(null),[sampleUrl,setSampleUrl]=useState(''),[authorized,setAuthorized]=useState(false),[start,setStart]=useState('0'),[end,setEnd]=useState('10'),[busy,setBusy]=useState(false),[error,setError]=useState(''),[message,setMessage]=useState('');
 const player=useRef<HTMLVideoElement>(null);
 useEffect(()=>{if(!video){setVideoUrl('');return}const url=URL.createObjectURL(video);setVideoUrl(url);return()=>URL.revokeObjectURL(url)},[video]);
 useEffect(()=>{if(!sample){setSampleUrl('');return}const url=URL.createObjectURL(sample);setSampleUrl(url);return()=>URL.revokeObjectURL(url)},[sample]);
 const from=Number(start),to=Number(end),valid=!!start.trim()&&!!end.trim()&&Number.isFinite(from)&&Number.isFinite(to)&&from>=0&&to>from&&to-from<=60&&to<=86400;
 async function extract(){
  if(!video||!authorized||!valid||busy||disabled)return;setBusy(true);setError('');setSample(null);
  try{const data=new FormData();data.append('file',video);data.append('authorized','true');data.append('start',start);data.append('end',end);
   const response=await fetch(`/api/characters/${characterId}/video-voice-sample`,{method:'POST',body:data});
   if(!response.ok){const body:unknown=await response.json().catch(()=>null);const detail=body&&typeof body==='object'&&'detail' in body?(body as {detail?:unknown}).detail:null;throw new Error(typeof detail==='string'?detail:'Could not extract the audio sample.')}
   const blob=await response.blob();if(blob.size<=44||blob.size>15*1024*1024)throw new Error('The extracted sample is empty or too large.');
   setSample(new File([blob],'video-voice-sample.wav',{type:'audio/wav'}));
  }catch(e){setError(e instanceof Error?e.message:'Could not extract the audio sample.')}finally{setBusy(false)}
 }
 async function autoSelect(){
  if(!sample||busy||disabled)return;setBusy(true);setError('');setMessage('');
  try{const form=new FormData();form.append('file',sample);form.append('expected_revision',String(revision));
   const response=await fetch(`/api/characters/${characterId}/auto-select-system-voice`,{method:'POST',body:form});const data:unknown=await response.json().catch(()=>null);
   if(!response.ok||!data||typeof data!=='object'||(data as {character_id?:unknown}).character_id!==characterId||(data as {provider?:unknown}).provider!=='system'||(data as {revision?:unknown}).revision!==revision+1||typeof (data as {voice_id?:unknown}).voice_id!=='string'){const detail=data&&typeof data==='object'&&'detail' in data?(data as {detail?:unknown}).detail:null;throw new Error(typeof detail==='string'?detail:'Voice selection may have saved. Refresh the character before retrying.')}
   const voice=(data as {voice_id:string}).voice_id;setMessage(`Selected system voice ${voice}. Reload the character controls if prompted, then listen to its preview and change it if needed.`);
   try{await onVoiceAssigned()}catch{setMessage(`Selected system voice ${voice}. Refresh the workspace to see it.`)}
  }catch(e){setError(e instanceof Error?e.message:'Could not select a voice. Refresh the character before retrying.')}finally{setBusy(false)}
 }
 function mark(which:'start'|'end'){const time=player.current?.currentTime;if(time!==undefined&&Number.isFinite(time)){(which==='start'?setStart:setEnd)(time.toFixed(2));setSample(null)}}
 return <details><summary>Extract a voice sample from a video</summary>
  <p>Choose an authorized video, play it to find one speaker, then mark a clip up to 60 seconds. The audio is extracted locally. This does not separate speakers or remove music, so choose a clean stretch of one voice. Extracted samples are temporary unless you download them.</p>
  <CharacterClipSuggestion novelId={novelId} characterId={characterId} chapters={chapters} disabled={busy||disabled} onSelect={match=>{setStart(match.start.toFixed(2));setEnd(match.end.toFixed(2));setSample(null);if(player.current)player.current.currentTime=match.start}}/>
  <label htmlFor={`voice-video-${characterId}`}>VIDEO FILE</label><input id={`voice-video-${characterId}`} type="file" accept=".mp4,.mov,.m4v,.mkv,.webm,video/mp4,video/quicktime,video/webm" disabled={busy||disabled} onChange={e=>{setVideo(e.currentTarget.files?.[0]||null);setSample(null);setError('');setAuthorized(false)}}/>
  {videoUrl&&<video ref={player} controls preload="metadata" src={videoUrl}/>}
  <div className="actions"><button type="button" className="secondary" disabled={!videoUrl||busy||disabled} onClick={()=>mark('start')}>Mark start at playback position</button><button type="button" className="secondary" disabled={!videoUrl||busy||disabled} onClick={()=>mark('end')}>Mark end at playback position</button></div>
  <label htmlFor={`voice-start-${characterId}`}>START (SECONDS)</label><input id={`voice-start-${characterId}`} type="number" min="0" step="0.01" value={start} disabled={busy||disabled} onChange={e=>{setStart(e.target.value);setSample(null)}}/>
  <label htmlFor={`voice-end-${characterId}`}>END (SECONDS)</label><input id={`voice-end-${characterId}`} type="number" min="0" step="0.01" value={end} disabled={busy||disabled} onChange={e=>{setEnd(e.target.value);setSample(null)}}/>
  {!valid&&<p role="alert">Choose an end after the start, with a duration of no more than 60 seconds.</p>}
  <label className="effect-toggle"><input type="checkbox" checked={authorized} disabled={busy||disabled} onChange={e=>setAuthorized(e.target.checked)}/> I am authorized to use this video.</label>
  <button type="button" disabled={busy||disabled||!video||video.size>2*1024*1024*1024||!authorized||!valid} onClick={extract}>{busy?'Extracting audio…':'Extract sample'}</button>
  {video&&video.size>2*1024*1024*1024&&<p role="alert">Choose a video no larger than 2 GB.</p>}
  {sampleUrl&&sample&&<div><p>Listen to the sample before using it.</p><audio controls src={sampleUrl}/><p><a href={sampleUrl} download="voice-sample.wav">Download sample</a></p><p>Automatic selection compares rough pitch and tone with local system voices. It is approximate and does not identify or clone the original speaker. Other characters’ voices are avoided when possible.</p><button type="button" className="secondary" disabled={busy||disabled} onClick={autoSelect}>Automatically select a system voice</button><div><button type="button" className="secondary" disabled={busy||disabled} onClick={()=>onUse(sample)}>Use this sample for this character</button></div></div>}
  {message&&<p role="status">{message}</p>}{error&&<p className="error" role="alert">{error}</p>}
 </details>;
}
