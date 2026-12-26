/** Accept only complete updates for the job and chapter associated with this socket. */
export type JobProgress={id:number;chapter_id:number;status:string;stage:string;progress:number;error:string|null;scheduled_at?:string|null};
const statuses=new Set(['queued','running','completed','failed','cancelled','archived','scheduled','paused']);
export function validJobProgress(value:unknown,jobId:number,chapterId:number):value is JobProgress {
 if(!value||typeof value!=='object')return false;
 const item=value as Record<string,unknown>;
 return Number.isSafeInteger(jobId)&&jobId>0&&Number.isSafeInteger(chapterId)&&chapterId>0&&
  item.id===jobId&&item.chapter_id===chapterId&&typeof item.status==='string'&&statuses.has(item.status)&&
  typeof item.stage==='string'&&typeof item.progress==='number'&&Number.isFinite(item.progress)&&item.progress>=0&&item.progress<=100&&
  (item.error===null||typeof item.error==='string')&&
  (item.scheduled_at===undefined||item.scheduled_at===null||typeof item.scheduled_at==='string');
}
/** Ignore late socket messages after polling has already observed an inactive job. */
export function mergeActiveJobProgress(current:JobProgress[],update:JobProgress):JobProgress[]{
 return current.map(job=>job.id===update.id&&['queued','running'].includes(job.status)?update:job);
}
