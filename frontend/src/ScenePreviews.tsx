import React, {useEffect, useState} from 'react';

type TimingScene={index:number;start:number;duration:number;speech:{index:number;kind:string;speaker:string;start:number;end:number}[];sound_cues:{index:number;asset_id:number;start:number;volume:number;regenerated?:boolean}[]};
type Timing={duration:number;music:string;scenes:TimingScene[]};
type RenderedScene = {index: number; id: string; description: string; available: boolean};

export default function ScenePreviews({jobId}: {jobId: number}) {
  const [scenes, setScenes] = useState<RenderedScene[]>([]);
  const [error, setError] = useState('');
  const [timing, setTiming] = useState<Timing|null>(null);
  useEffect(() => {
    const controller = new AbortController();
    setScenes([]); setTiming(null); setError('');
    fetch(`/api/jobs/${jobId}/timeline`, {signal: controller.signal}).then(response => response.ok ? response.json() : null).then(setTiming).catch(() => {});
    fetch(`/api/jobs/${jobId}/scenes`, {signal: controller.signal}).then(response => {
      if (!response.ok) throw new Error('Could not load scene previews');
      return response.json();
    }).then(setScenes).catch(reason => { if (reason.name !== 'AbortError') setError(reason.message); });
    return () => controller.abort();
  }, [jobId]);
  return <details className="scene-previews"><summary>Rendered scene previews</summary>
    <p>These clips are from the completed episode and contain speech and sound effects before the final music mix.</p>{timing&&<p>Measured scene timeline: {timing.duration.toFixed(2)} seconds · music: {timing.music}.</p>}
    {error && <p className="error">{error}</p>}
    {scenes.map(scene => <div className="scene-preview" key={scene.index}><strong>{String(scene.index + 1).padStart(2, '0')} / {scene.description}</strong>{scene.available ? <video controls preload="none" src={`/api/jobs/${jobId}/scenes/${scene.index}/preview`}/> : <p>Preview unavailable.</p>}{timing?.scenes.filter(item=>item.index===scene.index).map(item=><div className="timing-tracks" key={item.index}><p>Visual: {item.start.toFixed(2)}–{(item.start+item.duration).toFixed(2)} s</p>{item.speech.map(track=><p key={track.index}>{track.kind} · {track.speaker}: {track.start.toFixed(2)}–{track.end.toFixed(2)} s</p>)}{item.sound_cues.map(cue=><p key={cue.index}>Sound #{cue.asset_id}{cue.regenerated?' (synthesized variation)':''}: starts {cue.start.toFixed(2)} s · gain {Math.round(cue.volume*100)}%</p>)}</div>)}</div>)}
  </details>;
}
