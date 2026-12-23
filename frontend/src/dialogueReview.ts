/** Narrator can be intentional; these counts flag dialogue for human review. */
export function narratorDialogueCount(value:string):number {
 try{
  const plan:unknown=JSON.parse(value);
  if(!plan||typeof plan!=='object'||!Array.isArray((plan as {scenes?:unknown}).scenes))return 0;
  return (plan as {scenes:unknown[]}).scenes.reduce<number>((total,scene)=>{
   if(!scene||typeof scene!=='object'||!Array.isArray((scene as {segments?:unknown}).segments))return total;
   return total+(scene as {segments:unknown[]}).segments.filter(item=>item&&typeof item==='object'&&(item as {kind?:unknown}).kind==='dialogue'&&typeof (item as {speaker?:unknown}).speaker==='string'&&((item as {speaker:string}).speaker).trim().toLocaleLowerCase()==='narrator').length;
  },0);
 }catch{return 0}
}
