/** Never silently fall back to an unguarded settings write on a malformed response. */
export function hasRevision(value:unknown): boolean {
  if (!value || typeof value !== 'object' || !('revision' in value)) return false;
  const revision = (value as {revision:unknown}).revision;
  return typeof revision === 'number' && Number.isSafeInteger(revision) && revision >= 0;
}

const record = (value:unknown):value is Record<string,unknown> => !!value && typeof value === 'object' && !Array.isArray(value);
const optionalText = (value:unknown) => value === null || typeof value === 'string';

export function validProviderSettings(value:unknown):boolean {
  if (!record(value) || !hasRevision(value) || !record(value.local_config)) return false;
  if (!['director','voice','image','video','lip_sync'].every(key => optionalText(value[key]))) return false;
  return Object.entries(value.local_config).every(([key,item]) => {
    if (key !== 'piper_voice_map') return optionalText(item);
    return item === null || (record(item) && Object.values(item).every(entry => typeof entry === 'string'));
  });
}

export function validPlanningRates(value:unknown):boolean {
  return record(value) && hasRevision(value) && ['llm_per_1000_tokens','voice_per_1000_characters','image_per_image','video_per_second','sound_per_second'].every(key => optionalText(value[key]));
}
