import {validPaidEpisodeEstimate,type PaidEpisodeEstimate} from './paidEstimate';
import {newCreationToken,readPendingCreations,submitPersistedCreation,type StorageLike} from './pendingCreation';
import {UncertainMutationError} from './actionResult';

export type BatchChapter={id:number;title:string;plan_revision:number};
export type BatchItem={chapter:BatchChapter;estimate:PaidEpisodeEstimate};
export type BatchQuote={items:BatchItem[];total:number;reserved:number;limit:number|null};

/** All estimates are for saved revisions. No paid requests occur here. */
export async function estimatePaidBatch(chapters:BatchChapter[],provider:string,storage:StorageLike,
  load:(chapterId:number)=>Promise<unknown>,maxImages:number):Promise<BatchQuote>{
 if(!chapters.length||chapters.length>20||new Set(chapters.map(c=>c.id)).size!==chapters.length)throw new Error('Select between one and 20 different chapters.');
 if(!Number.isSafeInteger(maxImages)||maxImages<0||maxImages>1000||chapters.some(c=>!Number.isSafeInteger(c.id)||c.id<=0||!Number.isSafeInteger(c.plan_revision)||c.plan_revision<0||typeof c.title!=='string'))throw new Error('The selected chapters or image limit are invalid; refresh and review them.');
 const pending=readPendingCreations(storage);
 if(chapters.some(chapter=>pending[`episode-job:${chapter.id}`]))throw new Error('A selected chapter has a pending request; open that episode and resolve it first.');
 const items:BatchItem[]=[];let total=0,reserved=0,limit:number|null=null;
 for(const chapter of chapters){
  const value=await load(chapter.id);
  if(!validPaidEpisodeEstimate(value,provider,chapter.plan_revision))throw new Error(`The estimate for ${chapter.title} is invalid or the saved plan changed.`);
  if(value.image_count>maxImages)throw new Error(`${chapter.title} may require more images than the selected per-episode limit.`);
  total+=value.estimated_paid_total_micros;reserved=Math.max(reserved,value.monthly_reserved_micros);
  if(!Number.isSafeInteger(total))throw new Error('The combined estimate is too large.');
  if(value.paid_required){if(limit!==null&&limit!==value.monthly_limit_micros)throw new Error('Budget settings changed; review the estimates again.');limit=value.monthly_limit_micros}
  items.push({chapter,estimate:value});
 }
 if(limit!==null&&reserved+total>limit)throw new Error('The combined estimates exceed the available monthly reservation.');
 return {items,total,reserved,limit};
}

/** Queue one idempotent episode at a time. Stop on the first uncertain result. */
export async function queuePaidBatch(quote:BatchQuote,storage:StorageLike,options:Record<string,unknown>,
 submit:(chapterId:number,body:Record<string,unknown>,key:string)=>Promise<unknown>,
 onQueued:(chapterId:number)=>void,onUncertain:(chapterId:number)=>void):Promise<void>{
 for(const {chapter,estimate} of quote.items){
  const label=`episode-job:${chapter.id}`;
  const body={...options,animation_mode:'economy',expected_plan_revision:chapter.plan_revision,
    paid_confirmed:estimate.paid_required,approved_estimate_token:estimate.paid_required?estimate.estimate_token:null,
    max_cost:estimate.paid_required?(estimate.estimated_paid_total_micros/1000000).toFixed(6):'0'};
  await submitPersistedCreation(storage,label,label,newCreationToken(),async key=>{
   const result=await submit(chapter.id,body,key);
   if(!result||typeof result!=='object'||!('id' in result)||!Number.isSafeInteger(result.id)||Number(result.id)<=0||!('chapter_id' in result)||result.chapter_id!==chapter.id)
    throw new UncertainMutationError('The episode response was invalid. Open that chapter and check the request before retrying.');
   return result;
  },()=>onUncertain(chapter.id));
  onQueued(chapter.id);
 }
}
