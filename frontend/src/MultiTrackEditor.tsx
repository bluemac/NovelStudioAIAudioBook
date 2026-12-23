import DraftNumberInput from './DraftNumberInput';
import React from 'react';
import {timelineIssues, type TimelineScene, type TimelineCue} from './timelineValidation';

type Asset = {id:number; name:string};
type Cut = TimelineCue & {id:string; image_asset_id:number; camera:string};
type Music = TimelineCue & {id:string; asset_id:number; duration:number; volume:number; fade_in:number; fade_out:number};
type Scene = Omit<TimelineScene, 'visual_cuts' | 'music_clips'> & {description:string; image_asset_id?:number|null; parallax_mask_asset_id?:number|null; visual_prompt?:string; estimated_duration?:number; visual_cuts?:Cut[]; music_clips?:Music[]};
type Plan = {scenes:Scene[]};

export default function MultiTrackEditor({value,onChange,images,sounds,onDraftValidity,hasInvalidDrafts=false}:{hasInvalidDrafts?:boolean;value:string;onChange:(value:string)=>void;images:Asset[];sounds:Asset[];onDraftValidity?:(key:string,invalid:boolean)=>void}) {
  let plan:Plan;
  try {plan=JSON.parse(value); if (!Array.isArray(plan.scenes) || plan.scenes.some(s=>!s || typeof s.description!=='string' || !Array.isArray(s.segments) || s.segments.some(t=>!t || typeof t.text!=='string' || typeof t.speaker!=='string') || (s.visual_cuts!=null && !Array.isArray(s.visual_cuts)) || (s.music_clips!=null && !Array.isArray(s.music_clips)) || (s.sound_cues!=null && !Array.isArray(s.sound_cues)) || (s.target_duration!=null && typeof s.target_duration!=='number') || (s.estimated_duration!=null && typeof s.estimated_duration!=='number'))) return null;} catch {return null;}
  // Advanced JSON is editable while incomplete; hide these controls instead of crashing the studio.
  if (plan.scenes.some(s => (s.visual_cuts || []).some(c => !c || typeof c.offset !== 'number' || typeof c.image_asset_id !== 'number' || typeof c.camera !== 'string') || (s.music_clips || []).some(c => !c || typeof c.offset !== 'number' || typeof c.asset_id !== 'number' || typeof c.duration !== 'number') || (s.sound_cues || []).some(c => !c || typeof c.offset !== 'number'))) return null;
  const issues=timelineIssues(plan);
  function edit(fn:(p:Plan)=>void) {const copy:Plan=JSON.parse(value);fn(copy);onChange(JSON.stringify(copy,null,2));}
  return <section className="multitrack-editor" aria-label="Additional timeline tracks">
    <h3>Visual cuts and music clips</h3>
    <p>Times are relative to each scene. Image cuts replace the current image until the next cut. Music clips may overlap and cross scene boundaries. Final speech and scene lengths are measured during rendering.</p>
    {issues.length>0 && <div className="timeline-conflicts" role="alert"><strong>Fix timeline conflicts before saving or generating:</strong><ul>{issues.map(issue=><li key={issue}>{issue}</li>)}</ul></div>}
    {plan.scenes.map((scene,si)=><div className="multitrack-scene" key={scene.timeline_id || si}>
      <h4>Scene {si+1}: {scene.description}</h4>
      <p>{scene.target_duration != null ? `Target ${scene.target_duration.toFixed(1)} s; speech must fit after measurement.` : scene.estimated_duration ? `Estimated ${scene.estimated_duration.toFixed(1)} s; actual duration is measured.` : 'Actual duration is measured when rendered.'}</p>
      <details className="local-scene-preview"><summary>Preview scene illustrations</summary>
        <p>This is an image-only preview of current edits. It does not generate media or play camera movement, speech, music, effects, or transitions.</p>
        {scene.image_asset_id && images.some(image=>image.id===scene.image_asset_id) ? <figure><img src={`/api/images/${scene.image_asset_id}/file`} alt={`Scene ${si+1} opening illustration`}/><figcaption>Opening image · 0 s</figcaption></figure> : <p>The opening image {scene.image_asset_id ? 'is unavailable' : 'will be generated from the prompt when the episode runs'}.</p>}
        {(scene.visual_cuts||[]).map((cut,ci)=>images.some(image=>image.id===cut.image_asset_id) ? <figure key={cut.id}><img src={`/api/images/${cut.image_asset_id}/file`} alt={`Scene ${si+1} visual cut ${ci+1}`}/><figcaption>Cut {ci+1} · {cut.offset} s</figcaption></figure> : <p key={cut.id}>Cut {ci+1}: illustration unavailable.</p>)}
      </details>
      <h5>Visual track</h5><p>The scene's opening illustration begins at 0 seconds.</p>
      <label htmlFor={`parallax-mask-${si}`}>EXPERIMENTAL FOREGROUND MASK</label><select id={`parallax-mask-${si}`} value={scene.parallax_mask_asset_id??''} disabled={!scene.parallax_mask_asset_id&&(!scene.image_asset_id||(scene.visual_cuts||[]).length>0)} onChange={e=>edit(p=>{p.scenes[si].parallax_mask_asset_id=e.target.value?Number(e.target.value):null})}><option value="">No parallax mask</option>{scene.parallax_mask_asset_id&&!images.some(a=>a.id===scene.parallax_mask_asset_id)&&<option value={scene.parallax_mask_asset_id}>Unavailable mask #{scene.parallax_mask_asset_id}</option>}{images.map(a=><option key={a.id} value={a.id}>{a.name}</option>)}</select>
      <p>For a still scene in Economy mode, upload a black-and-white mask with the exact dimensions of the opening illustration: white marks the foreground. This manual two-layer effect may show ghosting, is experimental, and has not been visually verified. Remove visual cuts and select an uploaded opening illustration first.</p>
      {(scene.visual_cuts||[]).map((cut,ci)=><fieldset className="track-item" key={cut.id}><legend>Visual cut {ci+1}</legend>
        <label htmlFor={`cut-image-${si}-${ci}`}>ILLUSTRATION</label><select id={`cut-image-${si}-${ci}`} value={cut.image_asset_id} onChange={e=>edit(p=>{p.scenes[si].visual_cuts![ci].image_asset_id=Number(e.target.value)})}>{!images.some(a=>a.id===cut.image_asset_id)&&<option value={cut.image_asset_id}>Unavailable illustration #{cut.image_asset_id}</option>}{images.map(a=><option key={a.id} value={a.id}>{a.name}</option>)}</select>
        <label htmlFor={`cut-start-${si}-${ci}`}>START IN SCENE (SECONDS)</label><DraftNumberInput key={`multi:${scene.timeline_id||si}:cut:${cut.id||ci}:offset`} draftKey={`multi:${scene.timeline_id||si}:cut:${cut.id||ci}:offset`} id={`cut-start-${si}-${ci}`} min={0.01} max={3600} step={0.1} value={cut.offset} onDraftValidity={onDraftValidity} onCommit={n=>edit(p=>{p.scenes[si].visual_cuts![ci].offset=n})}/>
        <label htmlFor={`cut-camera-${si}-${ci}`}>CAMERA</label><select id={`cut-camera-${si}-${ci}`} value={cut.camera} onChange={e=>edit(p=>{p.scenes[si].visual_cuts![ci].camera=e.target.value})}>{!['slow zoom','zoom out','pan left','pan right','static','shake'].includes(cut.camera)&&<option>{cut.camera}</option>}{['slow zoom','zoom out','pan left','pan right','static','shake'].map(c=><option key={c}>{c}</option>)}</select>
        <button type="button" className="secondary" disabled={hasInvalidDrafts} onClick={()=>edit(p=>{p.scenes[si].visual_cuts!.splice(ci,1)})}>Remove visual cut {ci+1}</button>
      </fieldset>)}
      <button type="button" className="secondary" disabled={hasInvalidDrafts || !images.length || !!scene.parallax_mask_asset_id || (scene.visual_cuts||[]).length>=8} onClick={()=>edit(p=>{const cuts=p.scenes[si].visual_cuts ||= [];cuts.push({id:crypto.randomUUID(),image_asset_id:images[0].id,offset:(cuts.length ? cuts[cuts.length-1].offset : 0)+1,camera:'slow zoom'})})}>Add visual cut</button>{!images.length&&<p>Upload an illustration in the novel workspace to add a cut.</p>}
      <h5>Music track</h5>
      {(scene.music_clips||[]).map((clip,ci)=><fieldset className="track-item" key={clip.id}><legend>Music clip {ci+1}</legend>
        <label htmlFor={`music-asset-${si}-${ci}`}>AUDIO ASSET</label><select id={`music-asset-${si}-${ci}`} value={clip.asset_id} onChange={e=>edit(p=>{p.scenes[si].music_clips![ci].asset_id=Number(e.target.value)})}>{!sounds.some(a=>a.id===clip.asset_id)&&<option value={clip.asset_id}>Unavailable audio #{clip.asset_id}</option>}{sounds.map(a=><option key={a.id} value={a.id}>{a.name}</option>)}</select>
        {([['offset','START IN SCENE (SECONDS)',0,3600],['duration','DURATION (SECONDS)',0.01,3600],['volume','GAIN',0,1],['fade_in','FADE IN (SECONDS)',0,30],['fade_out','FADE OUT (SECONDS)',0,30]] as const).map(([field,label,min,max])=><React.Fragment key={field}><label htmlFor={`music-${field}-${si}-${ci}`}>{label}</label><DraftNumberInput key={`multi:${scene.timeline_id||si}:music:${clip.id||ci}:${field}`} draftKey={`multi:${scene.timeline_id||si}:music:${clip.id||ci}:${field}`} id={`music-${field}-${si}-${ci}`} min={min} max={max} step={field==='volume'?0.05:0.1} value={clip[field]??0} onDraftValidity={onDraftValidity} onCommit={n=>edit(p=>{p.scenes[si].music_clips![ci][field]=n})}/></React.Fragment>)}
        <button type="button" className="secondary" disabled={hasInvalidDrafts} onClick={()=>edit(p=>{p.scenes[si].music_clips!.splice(ci,1)})}>Remove music clip {ci+1}</button>
      </fieldset>)}
      <button type="button" className="secondary" disabled={hasInvalidDrafts || !sounds.length || (scene.music_clips||[]).length>=8} onClick={()=>edit(p=>{(p.scenes[si].music_clips ||= []).push({id:crypto.randomUUID(),asset_id:sounds[0].id,offset:0,duration:1,volume:0.3,fade_in:0,fade_out:0})})}>Add music clip</button>{!sounds.length&&<p>Upload an authorized audio file in the sound library to add a clip.</p>}
    </div>)}
  </section>;
}
