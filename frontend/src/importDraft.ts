/** Portable, user-controlled import drafts. Source text stays in the chosen local file. */
export type ImportDraftSection={sourceIndex:number;title:string;text:string;selected:boolean;joinBefore?:string;joinFrom?:number};
const MAX_DRAFT_BYTES=16*1024*1024;
function count(value:string){return Array.from(value).length}
export function encodeImportDraft(novelId:number,sections:ImportDraftSection[],skippedPages:number[]=[]):string {
 const raw=JSON.stringify({version:1,novelId,sections,skippedPages});
 decodeImportDraft(novelId,raw);
 return raw;
}
export function decodeImportDraft(novelId:number,raw:string):{sections:ImportDraftSection[];skippedPages:number[]} {
 if(typeof raw!=='string'||new TextEncoder().encode(raw).length>MAX_DRAFT_BYTES)throw new Error('The import draft is too large.');
 let value:unknown;try{value=JSON.parse(raw)}catch{throw new Error('The import draft is not valid JSON.')}
 if(!value||typeof value!=='object'||Array.isArray(value))throw new Error('The import draft is invalid.');
 const draft=value as Record<string,unknown>;
 if(draft.version!==1||draft.novelId!==novelId||!Array.isArray(draft.sections)||draft.sections.length<1||draft.sections.length>500)throw new Error('The draft is invalid or belongs to a different novel.');
 const pages=draft.skippedPages===undefined?[]:draft.skippedPages;
 if(!Array.isArray(pages)||pages.length>1000||pages.some((page,index)=>!Number.isSafeInteger(page)||page<1||page>1000||(index>0&&page<=pages[index-1])))throw new Error('The draft has invalid PDF page information.');
 const ids=new Set<number>();let total=0;
 const sections=draft.sections.map((item:unknown)=>{
  if(!item||typeof item!=='object'||Array.isArray(item))throw new Error('The import draft contains an invalid section.');
  const row=item as Record<string,unknown>;
  if(!Number.isSafeInteger(row.sourceIndex)||Number(row.sourceIndex)<0||Number(row.sourceIndex)>1000000||ids.has(Number(row.sourceIndex))||typeof row.title!=='string'||count(row.title)>200||typeof row.text!=='string'||count(row.text)>200000||typeof row.selected!=='boolean'||(row.joinBefore!==undefined&&(typeof row.joinBefore!=='string'||row.joinBefore.length>1000))||(row.joinFrom!==undefined&&(!Number.isSafeInteger(row.joinFrom)||Number(row.joinFrom)<0||Number(row.joinFrom)>1000000)))throw new Error('The import draft contains an invalid section.');
  ids.add(Number(row.sourceIndex));total+=count(row.text);
  return {sourceIndex:Number(row.sourceIndex),title:row.title,text:row.text,selected:false,...(typeof row.joinBefore==='string'?{joinBefore:row.joinBefore}:{}),...(typeof row.joinFrom==='number'?{joinFrom:row.joinFrom}:{})};
 });
 if(total>4000000)throw new Error('The import draft exceeds its text limit.');
 return {sections:sections.map(section=>section.joinFrom!==undefined&&!ids.has(section.joinFrom)?{sourceIndex:section.sourceIndex,title:section.title,text:section.text,selected:false}:section),skippedPages:pages};
}
export {MAX_DRAFT_BYTES};
