import React,{useEffect,useState} from 'react';
type Attempt={id:number;job_id:number;provider:string;category:string;status:string;estimate_micros:number;reserved_micros:number;confirmed_micros:number|null};
type Usage={monthly_estimated_micros:number;monthly_reserved_micros:number;monthly_known_confirmed_micros:number;monthly_unknown_charge_count:number;lifetime_known_confirmed_micros:number;attempts:Attempt[]};
type Capabilities={paid_enabled:boolean;providers:{id:string;status:string;reason:string;source:string}[];confirmed_costs:string};
const money=(n:number)=>`$${(n/1000000).toFixed(6)}`;
export default function UsageLedger(){
 const [usage,setUsage]=useState<Usage|null>(null),[cap,setCap]=useState<Capabilities|null>(null),[error,setError]=useState('');
 useEffect(()=>{let active=true;let timer:ReturnType<typeof setTimeout>;let inFlight:AbortController|null=null;async function poll(){const c=new AbortController();inFlight=c;const timeout=setTimeout(()=>c.abort(),15000);try{const [u,p]=await Promise.all(['/api/usage','/api/cost-capabilities'].map(async url=>{const r=await fetch(url,{signal:c.signal});if(!r.ok)throw new Error('Could not refresh spending information');return r.json()}));if(active){setUsage(u);setCap(p);setError('')}}catch{c.abort();if(active)setError('Could not refresh spending information; displayed amounts may be out of date.')}finally{clearTimeout(timeout);if(inFlight===c)inFlight=null}if(active)timer=setTimeout(poll,30000)}poll();return()=>{active=false;inFlight?.abort();clearTimeout(timer)}},[]);
 return <section aria-label="Spending and paid provider capabilities"><h3>Spending and paid providers</h3>
  <p>Paid generation is disabled by default and requires backend opt-in and approval. Estimates and reservations are not confirmed charges or guaranteed invoice limits.</p>
  {usage&&<><p>This month: estimated {money(usage.monthly_estimated_micros)} · reserved exposure {money(usage.monthly_reserved_micros)} · known confirmed for this month's attempts {money(usage.monthly_known_confirmed_micros)}. All-time known confirmed: {money(usage.lifetime_known_confirmed_micros)}. Outstanding across all months: {usage.monthly_unknown_charge_count} charges with unknown amounts. Known confirmed is a subtotal, not a complete invoice.</p>
  {usage.attempts.length>0&&<div><h4>Recent provider attempts</h4>{usage.attempts.map(a=><p key={a.id}>Job #{a.job_id} · {a.provider} {a.category} · {a.status} · estimate {money(a.estimate_micros)} · reserved {money(a.reserved_micros)} · confirmed {a.confirmed_micros===null?'unknown':money(a.confirmed_micros)}</p>)}</div>}</>}
  {cap&&<>{cap.providers.map(p=><p key={p.id}><strong>{p.id}: {p.status}.</strong> {p.reason} <a href={p.source} target="_blank" rel="noreferrer">Provider documentation</a></p>)}<p>{cap.confirmed_costs}</p></>}{error&&<p className="error" role="alert">{error}</p>}
 </section>
}
