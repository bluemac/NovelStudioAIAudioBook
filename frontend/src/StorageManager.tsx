import React, {useRef,useState} from 'react';
import {timedRead} from './timedRead';
import {Summary,validStorageSummary} from './storageSummary';
import {ActionGate} from './actionResult';
export default function StorageManager(){
  const [summary,setSummary]=useState<Summary|null>(null),[error,setError]=useState(''),[busy,setBusy]=useState(false);
  const gate=useRef(new ActionGate());
  async function refresh(){if(!gate.current.begin())return;setBusy(true);setError('');try{const {response,data}=await timedRead('/api/storage');if(!response.ok||!validStorageSummary(data))throw new Error('Could not read storage usage');setSummary(data)}catch{setError('Could not refresh storage usage; any displayed amounts may be out of date.')}finally{gate.current.end();setBusy(false)}}
  const size=(bytes:number)=>(bytes/1048576).toFixed(1)+' MiB';
  return <div><h3>Storage</h3><p>Inspect stored episodes, source assets, and reusable cache files. For offline backups, see the README; stop the API and worker first.</p><button className="secondary" disabled={busy} onClick={refresh}>Measure storage</button>{error&&<p className="error" role="alert">{error}</p>}{summary&&<><p>Listed directories: {size(summary.total_bytes)}. {summary.note}</p>{Object.entries(summary.categories).map(([name,data])=><div className="row" key={name}><span>{name}</span><span>{size(data.bytes)} · {data.files} files{data.unreadable?` · ${data.unreadable} unreadable`:''}</span></div>)}</>}</div>
}
