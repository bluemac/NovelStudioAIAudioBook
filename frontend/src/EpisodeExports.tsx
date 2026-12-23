import React,{useEffect,useState} from 'react';
import {timedRead} from './timedRead';

type Exports={mp4:boolean;mp3:boolean;m4a:boolean;srt:boolean};
export function validExports(value:unknown):value is Exports {
 if(!value||typeof value!=='object'||Array.isArray(value))return false;
 const item=value as Record<string,unknown>;
 return ['mp4','mp3','m4a','srt'].every(key=>typeof item[key]==='boolean');
}
export default function EpisodeExports({jobId}:{jobId:number}){
 const [files,setFiles]=useState<Exports|null>(null),[error,setError]=useState(''),[attempt,setAttempt]=useState(0);
 useEffect(()=>{const controller=new AbortController();let active=true;setFiles(null);setError('');
  (async()=>{try{const {response,data}=await timedRead(`/api/jobs/${jobId}/exports`,15000,controller.signal);if(!response.ok||!validExports(data))throw new Error('Invalid export list');if(active)setFiles(data)}catch{if(active)setError('Could not check available exports.')}})();
  return()=>{active=false;controller.abort()};
 },[jobId,attempt]);
 return <div>{!files&&!error&&<p>Checking available exports…</p>}<div className="actions">{files&&(['mp4','mp3','m4a','srt'] as const).map(kind=>files[kind]?<a key={kind} download href={`/api/jobs/${jobId}/files/${kind}`}>{kind.toUpperCase()}</a>:null)}</div>
  {files&&!files.m4a&&<p className="hint">M4A is unavailable for this episode; older episodes may only have MP3.</p>}
  {error&&<p role="alert">{error} <button type="button" className="secondary" onClick={()=>setAttempt(value=>value+1)}>Retry export list</button></p>}
 </div>
}
