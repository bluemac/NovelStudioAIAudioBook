import {isUncertainMutation,UncertainMutationError} from './actionResult';

export type ChapterSummary={id:number;number:number;title:string;text:string;status:string;plan:string|null;plan_revision:number};
export function validChapter(value:unknown):value is ChapterSummary {
 if(!value||typeof value!=='object')return false;
 const chapter=value as Record<string,unknown>;
 return Number.isSafeInteger(chapter.id)&&(chapter.id as number)>0 &&
  Number.isSafeInteger(chapter.number)&&(chapter.number as number)>0 &&
  Number.isSafeInteger(chapter.plan_revision)&&(chapter.plan_revision as number)>=0 &&
  typeof chapter.title==='string' && typeof chapter.text==='string' && typeof chapter.status==='string' &&
  (chapter.plan===null||typeof chapter.plan==='string');
}

export async function guardChapterImport<T>(submit:()=>Promise<T>, onUncertain:()=>void, valid:(value:T)=>boolean):Promise<T> {
 try {
  const result=await submit();
  if(!valid(result))throw new UncertainMutationError('The import may have completed, but its response was invalid. Refresh chapters before retrying.');
  return result;
 } catch(error) {if(isUncertainMutation(error))onUncertain();throw error}
}

export async function reconcileChapterImport(load:()=>Promise<unknown>, publish:(chapters:ChapterSummary[])=>void, clear:()=>void, expectedIds:number[] = []) {
 const chapters=await load();
 if(!Array.isArray(chapters)||!chapters.every(validChapter))throw new Error('Could not refresh chapters');
 if(!expectedIds.every(id=>chapters.some(chapter=>chapter.id===id)))throw new Error('The imported chapters are not yet in the list');
 publish(chapters);clear();
}

/** Notify an open in-memory chapter preview after receipt recovery. */
export function announceChapterRecovery(novelId:number,token:string,resourceIds:number[]|null) {
 try{window.dispatchEvent(new CustomEvent('novelstudio-chapter-recovered',{detail:{novelId,token,resourceIds}}))}catch{}
}
