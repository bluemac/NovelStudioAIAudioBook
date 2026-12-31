/** Guards the result of a plan request against navigation and newer edits. */
type PlanRevision = {current_revision:number;plan:unknown};
type Current = {chapterId:()=>number|null; text:()=>string; selection:()=>number; hasInvalidDraft?:()=>boolean};

function validRevision(value:unknown, allowEmpty=false):value is PlanRevision {
  if (!value || typeof value !== 'object' || Array.isArray(value)) return false;
  const data=value as Record<string,unknown>;
  return typeof data.current_revision==='number' && Number.isSafeInteger(data.current_revision)
    && data.current_revision>=0 && ((allowEmpty && data.plan===null) ||
      (!!data.plan && typeof data.plan==='object' && !Array.isArray(data.plan)
        && Array.isArray((data.plan as {scenes?:unknown}).scenes)));
}

export async function savePlanOperation(
  chapterId:number, text:string, revision:number, parsed:unknown,
  current:Current, save:(chapterId:number, revision:number, plan:unknown)=>Promise<PlanRevision>,
  setRevision:(revision:number)=>void, apply:(plan:unknown)=>void
):Promise<number> {
  const selection=current.selection();
  const result=await save(chapterId,revision,parsed);
  if(current.chapterId()!==chapterId || current.selection()!==selection)
    throw new Error('The previous chapter was saved, but the selection changed. Review the current chapter before generating.');
  if(!validRevision(result))
    throw new Error('The plan may have been saved, but the response was invalid. Keep your draft and reload the saved plan before retrying.');
  // The earlier save advanced the server revision even if local edits changed.
  setRevision(result.current_revision);
  if(current.text()!==text)
    throw new Error('The earlier plan was saved. Your newer edits are still unsaved; save them before generating.');
  apply(result.plan);
  return result.current_revision;
}

export async function reloadPlanOperation(
  chapterId:number, text:string, current:Current,
  load:(chapterId:number)=>Promise<PlanRevision>, apply:(state:PlanRevision)=>void, canApply?:()=>boolean
):Promise<void> {
  const selection=current.selection();
  const result=await load(chapterId);
  if(current.chapterId()!==chapterId || current.selection()!==selection)return;
  if(current.text()!==text||(canApply&&!canApply()))
    throw new Error('The plan changed while loading; your edits were kept. Reload again to discard them.');
  if(!validRevision(result,true))
    throw new Error('The saved plan response was invalid; your draft was kept.');
  apply(result);
}

/** Keep edits made during analysis, which may have persisted a new server revision. */
export async function analyzePlanOperation(
  chapterId:number, current:Current, analyze:()=>Promise<unknown>, reload:()=>Promise<void>
):Promise<void> {
  const text=current.text(),selection=current.selection();
  await analyze();
  if(current.chapterId()!==chapterId||current.selection()!==selection)
    throw new Error('Analysis completed for the previous chapter. Review its saved plan before continuing.');
  if(current.text()!==text||current.hasInvalidDraft?.())
    throw new Error('Analysis completed, but your newer edits were kept. Copy your draft before reloading the new saved plan.');
  await reload();
}

/** Reuse a clean revision so estimate review does not invalidate its allocation. */
export async function revisionForEpisodeEstimate(dirty:boolean, invalid:boolean, revision:number, save:()=>Promise<number>):Promise<number> {
  if(invalid)throw new Error('Complete or discard the unfinished timeline number before estimating.');
  return dirty ? await save() : revision;
}
