import {isUncertainMutation,UncertainMutationError} from './actionResult';

export type CreatedNovel = {id:number;title:string;style:string;music_path:string|null;music_metadata:string};

export function isCreatedNovel(value:unknown):value is CreatedNovel {
 if(!value||typeof value!=='object')return false;
 const novel=value as Record<string,unknown>;
 return Number.isSafeInteger(novel.id) && (novel.id as number)>0 &&
  typeof novel.title==='string' && typeof novel.style==='string' &&
  (novel.music_path===null||typeof novel.music_path==='string') && typeof novel.music_metadata==='string';
}

/** Distinguish a definite rejection from an outcome that needs reconciliation. */
export async function createNovelChecked(submit:()=>Promise<unknown>, onUncertain:()=>void):Promise<CreatedNovel> {
 try {
  const result=await submit();
  if(!isCreatedNovel(result)) throw new UncertainMutationError('The project may have been created, but its response was invalid. Refresh the library before retrying.');
  return result;
 } catch(error) {
  if(isUncertainMutation(error)) onUncertain();
  throw error;
 }
}

/** Only release the retry guard after an explicit, valid library refresh. */
export async function reconcileNovelCreation(load:()=>Promise<unknown>, publish:(novels:CreatedNovel[])=>void, clear:()=>void, expectedIds:number[] = []) {
 const result=await load();
 if(!Array.isArray(result)||!result.every(isCreatedNovel)) throw new Error('Could not refresh the library');
 if(!expectedIds.every(id=>result.some(novel=>novel.id===id)))throw new Error('The created project is not yet in the library');
 publish(result);
 clear();
}
