import React,{useState} from 'react';

type Candidate={name:string;mentions:number;example:string;already_exists:boolean};
export default function CharacterCandidates({novelId,text,disabled}:{novelId:number;text:string;disabled:boolean}){
 const [candidates,setCandidates]=useState<Candidate[]>([]),[selected,setSelected]=useState<string[]>([]),[busy,setBusy]=useState(false),[message,setMessage]=useState(''),[scanned,setScanned]=useState(false),[scannedText,setScannedText]=useState('');
 async function scan(){
  if(!text.trim()||disabled||busy)return;setBusy(true);setMessage('');
  try{const response=await fetch(`/api/novels/${novelId}/character-candidates`,{method:'POST',headers:{'Content-Type':'application/json'},body:JSON.stringify({text})});const data:unknown=await response.json();
   if(!response.ok||!Array.isArray(data)||!data.every(c=>c&&typeof c.name==='string'&&Number.isSafeInteger(c.mentions)&&typeof c.example==='string'&&typeof c.already_exists==='boolean'))throw new Error('Could not identify character candidates.');
   setCandidates(data);setSelected(data.filter(c=>!c.already_exists).map(c=>c.name));setScanned(true);setScannedText(text);
  }catch(e){setMessage(e instanceof Error?e.message:'Could not identify character candidates.')}finally{setBusy(false)}
 }
 async function add(){
  if(!selected.length||disabled||busy||scannedText!==text)return;setBusy(true);setMessage('');
  try{const response=await fetch(`/api/novels/${novelId}/character-candidates/import`,{method:'POST',headers:{'Content-Type':'application/json'},body:JSON.stringify({names:selected.map(name=>({name}))})});const data:unknown=await response.json();
   if(!response.ok||!data||typeof data!=='object'||!Array.isArray((data as {added?:unknown}).added)||!Array.isArray((data as {skipped?:unknown}).skipped))throw new Error('The import may have completed. Check Character Studio before retrying.');
   const result=data as {added:{name:string}[];skipped:string[]};setMessage(`Added ${result.added.length} character(s); ${result.skipped.length} existing name(s) skipped. Open Character Studio to review profiles and assign reference images.`);setSelected([]);setCandidates(current=>current.map(c=>selected.includes(c.name)?{...c,already_exists:true}:c));
  }catch(e){setMessage(e instanceof Error?e.message:'Could not add characters. Check Character Studio before retrying.')}finally{setBusy(false)}
 }
 return <section><h3>Find characters in this transcript</h3><p>This local name scan suggests repeated names. It can miss characters or mistake places and other words for people; review the list before adding. It does not identify which frames show each character.</p>
  <button type="button" className="secondary" disabled={disabled||busy||!text.trim()||text.length>200000} onClick={scan}>{busy?'Working…':'Find character names'}</button>
  {scanned&&!candidates.length&&<p>No repeated names were found. You can add characters manually in Character Studio.</p>}
  {candidates.map(c=><label key={c.name} style={{display:'block',marginTop:8}}><input type="checkbox" checked={selected.includes(c.name)} disabled={busy||disabled||c.already_exists} onChange={e=>setSelected(current=>e.target.checked?[...current,c.name]:current.filter(n=>n!==c.name))}/> {c.name} · {c.mentions} mentions {c.already_exists?'· already in Character Studio':''}<small style={{display:'block'}}>{c.example}</small></label>)}
  {scanned&&scannedText!==text&&<p>Transcript changed. Scan again before adding characters.</p>}
  {candidates.length>0&&<button type="button" disabled={disabled||busy||!selected.length||scannedText!==text} onClick={add}>Add {selected.length} selected to Character Studio</button>}
  {message&&<p role="status">{message}</p>}
 </section>;
}
