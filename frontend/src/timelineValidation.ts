/** Checks knowable conflicts before saving. Speech lengths require a render. */
export type TimelineCue = {id?:string; offset:number; asset_id?:number; image_asset_id?:number; duration?:number; volume?:number; fade_in?:number; fade_out?:number};
export type TimelineSegment = {id?:string; start_offset?:number|null; volume?:number; pause_after?:number; text:string; speaker:string};
export type TimelineScene = {timeline_id?:string; image_asset_id?:number|null; parallax_mask_asset_id?:number|null; target_duration?:number|null; overlap_to_next?:number; visual_crossfade_to_next?:number; sound_gain?:number; animation_priority?:number; visual_cuts?:TimelineCue[]; music_clips?:TimelineCue[]; sound_cues?:TimelineCue[]; segments:TimelineSegment[]};
export type TimelinePlan = {scenes:TimelineScene[]};
// Keep in sync with MAX_OFFLINE_SEGMENTS in the backend Director.
export const MAX_PLAN_SEGMENTS = 5000;

export function timelineIssues(plan:TimelinePlan):string[] {
  if (!plan || typeof plan!=='object' || !Array.isArray(plan.scenes) || plan.scenes.length<1 || plan.scenes.length>100) return ['A plan must contain between 1 and 100 scenes.'];
  let segmentCount=0;
  for (const [index,scene] of plan.scenes.entries()) {
    const object=(value:unknown)=>!!value&&typeof value==='object'&&!Array.isArray(value);
    if (!object(scene) || !Array.isArray(scene.segments) || scene.segments.length<1 || scene.segments.some(segment=>!object(segment))) return [`Scene ${index+1}: at least one valid speech segment is required.`];
    segmentCount+=scene.segments.length;
    if(segmentCount>MAX_PLAN_SEGMENTS)return ['Plan has too many speech and narration segments; split the chapter before production.'];
    for (const [name,items] of [['sound cues',scene.sound_cues],['visual cuts',scene.visual_cuts],['music clips',scene.music_clips]] as const) {
      if (items!==undefined&&(!Array.isArray(items)||items.length>8||items.some(item=>!object(item)))) return [`Scene ${index+1}: ${name} must contain at most 8 valid items.`];
    }
  }
  const issues:string[]=[];
  const valid=(value:unknown,min:number,max:number)=>typeof value==='number'&&Number.isFinite(value)&&value>=min&&value<=max;
  const optional=(value:unknown,min:number,max:number)=>value===undefined||valid(value,min,max);
  if (plan.scenes.some(s=>s.overlap_to_next) && plan.scenes.some(s=>s.visual_crossfade_to_next)) issues.push('True scene overlaps cannot be combined with visual-only crossfades.');
  if (plan.scenes[plan.scenes.length-1]?.overlap_to_next) issues.push('The last scene cannot overlap a following scene.');
  for (const [index,scene] of plan.scenes.entries()) {
    const label=`Scene ${index+1}`;
    if (scene.parallax_mask_asset_id && (!scene.image_asset_id || (scene.visual_cuts||[]).length)) issues.push(`${label}: a parallax mask requires an uploaded opening illustration and no visual cuts.`);
    const target=scene.target_duration;
    const incoming=index ? (plan.scenes[index-1].overlap_to_next || 0) : 0;
    if (incoming && (scene.segments[0]?.start_offset || 0)<incoming) issues.push(`${label}: add at least ${incoming} seconds leading silence before speech for the transition.`);
    if (target != null && incoming + (scene.overlap_to_next || 0) >= target) issues.push(`${label}: target duration is too short for its transitions.`);
    if (target != null && (!Number.isFinite(target) || target<0.1 || target>3600)) issues.push(`${label}: target duration must be between 0.1 and 3600 seconds.`);
    const overlap=scene.overlap_to_next || 0;
    if (!optional(scene.overlap_to_next,0,2) || (overlap>0 && overlap<0.1)) issues.push(`${label}: scene overlap must be zero or between 0.1 and 2 seconds.`);
    if (!optional(scene.sound_gain,0,2)) issues.push(`${label}: sound track gain must be between 0 and 2.`);
    const visualFade=scene.visual_crossfade_to_next;
    if (!optional(visualFade,0,2) || (typeof visualFade==='number' && visualFade>0 && visualFade<0.1)) issues.push(`${label}: visual crossfade must be zero or between 0.1 and 2 seconds.`);
    if (scene.animation_priority!==undefined && (!valid(scene.animation_priority,0,10)||!Number.isInteger(scene.animation_priority))) issues.push(`${label}: animation priority must be an integer between 0 and 10.`);
    if (target != null && overlap>=target) issues.push(`${label}: the transition must be shorter than the target duration.`);
    let previous=0;
    for (const cue of scene.visual_cuts || []) {
      if (!Number.isFinite(cue.offset) || cue.offset<=previous || cue.offset>3600) issues.push(`${label}: visual cuts must have strictly increasing offsets greater than zero.`);
      previous=cue.offset;
      if (target != null && cue.offset>=target) issues.push(`${label}: a visual cut starts outside the target duration.`);
    }
    for (const cue of scene.music_clips || []) {
      if (!Number.isFinite(cue.offset) || cue.offset<0 || cue.offset>3600) issues.push(`${label}: music start must be between 0 and 3600 seconds.`);
      if (target != null && cue.offset>=target) issues.push(`${label}: a music clip starts outside the target duration.`);
      if (!Number.isFinite(cue.duration) || !cue.duration || cue.duration<=0 || cue.duration>3600) issues.push(`${label}: music duration must be greater than zero and at most 3600 seconds.`);
      if (!optional(cue.volume,0,1)) issues.push(`${label}: music gain must be between 0 and 1.`);
      if (!optional(cue.fade_in,0,30)||!optional(cue.fade_out,0,30)) issues.push(`${label}: music fades must be between 0 and 30 seconds.`);
      if ((cue.fade_in||0)+(cue.fade_out||0)>(cue.duration||0)) issues.push(`${label}: music fades cannot exceed the clip duration.`);
    }
    for (const cue of scene.sound_cues || []) {
      if (!optional(cue.offset,0,3600)) issues.push(`${label}: sound cue start must be between 0 and 3600 seconds.`);
      if (!optional(cue.volume,0,1)) issues.push(`${label}: sound cue gain must be between 0 and 1.`);
      if (!optional(cue.fade_in,0,30)||!optional(cue.fade_out,0,30)) issues.push(`${label}: sound cue fades must be between 0 and 30 seconds.`);
      if (target != null && cue.offset>=target) issues.push(`${label}: a sound cue starts outside the target duration.`);
    }
    for (const segment of scene.segments) {
      if (typeof segment.text!=='string'||typeof segment.speaker!=='string'||!segment.text.trim()||!segment.speaker.trim()) issues.push(`${label}: speech requires text and a speaker.`);
      if (!optional(segment.volume,0,2)) issues.push(`${label}: speech gain must be between 0 and 2.`);
      if (!optional(segment.pause_after,0,5)) issues.push(`${label}: speech pause must be between 0 and 5 seconds.`);
      if (segment.start_offset!==undefined&&segment.start_offset!==null&&!valid(segment.start_offset,0,3600)) issues.push(`${label}: speech start must be between 0 and 3600 seconds.`);
      if (segment.start_offset != null && target != null && segment.start_offset>=target) issues.push(`${label}: speech starts outside the target duration.`);
    }
  }
  return [...new Set(issues)];
}
