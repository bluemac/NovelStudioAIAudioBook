import React, {useEffect, useRef, useState} from 'react';
import {previewEvents, stopPreviewResources} from './draftPreviewSchedule';

type Segment={text:string; speaker:string; start_offset?:number|null;pause_after?:number};
type Scene={timeline_id?:string; description:string; image_asset_id?:number|null; segments:Segment[]; visual_cuts?:{offset:number;image_asset_id:number}[];sound_cues?:{offset:number;asset_id:number;volume:number}[];music_clips?:{offset:number;asset_id:number;volume:number;duration:number}[]};

const safeImageId=(id:unknown):number|null=>typeof id==='number'&&Number.isSafeInteger(id)&&id>0?id:null;

/** Browser-only rough playback of unsaved edits; never generates or changes assets. */
export default function DraftScenePreview({value,blocked=false}:{value:string;blocked?:boolean}) {
 const [selected,setSelected]=useState(''),[status,setStatus]=useState(''),[imageId,setImageId]=useState<number|null>(()=>{try {return safeImageId(JSON.parse(value).scenes?.[0]?.image_asset_id)}catch{return null}});
 const session=useRef(0),timers=useRef<number[]>([]),audio=useRef<HTMLAudioElement[]>([]);
 let scenes:Scene[]=[];
 try {const plan=JSON.parse(value);if(Array.isArray(plan.scenes))scenes=plan.scenes.filter((s:Scene)=>s&&Array.isArray(s.segments));} catch { /* incomplete editor JSON */ }
 const keys=scenes.map((item,index)=>typeof item.timeline_id==='string'&&item.timeline_id?`id:${item.timeline_id}`:`index:${index}`);
 const selectedIndex=keys.indexOf(selected);
 const activeSelected=selectedIndex>=0?selectedIndex:0;
 const scene=scenes[activeSelected];
 function cleanup(){session.current++;stopPreviewResources(timers.current,audio.current,clearTimeout,()=>window.speechSynthesis?.cancel());timers.current=[];audio.current=[];}
 useEffect(()=>{cleanup();setStatus('');setImageId(safeImageId(scene?.image_asset_id));if(keys.length&&selectedIndex<0)setSelected(keys[0]);},[value,selected]);
 useEffect(()=>()=>cleanup(),[]);
 useEffect(()=>{if(blocked){cleanup();setStatus('Complete the unfinished timeline number before previewing.')}},[blocked]);
 function stop(){cleanup();setStatus('Stopped.');}
 function play(){
  if(!scene||blocked)return;
  cleanup();setImageId(safeImageId(scene.image_asset_id));const id=session.current,started=performance.now();
  const later=(seconds:number,action:()=>void)=>{const timer=window.setTimeout(()=>{if(id===session.current)action()},seconds*1000);timers.current.push(timer)};
  let unavailable=false;
  for(const event of previewEvents(scene))later(event.at,()=>{
   if(event.kind==='cut'){setImageId(event.assetId);return;}
   const sound=new Audio(`/api/sounds/${event.assetId}/file`);sound.volume=event.volume;sound.loop=event.kind==='music';audio.current.push(sound);
   void sound.play().catch(()=>{if(id===session.current)setStatus('An audio asset could not play; check that it exists and your browser allows playback.')});
   if(event.duration)later(event.duration,()=>{sound.pause();sound.removeAttribute('src');sound.load()});
  });
  const segments=scene.segments.filter(item=>typeof item?.text==='string'&&item.text.trim()).slice(0,100);
  const voice=window.speechSynthesis?.getVoices().find(item=>item.localService);
  if(segments.length&&(!voice||!('SpeechSynthesisUtterance' in window)))unavailable=true;
  setStatus(unavailable?'Playing available assets. No local browser voice is available.':'Draft playback started. Press Stop to end it.');
  function next(index:number){
   if(id!==session.current||index>=segments.length||!voice)return;
   const item=segments[index],offset=Number.isFinite(item.start_offset)&&item.start_offset!>=0&&item.start_offset!<=3600?item.start_offset!:0;
   const wait=Math.max(0,offset-(performance.now()-started)/1000);
   later(wait,()=>{
    const utterance=new SpeechSynthesisUtterance(item.text);utterance.voice=voice;
    utterance.onend=()=>{if(id!==session.current)return;const pause=Number.isFinite(item.pause_after)?Math.max(0,Math.min(5,item.pause_after!)):.25;later(pause,()=>next(index+1))};
    utterance.onerror=()=>{if(id===session.current)setStatus('Browser speech failed or was interrupted; other tracks may continue.')};
    window.speechSynthesis.speak(utterance);
   });
  }
  next(0);
 }
 if(!scenes.length)return null;
 return <details className="draft-scene-preview"><summary>Draft scene preview</summary>
  <p>Approximate preview of current unsaved edits: local browser speech, uploaded images, visual cuts, and available sound and music clips. Automatic speech timing, final character voices, effects, fades, ducking, camera movement, and transitions differ from the render. Browser audio may be blocked. No production job or AI generation is started.</p>
  <label htmlFor="draft-scene">SCENE</label><select id="draft-scene" value={keys[activeSelected]} onChange={e=>setSelected(e.target.value)}>{scenes.map((item,index)=><option key={keys[index]} value={keys[index]}>{index+1} · {item.description}</option>)}</select>
  {imageId ? <img className="draft-preview-image" src={`/api/images/${imageId}/file`} alt={`Selected illustration for ${scene?.description||'scene'}`}/> : <p>No uploaded illustration selected for this scene.</p>}
  <div className="actions"><button type="button" className="secondary" disabled={blocked} onClick={play}>Play draft scene</button><button type="button" className="secondary" onClick={stop}>Stop</button></div>
  <p role="status">{status}</p>
 </details>;
}
