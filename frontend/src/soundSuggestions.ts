/** Suggest only exact, unambiguous library-name matches; never infer timing. */
type Scene={sound_effects?:string[];sound_cues?:{asset_id:number}[]};
type Sound={id:number;name:string};
const normalize=(value:string)=>value.normalize('NFKC').trim().replace(/\s+/gu,' ').toLocaleLowerCase();
export function suggestSceneSounds(scenes:Scene[],sounds:Sound[]):{index:number;assetId:number}[]{
 const byName=new Map<string,number[]>();
 for(const sound of sounds){if(!Number.isSafeInteger(sound.id)||sound.id<=0||typeof sound.name!=='string')continue;const name=normalize(sound.name);if(!name)continue;byName.set(name,[...(byName.get(name)||[]),sound.id])}
 const results:{index:number;assetId:number}[]=[];
 scenes.forEach((scene,index)=>{
  const used=new Set((scene.sound_cues||[]).map(cue=>cue.asset_id));let remaining=Math.max(0,8-(scene.sound_cues||[]).length);
  for(const effect of scene.sound_effects||[]){if(!remaining||typeof effect!=='string')continue;const matches=byName.get(normalize(effect));if(!matches||matches.length!==1||used.has(matches[0]))continue;used.add(matches[0]);remaining--;results.push({index,assetId:matches[0]})}
 });
 return results;
}
