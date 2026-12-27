import React,{useState} from 'react';

/** Create the character before filling in their profile and voice settings. */
export default function CreateCharacter({novelId,disabled,onCreated}:{novelId:number;disabled:boolean;onCreated:()=>Promise<void>}){
 const [name,setName]=useState(''),[busy,setBusy]=useState(false),[message,setMessage]=useState('');
 async function create(event:React.FormEvent){
  event.preventDefault();if(disabled||busy||!name.trim()||Array.from(name.trim()).length>200)return;
  setBusy(true);setMessage('');
  try{
   const response=await fetch(`/api/novels/${novelId}/characters`,{method:'POST',headers:{'Content-Type':'application/json'},body:JSON.stringify({name:name.trim()})});
   const data:unknown=await response.json().catch(()=>null);
   if(!response.ok){const detail=data&&typeof data==='object'&&'detail' in data?(data as {detail?:unknown}).detail:null;throw new Error(typeof detail==='string'?detail:'Could not create character. Refresh the character list before retrying.')}
   if(!data||typeof data!=='object'||!Number.isSafeInteger((data as {id?:unknown}).id)||(data as {name?:unknown}).name!==name.trim())throw new Error('The character may have been created. Refresh the character list before retrying.');
   setName('');try{await onCreated();setMessage('Character created. Edit their profile and voice below.')}catch{setMessage('Character created, but the list could not refresh. Reload the workspace.')}
  }catch(error){setMessage(error instanceof TypeError?'The character may have been created. Refresh the character list before retrying.':error instanceof Error?error.message:'Could not create character.')}
  finally{setBusy(false)}
 }
 return <form className="panel" onSubmit={create}><h2>Add character</h2><label htmlFor="new-character-name">NAME</label><input id="new-character-name" maxLength={400} value={name} onChange={event=>setName(event.target.value)} disabled={disabled||busy}/><button disabled={disabled||busy||!name.trim()||Array.from(name.trim()).length>200}>Create character</button>{message&&<p role="status">{message}</p>}</form>;
}
