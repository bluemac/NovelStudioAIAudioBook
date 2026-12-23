import {test} from 'node:test';
import assert from 'node:assert/strict';
import {build} from 'esbuild';
import {createRequire} from 'node:module';
import {fileURLToPath} from 'node:url';
import {rmSync} from 'node:fs';

test('a completed action is distinguished from a failed refresh',async()=>{
 const target=fileURLToPath(new URL('./.action-result-test.cjs',import.meta.url));
 try {
  await build({entryPoints:[fileURLToPath(new URL('../src/actionResult.ts',import.meta.url))],outfile:target,bundle:true,platform:'node',format:'cjs',logLevel:'silent'});
  const {ActionGate,runWorkspaceAction,actionFailureMessage,mutationErrorMessage}=createRequire(import.meta.url)(target);
  let calls=[];
  let result=await runWorkspaceAction(async()=>{calls.push('action')},async()=>{calls.push('refresh');throw new Error('offline')});
  assert.deepEqual(result,{status:'refresh_failed'});assert.deepEqual(calls,['action','refresh']);
  calls=[];const error=new Error('conflict');
  result=await runWorkspaceAction(async()=>{calls.push('action');throw error},async()=>{calls.push('refresh')});
  assert.equal(result.status,'action_failed');assert.equal(result.error,error);assert.deepEqual(calls,['action']);
  assert.match(actionFailureMessage(new TypeError('failed to fetch')),/may have completed/);
  assert.equal(actionFailureMessage(error),'conflict');
  assert.match(mutationErrorMessage(500,'Output removal failed.'),/Output removal failed.*may have completed/);
  assert.equal(mutationErrorMessage(409,'Revision conflict'),'Revision conflict');
  assert.equal(mutationErrorMessage(400,null),'Request failed');
  const gate=new ActionGate();assert.equal(gate.begin(),true);assert.equal(gate.begin(),false);gate.end();assert.equal(gate.begin(),true);
  assert.deepEqual(await runWorkspaceAction(async()=>{},async()=>{}),{status:'complete'});
 } finally {rmSync(target,{force:true})}
});
