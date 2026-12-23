import {useEffect, useRef, useState} from 'react';
import {ActionGate,actionFailureMessage,runWorkspaceAction} from './actionResult';
import {timedRead} from './timedRead';
import {CharacterName,Evidence,LinkedStoryEntity,StoryEntity,validCharacterNames,validEvidence,validLinkedStoryEntities,validStoryEntities} from './continuityData';

async function request(path:string, options:RequestInit = {}) {
  if(!options.method||options.method==='GET'){
    const {response,data}=await timedRead('/api'+path);
    if(!response.ok)throw new Error('Could not load entity information');
    return data;
  }
  const response = await fetch('/api' + path, options);
  if (!response.ok) {const data:unknown=await response.json().catch(()=>null);const detail=data&&typeof data==='object'&&'detail' in data?(data as {detail:unknown}).detail:null;if(response.status>=500)throw new Error('The action may have completed; refresh and check before retrying.');throw new Error(typeof detail==='string'?detail:'Entity request failed');}
  if(response.status===204)return null;
  try{return await response.json()}catch{throw new Error('The action may have completed, but its response was unreadable. Refresh and check before retrying.')}
}
const post = (data:unknown):RequestInit => ({method:'POST', headers:{'Content-Type':'application/json'}, body:JSON.stringify(data)});
class EntityRecoveryError extends Error { constructor(message:string,readonly search:string){super(message)} }

