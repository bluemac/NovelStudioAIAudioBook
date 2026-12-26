import {test} from 'node:test';
import assert from 'node:assert/strict';
import {build} from 'esbuild';
import {createRequire} from 'node:module';
import {fileURLToPath} from 'node:url';
import {rmSync} from 'node:fs';

test('chapter imports block uncertain retries until a validated chapter refresh',async()=>{
 const target=fileURLToPath(new URL('./.chapter-import-test.cjs',import.meta.url));
 try {
  await build({stdin:{contents:"export * from './chapterImportRecovery'; export * from './actionResult';",resolveDir:fileURLToPath(new URL('../src',import.meta.url)),loader:'ts'},outfile:target,bundle:true,platform:'node',format:'cjs',logLevel:'silent'});
  const {guardChapterImport,reconcileChapterImport,validChapter,announceChapterRecovery,UncertainMutationError}=createRequire(import.meta.url)(target);
  const chapter={id:1,number:1,title:'One',text:'Story',status:'imported',plan:null,plan_revision:0};
  let uncertain=0,cleared=0,shown=null;const mark=()=>{uncertain++};
  assert.deepEqual(await guardChapterImport(()=>Promise.resolve(chapter),mark,validChapter),chapter);
  await assert.rejects(guardChapterImport(()=>Promise.reject(new Error('Invalid chapter')),mark,validChapter),/Invalid chapter/);
  assert.equal(uncertain,0);
  await assert.rejects(guardChapterImport(()=>Promise.reject(new TypeError('offline')),mark,validChapter),/offline/);
  await assert.rejects(guardChapterImport(()=>Promise.reject(new UncertainMutationError('server error')),mark,validChapter),/server error/);
  await assert.rejects(guardChapterImport(()=>Promise.resolve({id:1}),mark,validChapter),/response was invalid/);
  assert.equal(uncertain,3);
  const publish=value=>{shown=value},clear=()=>{cleared++};
  await assert.rejects(reconcileChapterImport(()=>Promise.resolve([{id:1}]),publish,clear),/Could not refresh/);
  await assert.rejects(reconcileChapterImport(()=>Promise.reject(new Error('offline')),publish,clear),/offline/);
  await assert.rejects(reconcileChapterImport(()=>Promise.resolve([chapter]),publish,clear,[99]),/not yet in the list/);
  assert.equal(cleared,0);assert.equal(shown,null);
  await reconcileChapterImport(()=>Promise.resolve([chapter]),publish,clear,[1]);
  assert.deepEqual(shown,[chapter]);assert.equal(cleared,1);
  const oldWindow=globalThis.window;let event;try{globalThis.window={dispatchEvent:value=>{event=value}};announceChapterRecovery(7,'token',[1]);assert.equal(event.type,'novelstudio-chapter-recovered');assert.deepEqual(event.detail,{novelId:7,token:'token',resourceIds:[1]})}finally{globalThis.window=oldWindow}
 } finally {rmSync(target,{force:true})}
});
