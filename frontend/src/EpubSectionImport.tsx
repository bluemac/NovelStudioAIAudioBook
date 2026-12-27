import React,{useEffect,useRef,useState} from 'react';
import {ActionGate,UncertainMutationError,actionFailureMessage,mutationErrorMessage} from './actionResult';
import {validChapter} from './chapterImportRecovery';
import {newCreationToken,submitPersistedCreation} from './pendingCreation';
import {numericInputAllowed} from './numericInput';
import {decodeImportDraft,encodeImportDraft,MAX_DRAFT_BYTES} from './importDraft';

type Section={sourceIndex:number;title:string;text:string;selected:boolean;joinBefore?:string;joinFrom?:number};
type Preview={sections:{title:string;text:string}[];skipped_pages?:number[]};
// Python validates Unicode code points; JavaScript's .length counts UTF-16 units.
function characterCount(text:string):number {let count=0;for(const _character of text)count++;return count}
function validPreview(value:unknown):value is Preview {
 if(!value||typeof value!=='object'||Array.isArray(value))return false;
 const sections=(value as {sections?:unknown}).sections;
 return Array.isArray(sections)&&sections.length>0&&sections.length<=500&&sections.every(item=>item&&typeof item==='object'&&!Array.isArray(item)&&typeof item.title==='string'&&item.title.trim().length>0&&characterCount(item.title)<=200&&typeof item.text==='string'&&item.text.trim().length>0&&characterCount(item.text)<=200000)&&sections.reduce((sum,item)=>sum+characterCount(item.text),0)<=4000000;
}

