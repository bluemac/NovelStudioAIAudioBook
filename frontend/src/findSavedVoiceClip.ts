/** Find a matching saved voice in an already rendered scene; never generates audio. */
export function existingVoiceClip(timing:unknown, scenes:unknown, speaker:string, voice:string, provider='elevenlabs') {
 if(!timing || typeof timing!=='object' || !('scenes' in timing) || !Array.isArray(timing.scenes) || !Array.isArray(scenes))return null;
 for(const scene of timing.scenes) {
  if(!scene || !Number.isSafeInteger(scene.index) || scene.index<0 || !Number.isFinite(scene.start) || !Number.isFinite(scene.duration) || scene.duration<=0 || !Array.isArray(scene.speech))continue;
  if(!scenes.some(item=>item && item.index===scene.index && item.available===true))continue;
  for(const track of scene.speech) {
   if(!track || track.speaker!==speaker || track.voice_provider!==provider || track.voice_id!==voice || !Number.isFinite(track.start) || !Number.isFinite(track.end))continue;
   const start=track.start-scene.start,end=track.end-scene.start;
   if(start>=0 && end>start && end<=scene.duration+0.01)return {index:scene.index,start,end};
  }
 }
 return null;
}
