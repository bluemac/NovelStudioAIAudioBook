/** Treat a removed or newer fact as a conflict without discarding its draft. */
import {hasRevision} from './settingsRevision';

export function canEditFact(value:unknown):boolean {
  if (!value || typeof value !== 'object' || !hasRevision(value)) return false;
  const id=(value as {id?:unknown}).id;
  return typeof id==='number' && Number.isSafeInteger(id) && id>0;
}

export function factDraftConflict(factId:number|null, revision:number, facts:{id:number;revision:number}[]):boolean {
  return factId !== null && (!Number.isSafeInteger(revision) || revision < 0 || !facts.some(fact=>canEditFact(fact) && fact.id===factId && fact.revision===revision));
}
