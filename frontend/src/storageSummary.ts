export type Count={bytes:number;files:number;unreadable:number};
export type Summary={categories:Record<string,Count>;total_bytes:number;note:string};
export type PresenceIssue={kind:'image'|'sound'|'music'|'episode';id:number;label:string};
export type Presence={checked:number;unavailable:number;issues:PresenceIssue[];truncated:boolean;issues_truncated:boolean;note:string};

export function validStoragePresence(value:unknown):value is Presence {
 if(!value||typeof value!=='object'||Array.isArray(value))return false;
 const data=value as Record<string,unknown>;
 const count=(v:unknown):v is number=>typeof v==='number'&&Number.isSafeInteger(v)&&v>=0;
 if(!count(data.checked)||data.checked>5000||!count(data.unavailable)||data.unavailable>data.checked||!Array.isArray(data.issues)||data.issues.length>100||data.issues.length>data.unavailable||typeof data.truncated!=='boolean'||typeof data.issues_truncated!=='boolean'||data.issues_truncated!==(data.unavailable>data.issues.length)||typeof data.note!=='string'||data.note.length>5000)return false;
 const seen=new Set<string>();
 for(const item of data.issues){
  if(!item||typeof item!=='object'||Array.isArray(item))return false;
  const row=item as Record<string,unknown>;
  if(typeof row.kind!=='string'||!['image','sound','music','episode'].includes(row.kind)||!count(row.id)||row.id===0||typeof row.label!=='string'||row.label.length>200)return false;
  const key=`${row.kind}:${row.id}`;if(seen.has(key))return false;seen.add(key);
 }
 return true;
}

/** Reject malformed measurements before rendering numeric values. */
export function validStorageSummary(value:unknown):value is Summary {
 if(!value||typeof value!=='object'||Array.isArray(value))return false;
 const data=value as Record<string,unknown>,categories=data.categories;
 const count=(item:unknown)=>typeof item==='number'&&Number.isSafeInteger(item)&&item>=0;
 if(!categories||typeof categories!=='object'||Array.isArray(categories)||!count(data.total_bytes)||typeof data.note!=='string'||data.note.length>5000)return false;
 const entries=Object.entries(categories);
 if(!entries.length||entries.length>20)return false;
 let total=0;
 for(const [name,item] of entries){
  if(!name||name.length>100||!item||typeof item!=='object'||Array.isArray(item))return false;
  const row=item as Record<string,unknown>;
  if(!count(row.bytes)||!count(row.files)||!count(row.unreadable))return false;
  total+=row.bytes as number;
  if(!Number.isSafeInteger(total))return false;
 }
 return total===data.total_bytes;
}