export default function FactEntityReview({factId, novelId, startChapter}:{factId:number; novelId:number; startChapter:number}) {
  const [linked,setLinked]=useState<LinkedStoryEntity[]>([]), [candidates,setCandidates]=useState<StoryEntity[]>([]), [evidence,setEvidence]=useState<Evidence[]>([]);
  const [open,setOpen]=useState(false), [loaded,setLoaded]=useState(false), [creationUncertain,setCreationUncertain]=useState(false), [query,setQuery]=useState(''), [name,setName]=useState(''), [category,setCategory]=useState('character'), [characters,setCharacters]=useState<CharacterName[]>([]), [characterId,setCharacterId]=useState(''), [busy,setBusy]=useState(false), [error,setError]=useState('');
  const loadVersion=useRef(0),gate=useRef(new ActionGate());
  async function load(search=query){
    const version=++loadVersion.current;
    try {const [links, available, sources, people] = await Promise.all([
      request(`/story-facts/${factId}/entities`),
      request(`/novels/${novelId}/story-entities?chapter=${startChapter}&q=${encodeURIComponent(search)}`),
      request(`/story-facts/${factId}/evidence`),
      request(`/novels/${novelId}/characters`)
    ]);
    if(!validLinkedStoryEntities(links)||!validStoryEntities(available)||!validEvidence(sources)||!validCharacterNames(people))throw new Error('Entity information could not be read.');
    if(version !== loadVersion.current) return false;
    setLinked(links); setCandidates(available); setEvidence(sources); setCharacters(people);setLoaded(true);
    return true;
    } catch(e){if(version===loadVersion.current){setLoaded(false);throw e}return false}
  }
  useEffect(()=>{if(open){setLoaded(false);load().catch(e=>setError(e instanceof Error?e.message:String(e)))}else loadVersion.current++;return()=>{loadVersion.current++}},[factId,novelId,startChapter,query,open]);
  async function action(fn:()=>Promise<unknown>){if(!gate.current.begin())return;setBusy(true);setError('');try{const result=await runWorkspaceAction(async()=>{await fn()},async()=>{if(!await load())throw new Error('Refresh superseded')});if(result.status==='action_failed'){setError(actionFailureMessage(result.error));try{await load(result.error instanceof EntityRecoveryError?result.error.search:undefined)}catch{/* Keep the actionable error visible. */}}else if(result.status==='refresh_failed')setError('The action completed, but the entity list could not refresh. Check it before retrying.')}finally{gate.current.end();setBusy(false)}}
  async function refresh(){if(!gate.current.begin())return;setBusy(true);setError('');try{if(await load())setCreationUncertain(false)}catch(e){setError(e instanceof Error?e.message:String(e))}finally{gate.current.end();setBusy(false)}}
  async function createAndLink(){
    let item:unknown;
    const requestedName=(category==='character'&&characterId ? characters.find(person=>person.id===Number(characterId))?.name : name)||'';
    try{item=await request(`/novels/${novelId}/story-entities`,post({name:requestedName,category,known_from:startChapter,character_id:category==='character'&&characterId ? Number(characterId) : null}))}
    catch(e){if(e instanceof TypeError||(e instanceof Error&&e.message.includes('may have completed'))){setCreationUncertain(true);setQuery(requestedName);throw new EntityRecoveryError('Entity creation may have completed. Refresh and check existing entities before retrying.',requestedName)}throw e}
    if(!validStoryEntities([item])){setCreationUncertain(true);setQuery(requestedName);throw new EntityRecoveryError('The entity may have been created, but its response was invalid. Refresh and check existing entities before retrying.',requestedName)}
    setName('');setCharacterId('');
    try{await request(`/story-facts/${factId}/entities`,post({entity_id:(item as StoryEntity).id}))}
    catch{setQuery((item as StoryEntity).name);throw new EntityRecoveryError('The entity was created, but linking could not be confirmed. Refresh and link the existing entity.',(item as StoryEntity).name)}
  }
  const available = candidates.filter(item => !linked.some(link => link.id===item.id));
  return <details onToggle={e=>setOpen(e.currentTarget.open)}><summary>Review entities and source evidence</summary>
    <p>Links are manual. Similar names may refer to different entities; selecting one does not merge records.</p>
    {evidence.length>0 && <p>The source is from the original proposal; review whether it supports the edited fact.</p>}
    {evidence.map(item=><p key={item.proposal_id}>Source chapter #{item.chapter_id}, characters {item.source.source_start}–{item.source.source_end}: “{item.source.excerpt}”</p>)}
    {!loaded&&!error&&<p>Loading entity information…</p>}
    {loaded&&evidence.length===0 && <p>No extraction evidence is recorded for this fact.</p>}
    {linked.map(item=><div className="row" key={item.id}><span>{item.name} · {item.category} #{item.id} · known from chapter {item.known_from}</span><button type="button" className="secondary" disabled={busy||!loaded} onClick={()=>action(()=>request(`/story-facts/${factId}/entities/${item.id}?expected_link_id=${item.link_id}`,{method:'DELETE'}))}>Unlink</button></div>)}
    <label htmlFor={`entity-search-${factId}`}>FIND AN EXISTING ENTITY</label><input id={`entity-search-${factId}`} value={query} disabled={busy} onChange={e=>{loadVersion.current++;setLoaded(false);setQuery(e.target.value)}} placeholder="Filter names"/>
    {query.trim() && available.length>1 && <p>Multiple matches found. Review the type and chapter before linking.</p>}
    {available.map(item=><div className="row" key={item.id}><span>{item.name} · {item.category} #{item.id} · known from chapter {item.known_from}</span><button type="button" className="secondary" disabled={busy||!loaded} onClick={()=>action(()=>request(`/story-facts/${factId}/entities`,post({entity_id:item.id})))}>Link</button></div>)}
    {loaded&&!available.length && <p>No available entities match.</p>}
    <label htmlFor={`entity-name-${factId}`}>NEW ENTITY NAME</label><input id={`entity-name-${factId}`} value={name} disabled={busy} maxLength={200} onChange={e=>setName(e.target.value)}/>
    <label htmlFor={`entity-kind-${factId}`}>ENTITY TYPE</label><select id={`entity-kind-${factId}`} value={category} disabled={busy} onChange={e=>setCategory(e.target.value)}>{['character','location','object','creature','event','ability'].map(kind=><option key={kind}>{kind}</option>)}</select>
    {category==='character' && <><label htmlFor={`entity-character-${factId}`}>EXISTING CHARACTER (OPTIONAL)</label><select id={`entity-character-${factId}`} value={characterId} disabled={busy} onChange={e=>setCharacterId(e.target.value)}><option value="">Create a separate story entity</option>{characters.map(person=><option key={person.id} value={person.id}>{person.name}</option>)}</select></>}
    <button type="button" className="secondary" disabled={busy||!loaded||creationUncertain||(!name.trim()&&!(category==='character'&&characterId))} onClick={()=>action(createAndLink)}>Create and link entity</button>
    <button type="button" className="secondary" disabled={busy} onClick={refresh}>Refresh entity information</button>
    <p>New entities are marked known from chapter {startChapter}.</p>{error&&<p className="error" role="alert">{error}</p>}
  </details>;
}
