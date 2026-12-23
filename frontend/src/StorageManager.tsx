import React, {useState} from 'react';
import {timedRead} from './timedRead';
type Count={bytes:number;files:number;unreadable:number};
type Summary={categories:Record<string,Count>;total_bytes:number;note:string};
export default function StorageManager(){
  const [summary,setSummary]=useState<Summary|null>(null),[error,setError]=useState(''),[busy,setBusy]=useState(false);
  async function refresh(){setBusy(true);setError('');try{const {response,data}=await timedRead('/api/storage');if(!response.ok)throw new Error('Could not read storage usage');setSummary(data as Summary)}catch{setError('Could not refresh storage usage; any displayed amounts may be out of date.')}finally{setBusy(false)}}
  const size=(bytes:number)=>(bytes/1048576).toFixed(1)+' MiB';
  return <div><h3>Storage</h3><p>Inspect stored episodes, source assets, and reusable cache files.</p><button className="secondary" disabled={busy} onClick={refresh}>Measure storage</button>{error&&<p className="error" role="alert">{error}</p>}{summary&&<><p>Listed directories: {size(summary.total_bytes)}. {summary.note}</p>{Object.entries(summary.categories).map(([name,data])=><div className="row" key={name}><span>{name}</span><span>{size(data.bytes)} · {data.files} files{data.unreadable?` · ${data.unreadable} unreadable`:''}</span></div>)}</>}</div>
}