export default function EpubSectionImport({novelId,nextNumber,disabled,onChanged,onUncertain,onPreviewActiveChange}:{novelId:number;nextNumber:number;disabled:boolean;onChanged:()=>Promise<void>;onUncertain:()=>void;onPreviewActiveChange?:(active:boolean)=>void}){
 const [sections,setSections]=useState<Section[]>([]),[page,setPage]=useState(0),[minimumNextNumber,setMinimumNextNumber]=useState(1),[startOverride,setStartOverride]=useState(''),[startOverrideInvalid,setStartOverrideInvalid]=useState(false),[refreshRequired,setRefreshRequired]=useState(false),[busy,setBusy]=useState(false),[message,setMessage]=useState(''),[skippedPages,setSkippedPages]=useState<number[]>([]);
 const gate=useRef(new ActionGate()),nextSectionId=useRef(0),cursorBySection=useRef<Record<number,number>>({});
 const pendingBatch=useRef<{token:string;ids:number[];nextNumber:number}|null>(null),sectionsRef=useRef<Section[]>(sections);
 sectionsRef.current=sections;
 useEffect(()=>{
  const recovered=(event:Event)=>{
   const detail=(event as CustomEvent).detail,pending=pendingBatch.current;
   if(!pending||!detail||detail.novelId!==novelId||detail.token!==pending.token)return;
   const ids:unknown=detail.resourceIds;
   if(ids!==null&&(!Array.isArray(ids)||!ids.every((id:unknown)=>Number.isSafeInteger(id)&&Number(id)>0)))return;
   if(Array.isArray(ids)&&ids.length>0){
    if(ids.length!==pending.ids.length||new Set(ids).size!==ids.length)return;
    const remove=new Set(pending.ids),remaining=sectionsRef.current.filter(item=>!remove.has(item.sourceIndex));
    sectionsRef.current=remaining;setSections(remaining);setMinimumNextNumber(current=>Math.max(current,pending.nextNumber));
    setStartOverride('');setStartOverrideInvalid(false);setPage(0);onPreviewActiveChange?.(remaining.length>0);
    setMessage(`${ids.length} recovered sections were already imported and removed from the preview.`);
   }else setMessage(ids===null?'Recovery could not verify the batch. Review the chapter list before selecting those sections again.':'The pending batch was cancelled; you may select its sections again.');
   pendingBatch.current=null;
  };
  window.addEventListener('novelstudio-chapter-recovered',recovered);
  return ()=>window.removeEventListener('novelstudio-chapter-recovered',recovered);
 },[novelId,onPreviewActiveChange]);
 const chosen=sections.filter(section=>section.selected);
 const automaticStart=Math.max(nextNumber,minimumNextNumber);
 const startNumber=startOverride===''?automaticStart:Number(startOverride);
 const validStart=!startOverrideInvalid&&Number.isSafeInteger(startNumber)&&startNumber>=automaticStart&&startNumber<=2147483647;
 function exportDraft(){
  try{const raw=encodeImportDraft(novelId,sections,skippedPages),url=URL.createObjectURL(new Blob([raw],{type:'application/json'}));const link=document.createElement('a');link.href=url;link.download=`novelstudio-import-draft-${novelId}.json`;document.body.appendChild(link);link.click();link.remove();setTimeout(()=>URL.revokeObjectURL(url),1000);setMessage('Draft downloaded. It contains your chapter text; keep the file private. Review imported chapters before restoring an older draft.')}
  catch(error){setMessage(actionFailureMessage(error))}
 }
 async function restoreDraft(file:File){
  if(disabled||refreshRequired||sections.length||!gate.current.begin())return;
  setBusy(true);setMessage('');
  try{if(file.size>MAX_DRAFT_BYTES)throw new Error('The import draft is too large.');const restored=decodeImportDraft(novelId,await file.text());nextSectionId.current=Math.max(...restored.sections.map(section=>section.sourceIndex))+1;cursorBySection.current={};pendingBatch.current=null;setSections(restored.sections);setPage(0);setStartOverride('');setStartOverrideInvalid(false);setSkippedPages(restored.skippedPages);onPreviewActiveChange?.(true);setMessage('Draft restored with all sections unselected. Compare it with the chapter list before selecting anything; an older draft may contain already imported sections. Older drafts may not contain PDF skipped-page warnings, so check the original PDF.')}
  catch(error){setMessage(actionFailureMessage(error))}finally{gate.current.end();setBusy(false)}
 }
 async function preview(file:File){
  if(disabled||refreshRequired||sections.length>0||!gate.current.begin())return;onPreviewActiveChange?.(true);setBusy(true);setMessage('');setSections([]);setPage(0);setStartOverride('');setStartOverrideInvalid(false);setRefreshRequired(false);setSkippedPages([]);
  try{
   const body=new FormData();body.append('file',file);
   const controller=new AbortController(),timer=setTimeout(()=>controller.abort(),35000);
   try{
    const name=file.name.toLowerCase(),endpoint=name.endsWith('.txt')?'text-preview':name.endsWith('.pdf')?'pdf-preview':'epub-preview';
    const response=await fetch(`/api/novels/${novelId}/${endpoint}`,{method:'POST',body,signal:controller.signal});
    const data:unknown=await response.json().catch(()=>null);
    if(!response.ok){const detail=data&&typeof data==='object'&&'detail' in data?(data as {detail:unknown}).detail:null;throw new Error(typeof detail==='string'?detail:'Could not read the file.')}
    if(!validPreview(data))throw new Error('The preview response was invalid.');
    if(endpoint==='pdf-preview'){
     const skipped=data.skipped_pages;
     if(!Array.isArray(skipped)||skipped.length>1000||skipped.some((n,i)=>!Number.isSafeInteger(n)||n<1||n>1000||(i>0&&n<=skipped[i-1])))throw new Error('The PDF page information was invalid.');
     setSkippedPages(skipped);
    }
    nextSectionId.current=data.sections.length;cursorBySection.current={};
    setSections(data.sections.map((section,index)=>({...section,sourceIndex:index,selected:false})));
   }finally{clearTimeout(timer)}
  }catch(error){onPreviewActiveChange?.(false);setMessage(error instanceof Error&&error.name==='AbortError'?'The preview timed out.':actionFailureMessage(error))}finally{gate.current.end();setBusy(false)}
 }
 async function save(){
  if(!gate.current.begin())return;
  if(disabled||refreshRequired||!validStart||chosen.length<1||startNumber<1||startNumber+chosen.length-1>2147483647||chosen.some(item=>!item.title.trim()||!item.text.trim()||characterCount(item.title)>200||characterCount(item.text)>200000)){gate.current.end();return}
  setBusy(true);setMessage('');let completed=0,uncertain=false,refreshFailed=false;
  try{
   // Each chunk has its own durable receipt. Previously confirmed chunks are
   // removed immediately; an uncertain chunk is never submitted again here.
   for(let offset=0;offset<chosen.length;offset+=20){
    const batch=chosen.slice(offset,offset+20),ids=new Set(batch.map(item=>item.sourceIndex));
    const chapters=batch.map((item,index)=>({title:item.title,number:startNumber+offset+index,text:item.text}));
    setMessage(`Importing chapters ${offset+1}–${offset+batch.length} of ${chosen.length}…`);
    const token=newCreationToken();
    await submitPersistedCreation(window.localStorage,`chapter:${novelId}`,`chapter-batch:${novelId}`,token,async key=>{
     const response=await fetch(`/api/novels/${novelId}/chapters/batch`,{method:'POST',headers:{'Content-Type':'application/json','Idempotency-Key':key},body:JSON.stringify({chapters})});
     const data:unknown=await response.json().catch(()=>null);
     if(!response.ok){const detail=data&&typeof data==='object'&&'detail' in data?(data as {detail:unknown}).detail:null;const msg=mutationErrorMessage(response.status,detail);throw response.status>=500?new UncertainMutationError(msg):new Error(msg)}
     if(!Array.isArray(data)||data.length!==chapters.length||!data.every(validChapter)||new Set(data.map(item=>item.id)).size!==data.length||data.some((item,index)=>(item as {novel_id?:unknown}).novel_id!==novelId||item.number!==chapters[index].number||item.title!==chapters[index].title||item.text!==chapters[index].text))throw new UncertainMutationError('The import may have completed, but its response was invalid. Refresh chapters before retrying.');
     return data;
    },()=>{uncertain=true;pendingBatch.current={token,ids:[...ids],nextNumber:startNumber+offset+batch.length};setSections(current=>current.map(section=>ids.has(section.sourceIndex)?{...section,selected:false}:section));onUncertain()});
    completed+=batch.length;
    setMinimumNextNumber(startNumber+completed);setStartOverride('');setStartOverrideInvalid(false);
    setSections(current=>current.filter(section=>!ids.has(section.sourceIndex)));setPage(0);
    onPreviewActiveChange?.(sections.length>completed);
    try{await onChanged();setRefreshRequired(false)}catch{
     refreshFailed=true;setRefreshRequired(true);
     throw new Error(`${completed} sections imported, but the chapter list could not refresh. Refresh before importing more.`);
    }
   }
   setMessage(`${completed} selected ${completed===1?'section':'sections'} imported.`);
  }catch(error){
   let detail=actionFailureMessage(error);
   // A rejected batch may reflect chapter numbers created in another tab.
   // Refresh before retrying, but never treat refresh as resolving an uncertain request.
   if(!uncertain&&!refreshFailed){try{await onChanged()}catch{setRefreshRequired(true);detail+=' Could not refresh chapters; refresh before retrying.'}}
   setMessage(completed&&!detail.includes('sections imported, but')?`${completed} sections imported. ${detail}`:detail);
  }finally{gate.current.end();setBusy(false)}
 }
 function edit(id:number,patch:Partial<Section>){setSections(current=>current.map(item=>item.sourceIndex===id?{...item,...patch}:item))}
 function split(index:number){
  const section=sections[index],position=cursorBySection.current[section.sourceIndex];
  if(sections.length>=500){setMessage('A preview can contain at most 500 sections.');return}
  if(!Number.isInteger(position)||position<=0||position>=section.text.length||!section.text.slice(0,position).trim()||!section.text.slice(position).trim()) {setMessage('Place the cursor between two non-empty parts of the section.');return}
  const before=section.text.charCodeAt(position-1),after=section.text.charCodeAt(position);
  if(before>=0xd800&&before<=0xdbff&&after>=0xdc00&&after<=0xdfff){setMessage('Place the cursor outside the middle of a character.');return}
  const suffix=' (continued)',newId=nextSectionId.current++;
  setSections(current=>{if(current[index]!==section)return current;const copy=[...current];copy.splice(index,1,{...section,text:section.text.slice(0,position),selected:false},{...section,sourceIndex:newId,title:section.title.slice(0,200-suffix.length)+suffix,text:section.text.slice(position),selected:false,joinBefore:'',joinFrom:section.sourceIndex});for(let i=0;i<copy.length;i++)if(i!==index+1&&copy[i].joinFrom===section.sourceIndex)copy[i]={...copy[i],joinFrom:newId};return copy});
  setMessage('Section split. Review and select both parts before importing.');
 }
 function move(index:number,direction:-1|1){
  const target=index+direction,section=sections[index],neighbor=sections[target];if(!section||!neighbor)return;
  setSections(current=>{if(current[index]!==section||current[target]!==neighbor)return current;const copy=[...current];[copy[index],copy[target]]=[copy[target],copy[index]];return copy});
  setPage(Math.floor(target/20));setMessage('Section moved. Check the order and chapter boundaries before importing.');
 }
 function merge(index:number){
  const first=sections[index],second=sections[index+1];if(!second)return;
  const text=first.text+(second.joinFrom===first.sourceIndex?(second.joinBefore??'\n\n'):'\n\n')+second.text;
  if(characterCount(text)>200000){setMessage('Merged text would exceed the 200,000-character chapter limit.');return}
  setSections(current=>{if(current[index]!==first||current[index+1]!==second)return current;const copy=[...current];copy.splice(index,2,{...first,text,selected:false});for(let i=0;i<copy.length;i++)if(i!==index&&copy[i].joinFrom===first.sourceIndex)copy[i]={...copy[i],joinBefore:undefined,joinFrom:undefined};for(let i=0;i<copy.length;i++)if(i!==index&&copy[i].joinFrom===second.sourceIndex)copy[i]={...copy[i],joinFrom:first.sourceIndex};return copy});
  setPage(Math.min(page,Math.floor((sections.length-2)/20)));setMessage('Sections merged. Review and select the result before importing.');
 }

 return <details><summary>Review EPUB, TXT or PDF sections before import</summary>
  <p>EPUB reading-order sections, TXT headings and PDF pages grouped after detected headings may split or combine chapters incorrectly. PDF extraction does not recognize scanned text. Review and edit each candidate; split at the text cursor, merge with the next section, or reorder candidates when needed. Import selected sections in batches of up to 20; completed batches remain saved if a later batch fails. The preview is held in memory; optionally download a private draft to resume later. Only use authorized, unencrypted text.</p>
  <label htmlFor={`import-draft-${novelId}`}>RESTORE SAVED IMPORT DRAFT</label><input id={`import-draft-${novelId}`} type="file" accept=".json,application/json" disabled={busy||disabled||refreshRequired||sections.length>0} onChange={e=>{const file=e.currentTarget.files?.[0];e.currentTarget.value='';if(file)void restoreDraft(file)}}/>
  {sections.length>0&&<button type="button" className="secondary" disabled={busy||disabled} onClick={exportDraft}>Download import draft</button>}
  <label htmlFor={`epub-preview-${novelId}`}>EPUB, UTF-8 TXT OR PDF FILE</label><input id={`epub-preview-${novelId}`} type="file" accept=".epub,.txt,.pdf" disabled={busy||disabled||refreshRequired||sections.length>0} onChange={e=>{const file=e.currentTarget.files?.[0];e.currentTarget.value='';if(file)void preview(file)}}/>
  {sections.length>0&&<button type="button" className="secondary" disabled={busy||disabled} onClick={()=>{onPreviewActiveChange?.(false);pendingBatch.current=null;setSections([]);setSkippedPages([]);setPage(0);setStartOverride('');setStartOverrideInvalid(false);setMessage('Preview discarded. You can choose another file.')}}>Discard preview and choose another file</button>}
  {skippedPages.length>0&&<p role="alert">No text could be extracted from PDF {skippedPages.length===1?'page':'pages'} {skippedPages.slice(0,30).join(', ')}{skippedPages.length>30?` and ${skippedPages.length-30} more`: ''}. They may be blank or scanned; check the original before importing.</p>}
  {sections.slice(page*20,page*20+20).map((section,offset)=>{const index=page*20+offset;return <details key={section.sourceIndex}><summary>Section {index+1}: {section.title}</summary>
   <label className="effect-toggle"><input type="checkbox" checked={section.selected} disabled={busy||disabled} onChange={e=>edit(section.sourceIndex,{selected:e.target.checked})}/> Select for import</label>
   <label htmlFor={`epub-title-${novelId}-${index}`}>CHAPTER TITLE</label><input id={`epub-title-${novelId}-${index}`} maxLength={200} value={section.title} disabled={busy||disabled} onChange={e=>edit(section.sourceIndex,{title:e.target.value})}/>
   <label htmlFor={`epub-text-${novelId}-${index}`}>CHAPTER TEXT</label><textarea id={`epub-text-${novelId}-${index}`} maxLength={400000} value={section.text} disabled={busy||disabled} onSelect={e=>{cursorBySection.current[section.sourceIndex]=e.currentTarget.selectionStart}} onChange={e=>{cursorBySection.current[section.sourceIndex]=e.currentTarget.selectionStart;edit(section.sourceIndex,{text:e.target.value})}}/>
   <div className="actions"><button type="button" className="secondary" disabled={busy||disabled||refreshRequired} onClick={()=>split(index)}>Split at cursor</button><button type="button" className="secondary" disabled={busy||disabled||refreshRequired||index===sections.length-1} onClick={()=>merge(index)}>Merge with next section</button><button type="button" className="secondary" disabled={busy||disabled||refreshRequired||index===0} onClick={()=>move(index,-1)}>Move section up</button><button type="button" className="secondary" disabled={busy||disabled||refreshRequired||index===sections.length-1} onClick={()=>move(index,1)}>Move section down</button></div>
  </details>})}
  {sections.length>20&&<div className="actions"><button type="button" className="secondary" disabled={busy||page===0} onClick={()=>setPage(page-1)}>Previous sections</button><span>Page {page+1} of {Math.ceil(sections.length/20)}</span><button type="button" className="secondary" disabled={busy||(page+1)*20>=sections.length} onClick={()=>setPage(page+1)}>Next sections</button></div>}
  {sections.length>0&&<div className="actions"><button type="button" className="secondary" disabled={busy||disabled||refreshRequired||chosen.length>=20} onClick={()=>setSections(current=>{let remaining=20-current.filter(item=>item.selected).length;return current.map(item=>{if(item.selected||remaining<=0)return item;remaining--;return {...item,selected:true}})})}>Select next sections up to 20</button><button type="button" className="secondary" disabled={busy||disabled||refreshRequired||chosen.length===0} onClick={()=>setSections(current=>current.map(item=>({...item,selected:false})))}>Clear section selection</button></div>}
  {sections.length>20&&<button type="button" className="secondary" disabled={busy||disabled||refreshRequired||chosen.length===sections.length} onClick={()=>setSections(current=>current.map(item=>({...item,selected:true})))}>Select all {sections.length} sections</button>}
  {refreshRequired&&<button type="button" className="secondary" disabled={busy} onClick={async()=>{if(!gate.current.begin())return;setBusy(true);try{await onChanged();setRefreshRequired(false);setMessage('Chapter list refreshed.')}catch{setMessage('Could not refresh chapters. Try again.')}finally{gate.current.end();setBusy(false)}}}>Refresh chapters before continuing</button>}
  {sections.length>0&&<><label htmlFor={`epub-start-${novelId}`}>STARTING EPISODE NUMBER (OPTIONAL)</label><input id={`epub-start-${novelId}`} type="number" min={automaticStart} max={2147483647} value={startOverride} disabled={busy||disabled||refreshRequired} onChange={e=>{const valid=numericInputAllowed(e.currentTarget,true);setStartOverrideInvalid(!valid);if(valid)setStartOverride(e.currentTarget.value)}}/><p>Leave blank to start at episode {automaticStart}; a chosen number must be at least {automaticStart}.</p>{automaticStart>2147483647?<p role="alert">No episode numbers remain after the current highest number.</p>:!validStart&&<p role="alert">Enter a whole-number starting episode at or after {automaticStart}.</p>}{chosen.some(item=>characterCount(item.title)>200||characterCount(item.text)>200000)&&<p role="alert">A selected chapter exceeds the title or text character limit.</p>}<p>{chosen.length} selected; chapters will start at episode {validStart?startNumber:'—'} in the order shown. Unselected sections remain available after import.</p><button type="button" disabled={busy||disabled||refreshRequired||!validStart||chosen.length<1||startNumber+chosen.length-1>2147483647||chosen.some(item=>!item.title.trim()||!item.text.trim()||characterCount(item.title)>200||characterCount(item.text)>200000)} onClick={save}>Import selected sections</button></>}
  {message&&<p role="status">{message}</p>}
 </details>;
}
