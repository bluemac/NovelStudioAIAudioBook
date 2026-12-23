import React from 'react';

type MusicSource = 'novel' | 'placeholder' | 'silence';
type Plan = {music_source?:MusicSource; scenes:unknown[]};

export default function EpisodeMusicChoice({value,onChange}:{value:string;onChange:(value:string)=>void}) {
  let plan:Plan;
  try {
    plan=JSON.parse(value);
    if (!Array.isArray(plan.scenes)) return null;
  } catch { return null; }
  const source=plan.music_source ?? 'novel';
  return <div>
    <label htmlFor="episode-music-source">EPISODE MUSIC SOURCE</label>
    <select id="episode-music-source" value={source} onChange={event=>{
      const copy:Plan=JSON.parse(value); copy.music_source=event.target.value as MusicSource;
      onChange(JSON.stringify(copy,null,2));
    }}>
      <option value="novel">Novel track (placeholder if none uploaded)</option>
      <option value="placeholder">Synthesized placeholder</option>
      <option value="silence">No background music</option>
    </select>
    <p>Music plays across the episode. This choice is saved with the plan and snapshotted when the job is queued.</p>
  </div>;
}
