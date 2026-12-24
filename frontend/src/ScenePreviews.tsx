import React, {useEffect, useState} from 'react';
import {ReadTimeoutError,timedRead} from './timedRead';
import {validScenes,validTiming} from './scenePreviewData';

type TimingScene={index:number;start:number;duration:number;animation?:{status?:string;partial?:boolean;allocated_seconds?:number;clip_count?:number}|null;speech:{index:number;kind:string;speaker:string;start:number;end:number;voice_provider?:string;voice_id?:string}[];sound_cues:{index:number;asset_id:number;start:number;volume:number;regenerated?:boolean}[]};
type Timing={duration:number;music:string;scenes:TimingScene[]};
type RenderedScene = {index: number; id: string; description: string; available: boolean};

export default function ScenePreviews({jobId}: {jobId: number}) {
  const [scenes, setScenes] = useState<RenderedScene[]>([]);
  const [error, setError] = useState('');
  const [timingError, setTimingError] = useState('');
  const [timing, setTiming] = useState<Timing|null>(null);
  const [attempt, setAttempt] = useState(0);
  useEffect(() => {
    const controllers = [new AbortController(), new AbortController()];
    let active = true;
    setScenes([]); setTiming(null); setError(''); setTimingError('');
    async function load<T>(url: string, controller: AbortController, success: (data:T)=>void, failed: (message:string)=>void, validate:(data:unknown)=>boolean) {
      try {
        const {response,data} = await timedRead(url, 15000, controller.signal);
        if (!response.ok || !validate(data)) throw new Error('Invalid or unavailable response');
        if (active) success(data as T);
      } catch (e) {
        if (active) failed(e instanceof ReadTimeoutError ? 'Request timed out.' : 'Could not load this information.');
      }
    }
    void load<Timing>(`/api/jobs/${jobId}/timeline`, controllers[0], setTiming, setTimingError, validTiming);
    void load<RenderedScene[]>(`/api/jobs/${jobId}/scenes`, controllers[1], setScenes, setError, validScenes);
    return () => { active = false; controllers.forEach(controller => controller.abort()); };
  }, [jobId, attempt]);
  return <details className="scene-previews"><summary>Rendered scene previews</summary>
    <p>These clips are from the selected completed job’s saved revision, which may differ from current edits. They contain speech and sound effects before the final music mix.</p>{timing&&<p>Measured scene timeline: {timing.duration.toFixed(2)} seconds · music: {timing.music}.</p>}
    {timingError && <p className="error" role="alert">Measured timeline: {timingError}</p>}
    {error && <p className="error" role="alert">Scene previews: {error}</p>}
    {(error || timingError) && <button type="button" className="secondary" onClick={() => setAttempt(value => value + 1)}>Retry loading previews</button>}
    {scenes.map(scene => <div className="scene-preview" key={scene.index}><strong>{String(scene.index + 1).padStart(2, '0')} / {scene.description}</strong>{scene.available ? <video controls preload="none" src={`/api/jobs/${jobId}/scenes/${scene.index}/preview`}/> : <p>Preview unavailable.</p>}{timing?.scenes.filter(item=>item.index===scene.index).map(item=><div className="timing-tracks" key={item.index}><p>Visual: {item.start.toFixed(2)}–{(item.start+item.duration).toFixed(2)} s</p>{(item.animation?.clip_count||0)>1&&<p>Animation uses {item.animation?.clip_count} generated clips; motion may jump between them.</p>}{item.animation?.partial&&<p>Partial animation: {item.animation.allocated_seconds?.toFixed(2) ?? "unknown"} seconds allocated; the final frame is held for the rest of the scene.</p>}{item.speech.map(track=><p key={track.index}>{track.kind} · {track.speaker}{track.voice_provider?` · ${track.voice_provider} / ${track.voice_id||"unknown voice"}`:""}: {track.start.toFixed(2)}–{track.end.toFixed(2)} s</p>)}{item.sound_cues.map(cue=><p key={cue.index}>Sound #{cue.asset_id}{cue.regenerated?' (regenerated variation)':''}: starts {cue.start.toFixed(2)} s · gain {Math.round(cue.volume*100)}%</p>)}</div>)}</div>)}
  </details>;
}
