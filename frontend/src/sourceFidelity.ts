/** A lightweight editorial comparison, not a semantic or attribution check. */
export type SourceFidelity = 'matching' | 'different' | 'abridged' | 'unavailable';
export function compareSourceText(source: string, serializedPlan: string): SourceFidelity {
 try {
  const plan: unknown = JSON.parse(serializedPlan);
  if (!plan || typeof plan !== 'object' || Array.isArray(plan)) return 'unavailable';
  const data = plan as {production_mode?:unknown; scenes?:unknown};
  if (data.production_mode === 'abridged') return 'abridged';
  if (data.production_mode !== undefined && data.production_mode !== 'preserve') return 'unavailable';
  if (!Array.isArray(data.scenes) || !data.scenes.length) return 'unavailable';
  const segments: string[] = [];
  for (const scene of data.scenes) {
   if (!scene || typeof scene !== 'object' || !Array.isArray((scene as {segments?:unknown}).segments)) return 'unavailable';
   for (const segment of (scene as {segments:unknown[]}).segments) {
    if (!segment || typeof segment !== 'object' || typeof (segment as {text?:unknown}).text !== 'string') return 'unavailable';
    segments.push((segment as {text:string}).text);
   }
  }
  if (!segments.length) return 'unavailable';
  // The offline Director removes dialogue quote delimiters and scene boundaries
  // can introduce spaces. No other punctuation or character is ignored.
  const comparable = (value:string) => value.replace(/[“”"]/gu, '').replace(/\s+/gu, ' ').trim();
  return comparable(source) === comparable(segments.map(text=>text.trim()).join(' ')) ? 'matching' : 'different';
 } catch { return 'unavailable'; }
}
