import {test} from 'node:test';
import assert from 'node:assert/strict';
import {build} from 'esbuild';
import {createRequire} from 'node:module';
import {fileURLToPath} from 'node:url';
import {rmSync} from 'node:fs';

test('project creation blocks unsafe retries when the outcome is uncertain',async()=>{
 const target=fileURLToPath(new URL('./.novel-creation-test.cjs',import.meta.url));
 try {
  await build({stdin:{contents:"export * from './novelCreation'; export * from './actionResult';",resolveDir:fileURLToPath(new URL('../src',import.meta.url)),loader:'ts'},outfile:target,bundle:true,platform:'node',format:'cjs',logLevel:'silent'});
  const {createNovelChecked,reconcileNovelCreation,UncertainMutationError}=createRequire(import.meta.url)(target);
  let uncertain=0;const mark=()=>{uncertain++};
  const novel={id:1,title:'A',style:'fantasy',music_path:null,music_metadata:'{}'};
  assert.deepEqual(await createNovelChecked(()=>Promise.resolve(novel),mark),novel);
  await assert.rejects(createNovelChecked(()=>Promise.reject(new Error('Bad title')),mark),/Bad title/);
  assert.equal(uncertain,0);
  await assert.rejects(createNovelChecked(()=>Promise.reject(new TypeError('offline')),mark),/offline/);
  await assert.rejects(createNovelChecked(()=>Promise.reject(new UncertainMutationError('server error')),mark),/server error/);
  await assert.rejects(createNovelChecked(()=>Promise.resolve({id:1}),mark),/response was invalid/);
  assert.equal(uncertain,3);
  let shown=null, cleared=0;
  const publish=value=>{shown=value}, clear=()=>{cleared++};
  await assert.rejects(reconcileNovelCreation(()=>Promise.reject(new Error('offline')),publish,clear),/offline/);
  await assert.rejects(reconcileNovelCreation(()=>Promise.resolve([{id:1}]),publish,clear),/Could not refresh/);
  await assert.rejects(reconcileNovelCreation(()=>Promise.resolve([novel]),publish,clear,[99]),/not yet in the library/);
  assert.equal(cleared,0);assert.equal(shown,null);
  await reconcileNovelCreation(()=>Promise.resolve([novel]),publish,clear,[1]);
  assert.deepEqual(shown,[novel]);assert.equal(cleared,1);
 } finally {rmSync(target,{force:true})}
});
