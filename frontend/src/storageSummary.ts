export type Count={bytes:number;files:number;unreadable:number};
export type Summary={categories:Record<string,Count>;total_bytes:number;note:string};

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
