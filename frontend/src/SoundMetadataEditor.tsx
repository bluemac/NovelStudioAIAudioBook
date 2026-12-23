import {useState} from 'react';

type Metadata = {creator:string; source_description:string; license_description:string; attribution:string};
type Props = {novelId:number; soundId?:number; musicPath?:string; metadata:Metadata; onSaved:()=>void};

/** User-provided notes are not a license verification or legal clearance. */
export function SoundMetadataEditor({novelId,soundId,musicPath,metadata,onSaved}:Props) {
 const [draft,setDraft]=useState<Metadata>(metadata);
 const [busy,setBusy]=useState(false), [error,setError]=useState(''), [saved,setSaved]=useState(false);
 async function save() {
  setBusy(true);setError('');setSaved(false);
  try {
   const url=musicPath ? `/api/novels/${novelId}/music/metadata` : `/api/novels/${novelId}/sounds/${soundId}/metadata`;
   const body=musicPath ? {...draft,expected_music_path:musicPath} : draft;
   const response=await fetch(url,{method:'PUT',headers:{'Content-Type':'application/json'},body:JSON.stringify(body)});
   if(!response.ok) throw new Error('Could not save sound information. Check the field lengths and try again.');
   setSaved(true);onSaved();
  } catch(e) {setError(e instanceof Error?e.message:'Could not save sound information.');}
  finally {setBusy(false);}
 }
 const fields:[keyof Metadata,string,number][]=[['creator','Creator',200],['source_description','Source',500],['license_description','License or permission',500],['attribution','Required attribution',1000]];
 return <details><summary>License and source notes</summary><p>These notes are supplied by you and do not verify permission or licensing.</p>{fields.map(([key,label,max])=><label key={key}>{label}<input value={draft[key]} maxLength={max} disabled={busy} onChange={e=>{setDraft({...draft,[key]:e.target.value});setSaved(false)}}/></label>)}<button type="button" className="secondary" disabled={busy} onClick={save}>Save sound notes</button>{saved&&<p role="status">Sound notes saved.</p>}{error&&<p className="error" role="alert">{error}</p>}</details>;
}
