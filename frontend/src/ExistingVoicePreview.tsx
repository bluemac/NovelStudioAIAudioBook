import React,{useRef,useState} from 'react';
import {timedRead} from './timedRead';
import {existingVoiceClip} from './findSavedVoiceClip';

type Job={id:number;chapter_id:number;status:string};
type Chapter={id:number;title:string};
type Clip={jobId:number;chapter:string;index:number;start:number;end:number};
export default function ExistingVoicePreview({speaker,voice,provider,jobs,chapters}:{speaker:string;voice:string;provider:string;jobs:Job[];chapters:Chapter[]}) {
 const [clip,setClip]=useState<Clip|null>(null),[message,setMessage]=useState(''),[busy,setBusy]=useState(false);
 const video=useRef<HTMLVideoElement>(null);
 async function find(){
  setBusy(true);setClip(null);setMessage('');let failed=false;
  try {
   const candidates=jobs.filter(job=>Number.isSafeInteger(job.id)&&job.id>0&&job.status==='completed'&&chapters.some(chapter=>chapter.id===job.chapter_id)).slice(0,10);
   for(const job of candidates){
    try {
     const [timeline,scenes]=await Promise.all([timedRead(`/api/jobs/${job.id}/timeline`),timedRead(`/api/jobs/${job.id}/scenes`)]);
     if(!timeline.response.ok||!scenes.response.ok){failed=true;continue}
     const match=existingVoiceClip(timeline.data,scenes.data,speaker,voice,provider);
     if(match){setClip({...match,jobId:job.id,chapter:chapters.find(chapter=>chapter.id===job.chapter_id)?.title||'Episode'});return}
    }catch{failed=true}
   }
   setMessage(failed?'No matching clip found; some episode previews could not be checked.':'No matching clip was found in the ten most recent completed episodes.');
  }finally{setBusy(false)}
 }
 return <section><button type="button" className="secondary" disabled={busy} onClick={find}>{busy?'Checking saved episodes…':'Find an existing voice clip'}</button>
  <p className="hint">Uses an existing episode scene and makes no generation request. Prior model and speed settings may differ; effects may be audible.</p>
  {message&&<p role="status">{message}</p>}
  {clip&&<><p>{clip.chapter} · scene {clip.index+1}. Playback starts at the saved speech; use the controls to replay.</p><video ref={video} controls preload="metadata" src={`/api/jobs/${clip.jobId}/scenes/${clip.index}/preview#t=${clip.start},${clip.end}`} onLoadedMetadata={()=>{if(video.current)video.current.currentTime=clip.start}} /></>}
 </section>;
}
