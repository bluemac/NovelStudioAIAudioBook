import {test} from 'node:test';
import assert from 'node:assert/strict';
import {build} from 'esbuild';
import {createRequire} from 'node:module';
import {fileURLToPath} from 'node:url';
import {rmSync} from 'node:fs';

test('a changed or deleted fact conflicts with its saved draft revision',async()=>{
 const target=fileURLToPath(new URL('./.story-fact-test.cjs',import.meta.url));
 try{
  await build({entryPoints:[fileURLToPath(new URL('../src/storyFactState.ts',import.meta.url))],outfile:target,bundle:true,platform:'node',format:'cjs',logLevel:'silent'});
  const {factDraftConflict,canEditFact}=createRequire(import.meta.url)(target);
  const facts=[{id:1,revision:3},{id:2,revision:7}];
  assert.equal(factDraftConflict(null,0,facts),false);
  assert.equal(factDraftConflict(1,3,facts),false);
  assert.equal(factDraftConflict(1,2,facts),true);
  assert.equal(factDraftConflict(3,0,facts),true);
  assert.equal(factDraftConflict(1,undefined,[{id:1}]),true);
  assert.equal(canEditFact({id:1}),false);
  assert.equal(canEditFact({id:1,revision:0}),true);
 }finally{rmSync(target,{force:true})}
});
