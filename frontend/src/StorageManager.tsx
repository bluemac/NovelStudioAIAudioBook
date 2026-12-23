import React, {useRef,useState} from 'react';
import {timedRead} from './timedRead';
import {Summary,Presence,validStorageSummary,validStoragePresence} from './storageSummary';
import {ActionGate} from './actionResult';
export default function StorageManager(){
  const [summary,setSummary]=useState<Summary|null>(null),[error,setError]=useState(''),[busy,setBusy]=useState(false);
  const [presence,setPresence]=useState<Presence|null>(null),[presenceError,setPresenceError]=useState(''),[presenceBusy,setPresenceBusy]=useState(false);
  const gate=useRef(new ActionGate());
  const presenceGate=useRef(new ActionGate());
  async function refresh(){if(!gate.current.begin())return;setBusy(true);setError('');try{const {response,data}=await timedRead('/api/storage');if(!response.ok||!validStorageSummary(data))throw new Error('Could not read storage usage');setSummary(data)}catch{setError('Could not refresh storage usage; any displayed amounts may be out of date.')}finally{gate.current.end();setBusy(false)}}
  async function checkPresence(){if(!presenceGate.current.begin())return;setPresenceBusy(true);setPresenceError('');try{const {response,data}=await timedRead('/api/storage/presence');if(!response.ok||!validStoragePresence(data))throw new Error('Invalid presence result');setPresence(data)}catch{setPresenceError('Could not check referenced files; any displayed results may be out of date.')}finally{presenceGate.current.end();setPresenceBusy(false)}}
  const size=(bytes:number)=>(bytes/1048576).toFixed(1)+' MiB';
  return <div><h3>Storage</h3><p>Inspect stored episodes, source assets, and reusable cache files. For offline backups, see the README; stop the API and worker first.</p><button className="secondary" disabled={busy} onClick={refresh}>Measure storage</button>{error&&<p className="error" role="alert">{error}</p>}{summary&&<><p>Listed directories: {size(summary.total_bytes)}. {summary.note}</p>{Object.entries(summary.categories).map(([name,data])=><div className="row" key={name}><span>{name}</span><span>{size(data.bytes)} · {data.files} files{data.unreadable?` · ${data.unreadable} unreadable`:''}</span></div>)}</>}
  <button className="secondary" disabled={presenceBusy} onClick={checkPresence}>Check referenced files</button>{presenceError&&<p className="error" role="alert">{presenceError}</p>}{presence&&<><p>Checked {presence.checked} references; {presence.unavailable} unavailable. {presence.note}</p>{presence.truncated&&<p>Only the first 5,000 references were checked; remaining references were not checked.</p>}{presence.issues_truncated&&<p>Only the first 100 unavailable references are listed.</p>}{presence.issues.length>0&&<ul>{presence.issues.map(item=><li key={`${item.kind}:${item.id}`}>{item.kind}: {item.label} (ID {item.id})</li>)}</ul>}</>}</div>
}
