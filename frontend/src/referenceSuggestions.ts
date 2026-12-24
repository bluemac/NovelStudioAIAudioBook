/** Suggestions only: never replace an existing asset or pick among ambiguities. */
type Scene={characters?:string[];segments:{kind:string;speaker:string}[];image_asset_id?:number|null;reference_item_id?:number|null};
type Reference={id:number;character_name:string};
const normalized=(value:string)=>value.normalize('NFKC').trim().replace(/\s+/g,' ').toLocaleLowerCase();
export function suggestSceneReferences(scenes:Scene[],references:Reference[]):{index:number;referenceId:number}[] {
 const results:{index:number;referenceId:number}[]=[];
 scenes.forEach((scene,index)=>{
  if(scene.image_asset_id!=null||scene.reference_item_id!=null)return;
  const names=new Set([...(scene.characters||[]),...scene.segments.filter(segment=>['dialogue','thought'].includes(segment.kind)).map(segment=>segment.speaker)]
   .map(normalized).filter(name=>name&&name!=='narrator'));
  if(names.size!==1)return;
  const name=[...names][0];
  const candidates=references.filter(ref=>ref&&Number.isSafeInteger(ref.id)&&ref.id>0&&typeof ref.character_name==='string'&&normalized(ref.character_name)===name);
  if(candidates.length===1)results.push({index,referenceId:candidates[0].id});
 });
 return results;
}
