export type TrackName='segments'|'sound_cues'|'visual_cuts'|'music_clips';
export type GraphSelection={sceneId:string;track:TrackName;itemId:string};
/** Reject invalid values before JSON serialization can silently turn them into null. */
export function validOffset(track:TrackName,value:number|null):boolean {
 if(value===null)return track==='segments';
 // Keep finite intermediate edits visible so the user can correct validation errors.
 return Number.isFinite(value);
}
type Item={id?:string};
type Scene={timeline_id?:string;segments:Item[];sound_cues?:Item[];visual_cuts?:Item[];music_clips?:Item[]};
/** Resolve by durable IDs so selection cannot drift when scenes or items move. */
export function locateSelection(scenes:Scene[],selection:GraphSelection|null):{sceneIndex:number;itemIndex:number}{
 if(!selection)return {sceneIndex:-1,itemIndex:-1};
 const sceneIndex=scenes.findIndex(scene=>scene.timeline_id===selection.sceneId);
 const itemIndex=sceneIndex<0?-1:(scenes[sceneIndex][selection.track]||[]).findIndex(item=>item.id===selection.itemId);
 return {sceneIndex,itemIndex};
}

/** Translate a drop position into a bounded scene-relative offset. */
export function dropOffset(clientX:number,left:number,width:number,scale:number,track:TrackName):number|null {
 if (![clientX,left,width,scale].every(Number.isFinite) || width<=0 || scale<=0) return null;
 const raw=Math.max(0,Math.min(1,(clientX-left)/width))*Math.min(scale,3600);
 const rounded=Math.round(raw*10)/10;
 return track==='visual_cuts' ? Math.max(0.1,rounded) : rounded;
}
