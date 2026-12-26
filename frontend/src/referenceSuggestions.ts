/** Suggestions only: never replace an existing asset or pick among ambiguities. */
import {chapterAliasOwners,type ChapterAlias} from './visualContinuity.ts';
type Scene={characters?:string[];segments:{kind:string;speaker:string}[];image_asset_id?:number|null;reference_item_id?:number|null};
type Reference={id:number;character_name:string};
const normalized=(value:string)=>value.normalize('NFKC').trim().replace(/\s+/g,' ').toLocaleLowerCase();
export function suggestSceneReferences(scenes:Scene[],references:Reference[],aliases:ChapterAlias[]=[],chapterNumber=0):{index:number;referenceId:number}[] {
 const results:{index:number;referenceId:number}[]=[];
 const owners=chapterAliasOwners(aliases,chapterNumber);
 scenes.forEach((scene,index)=>{
  if(scene.image_asset_id!=null||scene.reference_item_id!=null)return;
  const names=new Set([...(scene.characters||[]),...scene.segments.filter(segment=>['dialogue','thought'].includes(segment.kind)).map(segment=>segment.speaker)]
   .map(normalized).filter(name=>name&&name!=='narrator'));
  const resolved=new Set<string>();
  for(const name of names){const candidates=owners.get(name);if(candidates&&candidates.size!==1)return;resolved.add(candidates?[...candidates][0]:name)}
  if(resolved.size!==1)return;
  const name=[...resolved][0];
  const candidates=references.filter(ref=>ref&&Number.isSafeInteger(ref.id)&&ref.id>0&&typeof ref.character_name==='string'&&normalized(ref.character_name)===name);
  if(candidates.length===1)results.push({index,referenceId:candidates[0].id});
 });
 return results;
}
