import DraftNumberInput from './DraftNumberInput';
import React, {useRef, useState} from 'react';
import {dropOffset, locateSelection, validOffset, type GraphSelection} from './timelineGraphState';

type Item={id?:string;offset?:number;start_offset?:number|null;duration?:number;kind?:string;speaker?:string};
type Scene={timeline_id?:string;description:string;target_duration?:number|null;estimated_duration?:number;segments:Item[];sound_cues?:Item[];visual_cuts?:Item[];music_clips?:Item[]};
type Selection=GraphSelection;

export default function TimelineGraph({value,onChange,onDraftValidity,hasInvalidDrafts=false}:{value:string;onChange:(value:string)=>void;onDraftValidity?:(key:string,invalid:boolean)=>void;hasInvalidDrafts?:boolean}){
 const [selection,setSelection]=useState<Selection|null>(null);
 const dragged=useRef<Selection|null>(null);
 let scenes:Scene[];
 try{const parsed=JSON.parse(value);scenes=parsed.scenes;if(!Array.isArray(scenes)||scenes.some(s=>!s||!Array.isArray(s.segments)))return null}catch{return null}
 const {sceneIndex,itemIndex}=locateSelection(scenes,selection);
 const selected=selection&&sceneIndex>=0&&itemIndex>=0?scenes[sceneIndex][selection.track]?.[itemIndex]:null;
 function setOffset(value:number|null, target:Selection|null=selection){
  if(!target||!validOffset(target.track,value))return;
  const copy=JSON.parse(valueText);const location=locateSelection(copy.scenes,target);
  if(location.sceneIndex<0||location.itemIndex<0)return;
  const item=copy.scenes[location.sceneIndex][target.track][location.itemIndex];
  if(target.track==='segments')item.start_offset=value;else if(value!==null)item.offset=value;
  onChange(JSON.stringify(copy,null,2));
 }
 const valueText=value;
 return <section className="timeline-graph" aria-label="Graphical scene timeline"><h3>Graphical scene timeline</h3>
  <p>Drag an item within its track to change its start, or select it and use the keyboard-accessible field below. Scale is for display only; automatic speech starts and estimated durations are not measured times.</p>
  {scenes.map((scene,si)=>{
   const groups: [Selection['track'],string,Item[]][]=[['visual_cuts','Visual cuts',scene.visual_cuts||[]],['segments','Speech',scene.segments],['sound_cues','Effects',scene.sound_cues||[]],['music_clips','Music',scene.music_clips||[]]];
   if(groups.some(([, ,items])=>!Array.isArray(items)||items.some(item=>!item)))return null;
   const offsets=groups.flatMap(([track,,items])=>items.map(item=>track==='segments'?item.start_offset:item.offset).filter((v):v is number=>typeof v==='number'&&Number.isFinite(v)));
   const scale=Math.max(1,scene.target_duration||0,scene.estimated_duration||0,...offsets.map(n=>n+1));
   return <div className="timeline-graph-scene" key={scene.timeline_id||si}><h4>Scene {si+1}: {scene.description}</h4><small>Display scale: {scale.toFixed(1)} s{scene.target_duration ? ' · scene target' : scene.estimated_duration ? ' · includes Director estimate' : ' · based on item offsets'}</small>
    {groups.map(([track,label,items])=><div className="timeline-lane" key={track}><strong>{label}</strong><div className="timeline-lane-bar" aria-label={`${label} for scene ${si+1}`} onDragOver={e=>{const target=dragged.current;if(target&&target.sceneId===scene.timeline_id&&target.track===track)e.preventDefault()}} onDrop={e=>{const target=dragged.current;dragged.current=null;if(!target||target.sceneId!==scene.timeline_id||target.track!==track)return;e.preventDefault();const rect=e.currentTarget.getBoundingClientRect();const offset=dropOffset(e.clientX,rect.left,rect.width,scale,track);if(offset!==null){setSelection(target);setOffset(offset,target)}}}>
     {items.map((item,index)=>{const start=track==='segments'?item.start_offset:item.offset;return <button type="button" key={item.id||index} className={'timeline-marker'+(selection && selection.sceneId===scene.timeline_id&&selection.track===track&&selection.itemId===item.id?' selected':'')} style={{left:typeof start==='number'?`${Math.max(0,Math.min(95,start/scale*100))}%`:'0%'}} aria-label={`${label} item ${index+1}, ${typeof start==='number'?`start ${start} seconds`:'automatic start'}`} disabled={!scene.timeline_id||!item.id||(hasInvalidDrafts&&!(selection&&selection.sceneId===scene.timeline_id&&selection.track===track&&selection.itemId===item.id))} draggable={!hasInvalidDrafts&&!!scene.timeline_id&&!!item.id} onDragStart={e=>{if(scene.timeline_id&&item.id){dragged.current={sceneId:scene.timeline_id,track,itemId:item.id};e.dataTransfer.effectAllowed='move';e.dataTransfer.setData('text/plain','timeline-item')}}} onDragEnd={()=>{dragged.current=null}} onClick={()=>scene.timeline_id&&item.id&&setSelection({sceneId:scene.timeline_id,track,itemId:item.id})}>{typeof start==='number'?`${start}s`:'auto'}</button>})}
    </div><span>{items.length} items</span></div>)}
   </div>})}
  {selected&&selection&&<div className="timeline-selection"><strong>Scene {sceneIndex+1} · {selection.track} item {itemIndex+1}</strong><label htmlFor="timeline-selected-start">START IN SCENE (SECONDS)</label>{selection.track==='segments'?<DraftNumberInput key={`graph:${selection.sceneId}:${selection.track}:${selection.itemId}`} draftKey={`graph:${selection.sceneId}:${selection.track}:${selection.itemId}`} id="timeline-selected-start" optional min={0} max={3600} step={0.1} value={selected.start_offset??null} onDraftValidity={onDraftValidity} onCommit={n=>setOffset(n)}/>:<DraftNumberInput key={`graph:${selection.sceneId}:${selection.track}:${selection.itemId}`} draftKey={`graph:${selection.sceneId}:${selection.track}:${selection.itemId}`} id="timeline-selected-start" min={selection.track==='visual_cuts'?0.01:0} max={3600} step={0.1} value={selected.offset??0} onDraftValidity={onDraftValidity} onCommit={n=>setOffset(n)}/>}{selection.track==='segments'&&<p>Leave blank for automatic placement. Measured speech may require further adjustments.</p>}{selection.track!=='segments'&&<p>Choose a non-negative start; visual cuts must be greater than zero and strictly ordered.</p>}</div>}
 </section>
}
