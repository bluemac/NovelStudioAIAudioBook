/** A lightweight editorial comparison, not a semantic or attribution check. */
export type SourceFidelity = 'matching' | 'different' | 'abridged' | 'unavailable';
export function compareSourceText(source: string, serializedPlan: string): SourceFidelity {
 try {
  const plan: unknown=JSON.parse(serializedPlan);
  if(!plan||typeof plan!=='object'||Array.isArray(plan))return 'unavailable';
  const data=plan as {production_mode?:unknown;scenes?:unknown};
  if(data.production_mode==='abridged')return 'abridged';
  if(data.production_mode!==undefined&&data.production_mode!=='preserve')return 'unavailable';
  if(!Array.isArray(data.scenes)||!data.scenes.length)return 'unavailable';
  const segments:{text:string;kind:string}[]=[];
  for(const scene of data.scenes){
   if(!scene||typeof scene!=='object'||!Array.isArray((scene as {segments?:unknown}).segments))return 'unavailable';
   for(const value of (scene as {segments:unknown[]}).segments){
    if(!value||typeof value!=='object')return 'unavailable';
    const item=value as {text?:unknown;kind?:unknown};
    if(typeof item.text!=='string'||!['narration','dialogue','thought'].includes(String(item.kind)))return 'unavailable';
    segments.push({text:item.text,kind:item.kind as string});
   }
  }
  if(!segments.length)return 'unavailable';
  const normalize=(value:string)=>value.replace(/\s+/gu,' ').trim();
  const original=normalize(source);let cursor=0;let openQuote:string|null=null;let quotedKind:string|null=null;let previousQuoteClosed=false;
  for(let index=0;index<segments.length;index++){
   if(index){if(original[cursor]===' ')cursor++;else if(!previousQuoteClosed&&original[cursor]!=='“'&&original[cursor]!=='"')return 'different'}
   previousQuoteClosed=false;
   const segment=segments[index],part=normalize(segment.text),opening=original[cursor];
   if(openQuote&&segment.kind!==quotedKind)return 'different';
   const closing=opening==='“'?'”':opening==='"'?'"':null;
   const omit=!openQuote&&(segment.kind==='dialogue'||segment.kind==='thought')&&closing!==null&&!part.startsWith(opening);
   if(omit){cursor++;if(original[cursor]===' ')cursor++;openQuote=closing;quotedKind=segment.kind}
   if(!original.startsWith(part,cursor))return 'different';
   cursor+=part.length;
   if(openQuote&&original[cursor]===' '&&original[cursor+1]===openQuote)cursor++;
   if(openQuote&&original[cursor]===openQuote){cursor++;openQuote=null;quotedKind=null;previousQuoteClosed=true}
  }
  return cursor===original.length&&!openQuote?'matching':'different';
 }catch{return 'unavailable'}
}
