export type Series={id:number;revision:number;template_job_id:number;interval_hours:number;max_occurrences:number;status:string;occurrences:{number:number;job_id:number;status:string}[]};

const object=(value:unknown):value is Record<string,unknown> => !!value && typeof value==='object' && !Array.isArray(value);
const positiveInteger=(value:unknown):value is number => typeof value==='number' && Number.isSafeInteger(value) && value>0;

/** Never replace a previously displayed schedule with malformed response data. */
export function validRecurringSeries(value:unknown):value is Series[] {
 return Array.isArray(value) && value.every(item=>object(item) && positiveInteger(item.id) && positiveInteger(item.revision) && positiveInteger(item.template_job_id)
  && positiveInteger(item.interval_hours) && positiveInteger(item.max_occurrences) && typeof item.status==='string'
  && Array.isArray(item.occurrences) && item.occurrences.every((entry:unknown)=>object(entry) && positiveInteger(entry.number)
   && positiveInteger(entry.job_id) && typeof entry.status==='string'));
}
