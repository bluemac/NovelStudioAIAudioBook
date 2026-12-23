export type Fact={category:string;subject:string;content:string;start_chapter:number;end_chapter:number|null;excerpt:string;source_start:number;source_end:number};
export type Proposal={id:number;revision:number;status:string;accepted_fact_id:number|null;data:Fact};
export type EntitySuggestion={id:number;name:string;category:string;known_from:number;matched:string;match_type:string;score:number;ambiguous:boolean};
export type StoryEntity={id:number;name:string;category:string;known_from:number};
export type LinkedStoryEntity=StoryEntity&{link_id:number};
export type Evidence={chapter_id:number;proposal_id:number;source:{excerpt:string;source_start:number;source_end:number}};
export type CharacterName={id:number;name:string};
const object=(value:unknown):value is Record<string,unknown> => !!value&&typeof value==='object'&&!Array.isArray(value);
const integer=(value:unknown):value is number => typeof value==='number'&&Number.isSafeInteger(value);

export function validProposals(value:unknown):value is Proposal[] {
 return Array.isArray(value)&&value.every(proposal=>{
  if(!object(proposal)||!integer(proposal.id)||proposal.id<=0||!integer(proposal.revision)||proposal.revision<0||typeof proposal.status!=='string'
   ||!(proposal.accepted_fact_id===null||(integer(proposal.accepted_fact_id)&&proposal.accepted_fact_id>0))||!object(proposal.data))return false;
  const fact=proposal.data;
  return ['category','subject','content','excerpt'].every(key=>typeof fact[key]==='string')
   &&integer(fact.start_chapter)&&fact.start_chapter>0
   &&(fact.end_chapter===null||(integer(fact.end_chapter)&&fact.end_chapter>=fact.start_chapter))
   &&integer(fact.source_start)&&fact.source_start>=0&&integer(fact.source_end)&&fact.source_end>fact.source_start;
 });
}

export function validEntitySuggestions(value:unknown):value is EntitySuggestion[] {
 return Array.isArray(value)&&value.every(item=>object(item)&&integer(item.id)&&item.id>0
  &&typeof item.name==='string'&&typeof item.category==='string'&&integer(item.known_from)&&item.known_from>0
  &&typeof item.matched==='string'&&typeof item.match_type==='string'&&typeof item.score==='number'&&Number.isFinite(item.score)
  &&typeof item.ambiguous==='boolean');
}

export function validStoryEntities(value:unknown):value is StoryEntity[] {
 return Array.isArray(value)&&value.every(item=>object(item)&&integer(item.id)&&item.id>0&&typeof item.name==='string'
  &&typeof item.category==='string'&&integer(item.known_from)&&item.known_from>0);
}
export function validLinkedStoryEntities(value:unknown):value is LinkedStoryEntity[] {
 return validStoryEntities(value)&&value.every(item=>{const link=(item as unknown as Record<string,unknown>).link_id;return integer(link)&&link>0});
}
export function validCharacterNames(value:unknown):value is CharacterName[] {
 return Array.isArray(value)&&value.every(item=>object(item)&&integer(item.id)&&item.id>0&&typeof item.name==='string');
}
export function validEvidence(value:unknown):value is Evidence[] {
 return Array.isArray(value)&&value.every(item=>object(item)&&integer(item.chapter_id)&&item.chapter_id>0
  &&integer(item.proposal_id)&&item.proposal_id>0&&object(item.source)&&typeof item.source.excerpt==='string'
  &&integer(item.source.source_start)&&item.source.source_start>=0&&integer(item.source.source_end)&&item.source.source_end>item.source.source_start);
}
