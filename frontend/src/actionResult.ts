/** Keep a successful mutation distinct from an unsuccessful subsequent refresh. */
export type ActionResult =
  | {status:'complete'}
  | {status:'action_failed';error:unknown}
  | {status:'refresh_failed'};

export function actionFailureMessage(error:unknown):string {
  if(error instanceof TypeError)
    return 'The request failed or the connection was lost. The operation may have completed; refresh and check before retrying.';
  return error instanceof Error ? error.message : String(error);
}

export function mutationErrorMessage(status:number, detail:unknown):string {
  if(status>=500)return `${typeof detail==='string'?`${detail} `:''}The action may have completed; refresh and check before retrying.`;
  return typeof detail==='string'?detail:'Request failed';
}

export class UncertainMutationError extends Error {}
export function isUncertainMutation(error:unknown):boolean {
  return error instanceof TypeError || error instanceof UncertainMutationError;
}

/** Synchronous guard against repeated clicks before React commits busy state. */
export class ActionGate {
  private pending = false;
  begin():boolean { if(this.pending)return false;this.pending=true;return true; }
  end():void { this.pending=false; }
}

export async function runWorkspaceAction(action:()=>Promise<void>, refresh:()=>Promise<void>):Promise<ActionResult> {
  try { await action(); }
  catch (error) { return {status:'action_failed',error}; }
  try { await refresh(); }
  catch { return {status:'refresh_failed'}; }
  return {status:'complete'};
}
