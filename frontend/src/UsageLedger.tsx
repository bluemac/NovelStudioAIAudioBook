import React,{useEffect,useState} from 'react';
type Attempt={id:number;job_id:number;provider:string;category:string;status:string;estimate_micros:number;reserved_micros:number;confirmed_micros:number|null;reviewed_at:string|null};
type Standalone={kind:'voice_preview'|'director';id:string;status:string;estimate_micros:number;reviewed_at:string|null};
type Reservation={id:number;job_id:number;provider:string;category:string;amount_micros:number;reviewed_at:string|null;linked_attempt_id:number|null};
type Usage={monthly_estimated_micros:number;monthly_reserved_micros:number;monthly_known_confirmed_micros:number;monthly_unknown_charge_count:number;lifetime_known_confirmed_micros:number;attempts:Attempt[];standalone_attempts:Standalone[];reservations:Reservation[]};
type Capabilities={paid_enabled:boolean;providers:{id:string;status:string;reason:string;source:string}[];confirmed_costs:string};
const money=(n:number)=>`$${(n/1000000).toFixed(6)}`;
export default function UsageLedger(){
 const [usage,setUsage]=useState<Usage|null>(null),[cap,setCap]=useState<Capabilities|null>(null),[error,setError]=useState(''),[busy,setBusy]=useState(false),[revision,setRevision]=useState(0);
 useEffect(()=>{let active=true;let timer:ReturnType<typeof setTimeout>;let inFlight:AbortController|null=null;async function poll(){const c=new AbortController();inFlight=c;const timeout=setTimeout(()=>c.abort(),15000);try{const [u,p]=await Promise.all(['/api/usage','/api/cost-capabilities'].map(async url=>{const r=await fetch(url,{signal:c.signal});if(!r.ok)throw new Error('Could not refresh spending information');return r.json()}));if(active){setUsage(u);setCap(p);setError('')}}catch{c.abort();if(active)setError('Could not refresh spending information; displayed amounts may be out of date.')}finally{clearTimeout(timeout);if(inFlight===c)inFlight=null}if(active)timer=setTimeout(poll,30000)}poll();return()=>{active=false;inFlight?.abort();clearTimeout(timer)}},[revision]);
 async function review(kind:string,id:number|string){
  if(busy||!window.confirm('Have you checked this request and its billing with the provider? Reviewing an older estimate removes it from the current monthly reservation total; the actual charge remains unknown and provider invoices may still include it.'))return;
  setBusy(true);setError('');try{
   const response=await fetch(`/api/usage/exposure/${encodeURIComponent(kind)}/${encodeURIComponent(String(id))}/review`,{method:'POST',headers:{'Content-Type':'application/json'},body:JSON.stringify({checked_provider:true})});
   if(!response.ok){const body=await response.json().catch(()=>null);throw new Error(typeof body?.detail==='string'?body.detail:'Could not review this exposure.')}
   setRevision(value=>value+1);
  }catch(e){setError(e instanceof Error?e.message:'Could not review this exposure.')}finally{setBusy(false)}
 }
 return <section aria-label="Spending and paid provider capabilities"><h3>Spending and paid providers</h3>
  <p>Paid generation is disabled by default and requires backend opt-in and approval. Estimates and reservations are not confirmed charges or guaranteed invoice limits.</p>
  <p>After checking provider billing, you can mark an unknown exposure reviewed. Reviewed estimates from prior months no longer count against the current monthly reservation; current-month estimates still count. Review does not confirm the charge.</p>
  {usage&&<><p>This month: estimated {money(usage.monthly_estimated_micros)} · reserved exposure {money(usage.monthly_reserved_micros)} · known confirmed for this month's attempts {money(usage.monthly_known_confirmed_micros)}. All-time known confirmed: {money(usage.lifetime_known_confirmed_micros)}. Across all months: {usage.monthly_unknown_charge_count} charges with unknown amounts, including reviewed estimates. Known confirmed is a subtotal, not a complete invoice.</p>
  {usage.attempts.length>0&&<div><h4>Provider attempts (oldest unresolved first)</h4>{usage.attempts.map(a=><p key={a.id}>Job #{a.job_id} · {a.provider} {a.category} · {a.status} · estimate {money(a.estimate_micros)} · reserved {money(a.reserved_micros)} · confirmed {a.confirmed_micros===null?'unknown':money(a.confirmed_micros)} {a.confirmed_micros===null&&(a.reviewed_at?'· reviewed':<button type="button" className="secondary" disabled={busy} onClick={()=>review('attempt',a.id)}>Mark reviewed</button>)}</p>)}</div>}
  {(usage.standalone_attempts||[]).length>0&&<div><h4>Analysis and voice previews (oldest unresolved first)</h4>{usage.standalone_attempts.map(a=><p key={`${a.kind}:${a.id}`}>{a.kind==='director'?'Director analysis':'Voice preview'} · {a.status} · estimate {money(a.estimate_micros)} · charge unknown {a.reviewed_at?'· reviewed':<button type="button" className="secondary" disabled={busy} onClick={()=>review(a.kind,a.id)}>Mark reviewed</button>}</p>)}</div>}
  {(usage.reservations||[]).some(a=>a.linked_attempt_id===null)&&<div><h4>Legacy reservations</h4>{usage.reservations.filter(a=>a.linked_attempt_id===null).map(a=><p key={a.id}>Job #{a.job_id} · {a.provider} {a.category} · estimate {money(a.amount_micros)} · charge unknown {a.reviewed_at?'· reviewed':<button type="button" className="secondary" disabled={busy} onClick={()=>review('reservation',a.id)}>Mark reviewed</button>}</p>)}</div>}</>}
  {cap&&<>{cap.providers.map(p=><p key={p.id}><strong>{p.id}: {p.status}.</strong> {p.reason} <a href={p.source} target="_blank" rel="noreferrer">Provider documentation</a></p>)}<p>{cap.confirmed_costs}</p></>}{error&&<p className="error" role="alert">{error}</p>}
 </section>;
}
