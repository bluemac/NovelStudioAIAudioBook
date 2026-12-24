/** Check persisted timing before rendering it; old or damaged files can be partial. */
const object = (value:unknown): value is Record<string,unknown> => !!value && typeof value === 'object' && !Array.isArray(value);
const number = (value:unknown): value is number => typeof value === 'number' && Number.isFinite(value);
const index = (value:unknown): value is number => number(value) && Number.isInteger(value) && value >= 0;
const optionalString = (value:unknown) => value === undefined || typeof value === 'string';
export function validScenes(value:unknown):boolean {
  return Array.isArray(value) && value.every(scene => object(scene) && index(scene.index) && typeof scene.id === 'string' && typeof scene.description === 'string' && typeof scene.available === 'boolean');
}
export function validTiming(value:unknown):boolean {
  return object(value) && number(value.duration) && typeof value.music === 'string' && Array.isArray(value.scenes) && value.scenes.every(scene =>
    object(scene) && index(scene.index) && number(scene.start) && number(scene.duration) &&
    (scene.animation == null || (object(scene.animation) && optionalString(scene.animation.status) &&
      (scene.animation.partial === undefined || typeof scene.animation.partial === 'boolean') &&
      (scene.animation.clip_count === undefined || index(scene.animation.clip_count)) &&
      (scene.animation.allocated_seconds === undefined || number(scene.animation.allocated_seconds)))) &&
    Array.isArray(scene.speech) && scene.speech.every((track:unknown) =>
      object(track) && index(track.index) && typeof track.kind === 'string' && typeof track.speaker === 'string' && number(track.start) && number(track.end) && optionalString(track.voice_provider) && optionalString(track.voice_id)) &&
    Array.isArray(scene.sound_cues) && scene.sound_cues.every((cue:unknown) => object(cue) && index(cue.index) && index(cue.asset_id) && number(cue.start) && number(cue.volume) && (cue.regenerated === undefined || typeof cue.regenerated === 'boolean')));
}
