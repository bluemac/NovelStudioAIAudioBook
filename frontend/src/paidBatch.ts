import {validPaidEpisodeEstimate,type PaidEpisodeEstimate} from './paidEstimate';
import {newCreationToken,readPendingCreations,submitPersistedCreation,type StorageLike} from './pendingCreation';
import {UncertainMutationError} from './actionResult';

export type BatchChapter={id:number;title:string;plan_revision:number};
export type BatchAnimation={mode:'cinematic'|'full';seconds:number;budgetMicros:number};
type AnimationEstimate={estimate_token:string;estimated_cost_micros:number;estimated_seconds:number;generation_available:boolean;allocations:{scene_index:number;priority:number;allocated_seconds:number;clips:number[];partial:boolean}[]};
export type BatchItem={chapter:BatchChapter;estimate:PaidEpisodeEstimate;animation?:{request:BatchAnimation;estimate:AnimationEstimate}};
export type BatchQuote={items:BatchItem[];total:number;reserved:number;limit:number|null};

function validAnimation(value:unknown,chapter:BatchChapter,request:BatchAnimation):value is AnimationEstimate {
 if(!value||typeof value!=='object'||Array.isArray(value))return false;
 const x=value as Record<string,unknown>;
 const number=(v:unknown):v is number=>typeof v==='number'&&Number.isFinite(v)&&v>=0;
 const amount=(v:unknown):v is number=>number(v)&&Number.isSafeInteger(v);
 if(x.mode!==request.mode||x.plan_revision!==chapter.plan_revision||typeof x.estimate_token!=='string'||!/^[0-9a-f]{64}$/.test(x.estimate_token)||typeof x.generation_available!=='boolean'||!number(x.estimated_seconds)||!amount(x.estimated_cost_micros)||!Array.isArray(x.allocations)||!x.allocations.length||x.allocations.length>100)return false;
 let seconds=0,cost=0;const scenes=new Set<string>(),indices=new Set<number>();
 for(const entry of x.allocations){
  if(!entry||typeof entry!=='object'||Array.isArray(entry))return false;const a=entry as Record<string,unknown>;
  if(typeof a.scene_id!=='string'||!a.scene_id||scenes.has(a.scene_id)||!amount(a.scene_index)||indices.has(a.scene_index)||!amount(a.priority)||a.priority>10||!number(a.allocated_seconds)||!a.allocated_seconds||!amount(a.estimated_cost_micros)||typeof a.partial!=='boolean'||!Array.isArray(a.clips)||!a.clips.length||a.clips.length>20||!a.clips.every(clip=>clip===6||clip===10)||a.clips.reduce((sum,clip)=>sum+clip,0)!==a.allocated_seconds||(a.continuation!==undefined&&a.continuation!=='previous_frame'))return false;
  scenes.add(a.scene_id);indices.add(a.scene_index);seconds+=a.allocated_seconds;cost+=a.estimated_cost_micros;
 }
 return Number.isSafeInteger(cost)&&cost===x.estimated_cost_micros&&cost<=request.budgetMicros&&Math.abs(seconds-x.estimated_seconds)<0.000001&&seconds<=request.seconds+0.000001;
}

/** All estimates are for saved revisions. No paid requests occur here. */
export async function estimatePaidBatch(chapters:BatchChapter[],provider:string,storage:StorageLike,
  load:(chapterId:number,animation?:BatchAnimation)=>Promise<unknown>,maxImages:number,
  animation?:BatchAnimation,loadAnimation?:(chapter:BatchChapter,request:BatchAnimation)=>Promise<unknown>):Promise<BatchQuote>{
 if(!chapters.length||chapters.length>20||new Set(chapters.map(c=>c.id)).size!==chapters.length)throw new Error('Select between one and 20 different chapters.');
 if(!Number.isSafeInteger(maxImages)||maxImages<0||maxImages>1000||chapters.some(c=>!Number.isSafeInteger(c.id)||c.id<=0||!Number.isSafeInteger(c.plan_revision)||c.plan_revision<0||typeof c.title!=='string'))throw new Error('The selected chapters or image limit are invalid; refresh and review them.');
 if(animation&&(!['cinematic','full'].includes(animation.mode)||!Number.isFinite(animation.seconds)||animation.seconds<=0||animation.seconds>3600||!Number.isSafeInteger(animation.budgetMicros)||animation.budgetMicros<=0||animation.budgetMicros>1000000000000||!loadAnimation))throw new Error('Enter valid per-episode animation limits.');
 const pending=readPendingCreations(storage);
 if(chapters.some(chapter=>pending[`episode-job:${chapter.id}`]))throw new Error('A selected chapter has a pending request; open that episode and resolve it first.');
 const items:BatchItem[]=[];let total=0,reserved=0,limit:number|null=null;
 for(const chapter of chapters){
  const animationValue=animation&&loadAnimation?await loadAnimation(chapter,animation):undefined;
  if(animation&&animationValue&&typeof animationValue==='object'&&'allocations' in animationValue&&Array.isArray(animationValue.allocations)&&animationValue.allocations.length===0)throw new Error(`No animation fits the limits for ${chapter.title}; adjust the scene prompts, priorities, or per-episode limits.`);
  if(animation&&(!validAnimation(animationValue,chapter,animation)))throw new Error(`The animation estimate for ${chapter.title} is invalid or the saved plan changed.`);
  const value=await load(chapter.id,animation);
  if(!validPaidEpisodeEstimate(value,provider,chapter.plan_revision))throw new Error(`The estimate for ${chapter.title} is invalid or the saved plan changed.`);
  if(animation&&(!validAnimation(animationValue,chapter,animation)||!value.paid_required||value.video_estimated_micros!==animationValue.estimated_cost_micros))throw new Error(`The animation cost for ${chapter.title} changed; review the batch again.`);
  if(value.image_count>maxImages)throw new Error(`${chapter.title} may require more images than the selected per-episode limit.`);
  total+=value.estimated_paid_total_micros;reserved=Math.max(reserved,value.monthly_reserved_micros);
  if(!Number.isSafeInteger(total))throw new Error('The combined estimate is too large.');
  if(value.paid_required){if(limit!==null&&limit!==value.monthly_limit_micros)throw new Error('Budget settings changed; review the estimates again.');limit=value.monthly_limit_micros}
  items.push({chapter,estimate:value,...(animation&&validAnimation(animationValue,chapter,animation)?{animation:{request:animation,estimate:animationValue}}:{})});
 }
 if(limit!==null&&reserved+total>limit)throw new Error('The combined estimates exceed the available monthly reservation.');
 return {items,total,reserved,limit};
}

/** Queue one idempotent episode at a time. Stop on the first uncertain result. */
export async function queuePaidBatch(quote:BatchQuote,storage:StorageLike,options:Record<string,unknown>,
 submit:(chapterId:number,body:Record<string,unknown>,key:string)=>Promise<unknown>,
 onQueued:(chapterId:number)=>void,onUncertain:(chapterId:number)=>void):Promise<void>{
 if(quote.items.some(item=>item.animation&&!item.animation.estimate.generation_available))throw new Error('Animation is not enabled or configured; review the batch again.');
 for(const {chapter,estimate,animation} of quote.items){
  const label=`episode-job:${chapter.id}`;
  const body={...options,animation_mode:animation?.request.mode||'economy',
    ...(animation?{max_animated_seconds:animation.request.seconds,max_animation_cost_micros:animation.request.budgetMicros,animation_estimate_token:animation.estimate.estimate_token}:{}),expected_plan_revision:chapter.plan_revision,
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
