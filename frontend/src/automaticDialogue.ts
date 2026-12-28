import {analyzePlanOperation} from './planOperations';
type Current={chapterId:()=>number|null;text:()=>string;selection:()=>number;hasInvalidDraft?:()=>boolean};
type Result={dialogue_segments:number;skipped_narration_segments:number};

/** Submit the current draft once; never replace newer edits after the request. */
export async function automaticDialogueOperation(chapterId:number,revision:number,plan:unknown,useLocalModel:boolean,current:Current,submit:(body:{expected_revision:number;plan:unknown;use_local_model:boolean})=>Promise<unknown>,reload:()=>Promise<void>):Promise<Result>{
 let result:Result|null=null;
 await analyzePlanOperation(chapterId,current,async()=>{
  const value=await submit({expected_revision:revision,plan,use_local_model:useLocalModel});
  if(!value||typeof value!=='object'||(value as {chapter_id?:unknown}).chapter_id!==chapterId||!Number.isSafeInteger((value as {current_revision?:unknown}).current_revision)||Number((value as {current_revision:number}).current_revision)<=revision||!Number.isSafeInteger((value as {dialogue_segments?:unknown}).dialogue_segments)||Number((value as {dialogue_segments:number}).dialogue_segments)<=0||!Number.isSafeInteger((value as {skipped_narration_segments?:unknown}).skipped_narration_segments)||Number((value as {skipped_narration_segments:number}).skipped_narration_segments)<0)throw new Error('The plan may have been saved, but the response was invalid. Reload before retrying.');
  result={dialogue_segments:(value as {dialogue_segments:number}).dialogue_segments,skipped_narration_segments:(value as {skipped_narration_segments:number}).skipped_narration_segments};
 },reload);
 if(!result)throw new Error('Dialogue analysis did not return a result.');
 return result;
}
