import React,{useEffect,useRef,useState} from 'react';

type Chapter={id:number;number:number;title:string;plan:string|null;plan_revision:number};

/** Sequential local analysis; each saved plan is reviewed separately. */
export default function BatchChapterAnalysis({chapters,provider,disabled,onRefresh}:{chapters:Chapter[];provider?:string;disabled:boolean;onRefresh:()=>Promise<void>}) {
 const [running,setRunning]=useState(false),[message,setMessage]=useState(''),[refreshRequired,setRefreshRequired]=useState(false);
 const stop=useRef(false),active=useRef(false),mounted=useRef(true),finished=useRef(new Set<number>());
 useEffect(()=>{mounted.current=true;return ()=>{mounted.current=false;stop.current=true}},[]);
 const supported=provider==='mock'||provider==='ollama'||provider==='local_chat';
 const pending=chapters.filter(c=>c.plan===null&&!finished.current.has(c.id)&&Number.isSafeInteger(c.number)&&c.number>0&&Number.isSafeInteger(c.id)&&c.id>0&&Number.isSafeInteger(c.plan_revision)&&c.plan_revision>=0).sort((a,b)=>a.number-b.number).slice(0,500);
 async function refresh(){
  try{await onRefresh();if(mounted.current){setRefreshRequired(false);setMessage('Chapter list refreshed. Review saved plans before production.')}return true}
  catch{if(mounted.current){setRefreshRequired(true);setMessage('Could not refresh the chapter list. Refresh before starting another analysis.')}return false}
 }
 async function start(){
  if(active.current||disabled||!supported||refreshRequired||!pending.length)return;
  active.current=true;stop.current=false;setRunning(true);setMessage('');let completed=0,problem='';
  try{
   for(const chapter of pending){
    if(stop.current||!mounted.current)break;
    setMessage(`Analyzing ${completed+1} of ${pending.length}: ${chapter.title}`);
    try{
     const query=new URLSearchParams({mode:'preserve',expected_revision:String(chapter.plan_revision),only_if_unplanned:'true'});
     const response=await fetch(`/api/chapters/${chapter.id}/analyze?${query}`,{method:'POST'});
     const data:unknown=await response.json().catch(()=>null);
     if(!response.ok||!data||typeof data!=='object'||!Array.isArray((data as {scenes?:unknown}).scenes)||!(data as {scenes:unknown[]}).scenes.length||!(data as {scenes:any[]}).scenes.every(scene=>scene&&scene.chapter_id===chapter.id))
      throw new Error('The analysis may have completed. Check the saved chapter plan before retrying.');
     finished.current.add(chapter.id);completed++;
    }catch{problem=`Stopped at ${chapter.title}. Its analysis may have completed; check the saved plan before retrying.`;break}
   }
   if(!mounted.current)return;
   const refreshed=await refresh();
   if(mounted.current&&refreshed)setMessage(problem||`${completed} ${completed===1?'chapter':'chapters'} analyzed${stop.current?'; stopped before the next chapter':''}. Review each plan before production.`);
  }finally{active.current=false;if(mounted.current)setRunning(false)}
 }
 return <section className="panel"><h3>Analyze unplanned chapters</h3><p>Analyze up to 500 chapters in episode order using the offline or configured local Director. Existing plans are left untouched. Review every result; closing this view stops after the current request. A configured local service is trusted not to forward paid requests.</p>
 {!supported&&<p>Choose the offline, Ollama, or local chat Director in Settings for this workflow. Paid Directors require individual cost review and approval.</p>}
 {refreshRequired&&<button type="button" disabled={running} onClick={refresh}>Refresh chapters before continuing</button>}
 <button type="button" disabled={disabled||running||refreshRequired||!supported||pending.length===0} onClick={start}>Analyze {pending.length} unplanned {pending.length===1?'chapter':'chapters'}</button>
 {running&&<button type="button" className="secondary" onClick={()=>{stop.current=true;setMessage('Stopping after the current chapter…')}}>Stop after current chapter</button>}
 {message&&<p role="status">{message}</p>}</section>;
}
