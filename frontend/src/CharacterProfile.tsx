import {useEffect, useState} from 'react';

type Profile = {appearance:string; apparent_age:string; personality:string; hair:string; eyes:string; clothing:string; abilities:string; voice_description:string};
type Alias = {id:number; name:string};
const empty:Profile = {appearance:'', apparent_age:'', personality:'', hair:'', eyes:'', clothing:'', abilities:'', voice_description:''};
const fields: [keyof Profile,string][] = [['appearance','Appearance'], ['apparent_age','Apparent age'], ['personality','Personality'], ['hair','Hair'], ['eyes','Eyes'], ['clothing','Clothing'], ['abilities','Abilities'], ['voice_description','Voice description']];
async function request(path:string, options:RequestInit={}) {
  const response=await fetch('/api'+path,options);
  if(!response.ok){const data=await response.json().catch(()=>({detail:response.statusText}));throw new Error(typeof data.detail==='string'?data.detail:JSON.stringify(data.detail))}
  return response.status===204?null:response.json();
}
const json=(method:string, data:unknown):RequestInit=>({method,headers:{'Content-Type':'application/json'},body:JSON.stringify(data)});
export default function CharacterProfile({characterId}:{characterId:number}) {
 const [profile,setProfile]=useState<Profile>(empty),[aliases,setAliases]=useState<Alias[]>([]),[alias,setAlias]=useState(''),[error,setError]=useState(''),[status,setStatus]=useState(''),[busy,setBusy]=useState(false);
 async function reload(){const data=await request(`/characters/${characterId}/profile`);setProfile({...empty,...data.profile});setAliases(data.aliases)}
 useEffect(()=>{reload().catch(e=>setError(e.message))},[characterId]);
 async function action(fn:()=>Promise<void>){setError('');setStatus('');setBusy(true);try{await fn();setStatus('Saved')}catch(e){setError(e instanceof Error?e.message:String(e))}finally{setBusy(false)}}
 return <details><summary>Profile and aliases</summary><p>Profile details describe the current character. Add chapter-specific facts to the Story timeline when they should inform analysis.</p>{fields.map(([key,label])=><div key={key}><label htmlFor={`${key}-${characterId}`}>{label.toUpperCase()}</label><textarea id={`${key}-${characterId}`} value={profile[key]} onChange={e=>setProfile({...profile,[key]:e.target.value})} maxLength={key==='apparent_age'?200:key==='hair'||key==='eyes'?500:key==='voice_description'?1000:2000}/></div>)}<button disabled={busy} onClick={()=>action(async()=>{await request(`/characters/${characterId}/profile`,json('PUT',profile))})}>Save profile</button><label htmlFor={`alias-${characterId}`}>ALTERNATIVE NAME</label><input id={`alias-${characterId}`} maxLength={200} value={alias} onChange={e=>setAlias(e.target.value)}/><button disabled={busy||!alias.trim()} onClick={()=>action(async()=>{await request(`/characters/${characterId}/aliases`,json('POST',{name:alias}));setAlias('');const data=await request(`/characters/${characterId}/profile`);setAliases(data.aliases)})}>Add alias</button>{aliases.map(item=><div className="row" key={item.id}><span>{item.name}</span><button disabled={busy} className="secondary" onClick={()=>action(async()=>{await request(`/characters/${characterId}/aliases/${item.id}`,{method:'DELETE'});setAliases(current=>current.filter(a=>a.id!==item.id))})}>Remove</button></div>)}{status&&<p role="status">{status}</p>}{error&&<p className="error" role="alert">{error}</p>}</details>;
}
