import {test} from 'node:test';
import assert from 'node:assert/strict';
import {build} from 'esbuild';
import {createRequire} from 'node:module';
import {fileURLToPath} from 'node:url';
import {rmSync} from 'node:fs';

test('workspace snapshots publish only when complete and current',async()=>{
 const target=fileURLToPath(new URL('./.workspace-test.cjs',import.meta.url));
 try{
  await build({stdin:{contents:"export * from './workspaceSnapshot'; export * from './latestRequest';",resolveDir:fileURLToPath(new URL('../src',import.meta.url)),loader:'ts'},outfile:target,bundle:true,platform:'node',format:'cjs',logLevel:'silent'});
  const {loadWorkspaceSnapshot,loadCurrentWorkspaceSnapshot,sameChapterDraft,submitChapterDraft,LatestRequest}=createRequire(import.meta.url)(target);
  const guard=new LatestRequest();let publish=null,resolveOld;
  const blocked=new Promise(resolve=>{resolveOld=resolve});
  async function refresh(novel){const token=guard.start();const data=await loadWorkspaceSnapshot(path=>path===`/novels/${novel}/images`&&novel===1?blocked:Promise.resolve(path),novel,novel,'Novel workspace');if(guard.isCurrent(token))publish=data}
  const old=refresh(1);const current=refresh(2);await current;
  assert.equal(publish[4][0],'/novels/2/chapters');
  resolveOld('/novels/1/images');await old;
  assert.equal(publish[4][0],'/novels/2/chapters');
  await assert.rejects(loadWorkspaceSnapshot(path=>path==='/usage'?Promise.reject(new Error('offline')):Promise.resolve(path),2,2,'Novel workspace'),/offline/);
  assert.equal(publish[4][0],'/novels/2/chapters');
  const first={novelId:1,chapterId:1,view:'Novel workspace'};
  const second={novelId:2,chapterId:2,view:'Novel workspace'};
  let selected=first, resolvePending;
  const pending=new Promise(resolve=>{resolvePending=resolve});
  const oldScope=loadCurrentWorkspaceSnapshot(path=>path==='/usage'?pending:Promise.resolve(path),first,()=>selected,guard);
  selected=second;
  let resolveCurrent;
  const currentPending=new Promise(resolve=>{resolveCurrent=resolve});
  const newScope=loadCurrentWorkspaceSnapshot(path=>path==='/usage'?currentPending:Promise.resolve(path),second,()=>selected,guard);
  // An older action finishing after navigation must not invalidate the current request.
  assert.equal(await loadCurrentWorkspaceSnapshot(()=>{throw new Error('old scope was fetched')},first,()=>selected,guard),null);
  resolvePending('/usage');assert.equal(await oldScope,null);
  resolveCurrent('/usage');assert.equal((await newScope).result[4][0],'/novels/2/chapters');
  let rejectOld;
  const failure=new Promise((_resolve,reject)=>{rejectOld=reject});
  selected=first;
  const failing=loadCurrentWorkspaceSnapshot(path=>path==='/usage'?failure:Promise.resolve(path),first,()=>selected,guard);
  selected=second;rejectOld(new Error('obsolete failure'));
  assert.equal(await failing,null);
  await assert.rejects(loadCurrentWorkspaceSnapshot(path=>path==='/usage'?Promise.reject(new Error('current failure')):Promise.resolve(path),second,()=>selected,guard),/current failure/);
  const submitted={title:'Chapter',text:'Original'};
  assert.equal(sameChapterDraft(submitted,{...submitted}),true);
  assert.equal(sameChapterDraft(submitted,{...submitted,text:'New draft'}),false);
  assert.equal(sameChapterDraft(submitted,{...submitted,title:'New title'}),false);
  let state={novelId:1,selection:1,draft:submitted}, finish, cleared=0;
  const wait=new Promise(resolve=>{finish=resolve});
  const importing=submitChapterDraft(state,()=>state,()=>wait,()=>{cleared++});
  state={novelId:1,selection:3,draft:{...submitted}}; // Navigated away and back.
  finish();await importing;assert.equal(cleared,0);
  await submitChapterDraft(state,()=>state,()=>Promise.resolve(),()=>{cleared++});
  assert.equal(cleared,1);
  await assert.rejects(submitChapterDraft(state,()=>state,()=>Promise.reject(new Error('failed')),()=>{cleared++}),/failed/);
  assert.equal(cleared,1);
 }finally{rmSync(target,{force:true})}
});
