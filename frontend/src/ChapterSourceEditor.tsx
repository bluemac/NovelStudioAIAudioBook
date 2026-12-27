import React,{useRef,useState} from 'react';
import {validChapter,type ChapterSummary} from './chapterImportRecovery';

type Chapter=ChapterSummary & {novel_id:number};
function length(text:string){return Array.from(text).length}
function valid(value:unknown,id:number,novelId:number):value is Chapter {
 if(!validChapter(value)||value.id!==id||(value as Chapter).novel_id!==novelId)return false;
 if(value.plan===null)return true;
 try{const plan=JSON.parse(value.plan);return !!plan&&typeof plan==='object'&&Array.isArray(plan.scenes)}catch{return false}
}

/** Source edits are allowed only before a plan or production history exists. */
export default function ChapterSourceEditor({chapter,disabled,onDirtyChange,onUpdated}:{chapter:Chapter;disabled:boolean;onDirtyChange:(dirty:boolean)=>void;onUpdated:(chapter:Chapter)=>Promise<void>}) {
 const [base,setBase]=useState(chapter),[title,setTitle]=useState(chapter.title),[text,setText]=useState(chapter.text);
 const [busy,setBusy]=useState(false),[blocked,setBlocked]=useState(false),[message,setMessage]=useState('');
 const gate=useRef(false),dirty=title!==base.title||text!==base.text;
 const acceptable=!!title.trim()&&!!text.trim()&&length(title)<=200&&length(text)<=200000;
 function change(nextTitle:string,nextText:string){setTitle(nextTitle);setText(nextText);onDirtyChange(nextTitle!==base.title||nextText!==base.text)}
 async function save(){
  if(disabled||busy||blocked||!dirty||!acceptable||gate.current)return;
  gate.current=true;setBusy(true);setMessage('');
  try{
   const response=await fetch(`/api/chapters/${chapter.id}/source`,{method:'PUT',headers:{'Content-Type':'application/json'},body:JSON.stringify({title,text,expected_revision:base.plan_revision})});
   const data:unknown=await response.json().catch(()=>null);
   if(!response.ok){
    if(response.status===409||response.status>=500){setBlocked(true);throw new Error('The chapter may have changed or been analyzed. Reload the saved chapter before retrying.')}
    const detail=data&&typeof data==='object'&&'detail' in data&&typeof data.detail==='string'?data.detail:'Could not save chapter source.';
    throw new Error(detail);
   }
   if(!valid(data,chapter.id,chapter.novel_id)||data.plan!==null||data.plan_revision!==base.plan_revision+1||data.title!==title||data.text!==text){setBlocked(true);throw new Error('The source may have saved, but the response was invalid. Reload before retrying.')}
   setBase(data);setTitle(data.title);setText(data.text);onDirtyChange(false);await onUpdated(data);setMessage('Chapter source saved. Analyze it to create a production plan.');
  }catch(error){if(error instanceof TypeError){setBlocked(true);setMessage('The source may have saved. Reload the saved chapter before retrying.')}else setMessage(error instanceof Error?error.message:'Could not save chapter source.')}
  finally{gate.current=false;setBusy(false)}
 }
 async function reload(){
  if(gate.current)return;gate.current=true;setBusy(true);setMessage('');
  try{
   const response=await fetch(`/api/chapters/${chapter.id}`);const data:unknown=await response.json().catch(()=>null);
   if(!response.ok||!valid(data,chapter.id,chapter.novel_id))throw new Error('Could not reload the chapter. Your draft was kept.');
   setBase(data);setTitle(data.title);setText(data.text);setBlocked(false);onDirtyChange(false);await onUpdated(data);
  }catch(error){setMessage(error instanceof Error?error.message:'Could not reload the chapter. Your draft was kept.')}
  finally{gate.current=false;setBusy(false)}
 }
 return <details className="panel"><summary>Edit imported chapter before analysis</summary><p>Correct the imported title or source text before creating a plan. Existing plans and production history are protected. Episode numbers and manually entered story facts are unchanged.</p>
 <label htmlFor={`source-title-${chapter.id}`}>CHAPTER TITLE</label><input id={`source-title-${chapter.id}`} value={title} disabled={disabled||busy||blocked} maxLength={400} onChange={event=>change(event.target.value,text)}/>
 <label htmlFor={`source-text-${chapter.id}`}>CHAPTER TEXT</label><textarea id={`source-text-${chapter.id}`} value={text} disabled={disabled||busy||blocked} maxLength={400000} onChange={event=>change(title,event.target.value)}/>
 {!acceptable&&<p role="alert">Enter a title and chapter text within the 200 and 200,000 character limits.</p>}
 <div className="actions"><button type="button" disabled={disabled||busy||blocked||!dirty||!acceptable} onClick={save}>Save chapter source</button>
 {dirty&&!blocked&&<button type="button" className="secondary" disabled={busy} onClick={()=>change(base.title,base.text)}>Discard source edits</button>}
 {blocked&&<button type="button" className="secondary" disabled={busy||disabled} onClick={reload}>Discard draft and reload saved chapter</button>}</div>
 {message&&<p role="status">{message}</p>}</details>;
}
