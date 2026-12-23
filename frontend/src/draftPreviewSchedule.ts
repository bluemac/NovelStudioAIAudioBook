/** Bounded, approximate local preview events, independent of rendering jobs. */
export type PreviewEvent={at:number;kind:'cut'|'sound'|'music';assetId:number;volume:number;duration?:number};
type Cue={offset?:number;image_asset_id?:number;asset_id?:number;volume?:number;duration?:number};
type Scene={visual_cuts?:Cue[];sound_cues?:Cue[];music_clips?:Cue[]};
export function previewEvents(scene:Scene):PreviewEvent[]{
 const events:PreviewEvent[]=[];
 for (const [kind,values] of [['cut',scene.visual_cuts],['sound',scene.sound_cues],['music',scene.music_clips]] as const) {
  if(!Array.isArray(values))continue;
  for(const cue of values.slice(0,8)){
   if(!cue||!Number.isFinite(cue.offset)||cue.offset!<0||cue.offset!>3600)continue;
   const assetId=kind==='cut'?cue.image_asset_id:cue.asset_id;
   if(!Number.isSafeInteger(assetId)||assetId!<=0)continue;
   const volume=Number.isFinite(cue.volume)?Math.max(0,Math.min(1,cue.volume!)):1;
   if(kind==='music'&&(!Number.isFinite(cue.duration)||cue.duration!<=0||cue.duration!>3600))continue;
   events.push({at:cue.offset!,kind,assetId:assetId!,volume,...(kind==='music'?{duration:cue.duration!}:{})});
  }
 }
 return events.sort((a,b)=>a.at-b.at);
}

/** Release every browser resource for a stopped or superseded preview. */
export function stopPreviewResources(timers:number[],audio:Pick<HTMLAudioElement,'pause'|'removeAttribute'|'load'>[],cancelTimer:(id:number)=>void,cancelSpeech:()=>void){
 for(const timer of timers)cancelTimer(timer);
 for(const item of audio){item.pause();item.removeAttribute('src');item.load()}
 cancelSpeech();
}
