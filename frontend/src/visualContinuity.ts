/** Suggest only chapter-valid, explicitly named visual facts for user review. */
type Fact={category:string;subject:string;content:string;start_chapter:number;end_chapter:number|null};
type Scene={characters?:string[];visual_prompt:string};
export type ChapterAlias={name:string;alias:string;known_from:number;entity_known_from:number};
const visualCategories=new Set(['appearance','clothing','injury','weapon']);
const normalized=(value:string)=>value.normalize('NFKC').trim().replace(/\s+/gu,' ').toLocaleLowerCase();
const word=/[\p{L}\p{N}_]/u;
export function chapterAliasOwners(aliases:ChapterAlias[],chapterNumber:number):Map<string,Set<string>>{
 const owners=new Map<string,Set<string>>();
 if(!Array.isArray(aliases)||!Number.isSafeInteger(chapterNumber)||chapterNumber<1)return owners;
 for(const link of aliases){
  if(!link||typeof link.name!=='string'||typeof link.alias!=='string'||!Number.isSafeInteger(link.known_from)||!Number.isSafeInteger(link.entity_known_from)||link.known_from<1||link.entity_known_from<1||link.known_from>chapterNumber||link.entity_known_from>chapterNumber)continue;
  const name=normalized(link.name),alias=normalized(link.alias);if(!name||!alias||name===alias)continue;
  if(!owners.has(alias))owners.set(alias,new Set());owners.get(alias)!.add(name);
 }
 return owners;
}
function containsDetail(prompt:string,detail:string):boolean {
 let start=0;
 while(start<prompt.length){
  const index=prompt.indexOf(detail,start);if(index<0)return false;
  const before=prompt[index-1],after=prompt[index+detail.length];
  if((!before||!word.test(before))&&(!after||!word.test(after)))return true;
  start=index+1;
 }
 return false;
}
export function suggestVisualContinuity(scenes:Scene[],facts:Fact[],chapterNumber:number,aliases:ChapterAlias[]=[]):{index:number;text:string}[]{
 if(!Array.isArray(scenes)||!Array.isArray(facts)||!Number.isSafeInteger(chapterNumber)||chapterNumber<1)return [];
 const bySubject=new Map<string,Fact[]>();
 const aliasOwners=chapterAliasOwners(aliases,chapterNumber), aliasesByOwner=new Map<string,Set<string>>();
 for(const [alias,owners] of aliasOwners)for(const name of owners){if(!aliasesByOwner.has(name))aliasesByOwner.set(name,new Set());aliasesByOwner.get(name)!.add(alias)}
 for(const fact of facts){
  if(!fact||!visualCategories.has(fact.category)||typeof fact.subject!=='string'||typeof fact.content!=='string'||!fact.content.trim()||!Number.isSafeInteger(fact.start_chapter)||fact.start_chapter>chapterNumber||fact.start_chapter<1||(fact.end_chapter!==null&&(!Number.isSafeInteger(fact.end_chapter)||fact.end_chapter<chapterNumber)))continue;
  const subject=normalized(fact.subject);if(!subject)continue;
  const existing=bySubject.get(subject);if(existing)existing.push(fact);else bySubject.set(subject,[fact]);
 }
 const result:{index:number;text:string}[]=[];
 scenes.forEach((scene,index)=>{
  if(!scene||typeof scene.visual_prompt!=='string'||!Array.isArray(scene.characters))return;
  const names=new Set(scene.characters.filter(name=>typeof name==='string').map(normalized).filter(Boolean));
  const included=new Set<string>();let prompt=scene.visual_prompt;let added=0;
  for(const name of names){
   const subjects=new Set([name]), owners=aliasOwners.get(name);
   if(owners?.size===1){const owner=[...owners][0];subjects.add(owner);for(const alias of aliasesByOwner.get(owner)||[])if(aliasOwners.get(alias)?.size===1)subjects.add(alias)}
   for(const alias of aliasesByOwner.get(name)||[])if(aliasOwners.get(alias)?.size===1)subjects.add(alias);
   for(const subject of subjects)for(const fact of bySubject.get(subject)||[]){
   if(added>=10)break;
   const detail=`${fact.subject.trim()}: ${fact.content.trim()}`;const key=normalized(detail);
   if(included.has(key)||containsDetail(normalized(prompt),key)||prompt.length+detail.length+2>8000)continue;
   included.add(key);result.push({index,text:detail});prompt+=`; ${detail}`;added++;
   }
  }
 });
 return result;
}
