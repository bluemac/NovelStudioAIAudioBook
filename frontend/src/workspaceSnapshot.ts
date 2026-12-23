/** Load a complete view before publishing any of it to the workspace. */
export async function loadWorkspaceSnapshot(
  get:(path:string)=>Promise<any>, novelId:number|null, chapterId:number|null, view:string
) {
  return Promise.all([
    get('/novels'), get('/jobs'), get('/summary'), get('/usage'),
    novelId !== null ? Promise.all([
      get(`/novels/${novelId}/chapters`), get(`/novels/${novelId}/characters`),
      get(`/novels/${novelId}/story-facts`), get(`/novels/${novelId}/sounds`),
      get(`/novels/${novelId}/images`),
      view === 'Story timeline' ? get(`/novels/${novelId}/story-fact-overlaps`) : null,
      view === 'Story timeline' ? get(`/novels/${novelId}/story-fact-decisions`) : null
    ]) : null,
    chapterId !== null ? get(`/chapters/${chapterId}/jobs`) : null
  ]);
}

export type WorkspaceScope = {novelId:number|null; chapterId:number|null; view:string};
export function sameWorkspace(a:WorkspaceScope, b:WorkspaceScope) {
  return a.novelId===b.novelId && a.chapterId===b.chapterId && a.view===b.view;
}

export function sameChapterDraft(a:{title:string;text:string}, b:{title:string;text:string}) {
  return a.title===b.title && a.text===b.text;
}

type ChapterDraftState = {novelId:number|null; selection:number; draft:{title:string;text:string}};
export async function submitChapterDraft(
  submitted:ChapterDraftState, current:()=>ChapterDraftState,
  submit:()=>Promise<unknown>, clear:()=>void
) {
  await submit();
  const latest=current();
  if(latest.novelId===submitted.novelId && latest.selection===submitted.selection &&
     sameChapterDraft(latest.draft,submitted.draft)) clear();
}

/** A late action must not invalidate or publish a refresh for a different view. */
export async function loadCurrentWorkspaceSnapshot(
  get:(path:string)=>Promise<any>, scope:WorkspaceScope, current:()=>WorkspaceScope,
  requests:{start:()=>number; isCurrent:(token:number)=>boolean}
) {
  if(!sameWorkspace(scope,current())) return null;
  const token=requests.start();
  try {
    const result=await loadWorkspaceSnapshot(get,scope.novelId,scope.chapterId,scope.view);
    return requests.isCurrent(token)&&sameWorkspace(scope,current()) ? {result,token} : null;
  } catch(error) {
    if(!requests.isCurrent(token)||!sameWorkspace(scope,current())) return null;
    throw error;
  }
}
