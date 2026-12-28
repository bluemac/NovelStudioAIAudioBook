import {test} from 'node:test';
import assert from 'node:assert/strict';
import {build} from 'esbuild';
import {createRequire} from 'node:module';
import {fileURLToPath} from 'node:url';
import {rmSync} from 'node:fs';

test('automatic dialogue submits the current draft and protects newer edits',async()=>{
 const target=fileURLToPath(new URL('./.automatic-dialogue.cjs',import.meta.url));
 try{
  await build({entryPoints:[fileURLToPath(new URL('../src/automaticDialogue.ts',import.meta.url))],outfile:target,bundle:true,platform:'node',format:'cjs',logLevel:'silent'});
  const {automaticDialogueOperation}=createRequire(import.meta.url)(target);
  let text='current draft',selection=1,reloads=0,body;const current={chapterId:()=>3,text:()=>text,selection:()=>selection,hasInvalidDraft:()=>false};
  const draft={scenes:[{id:'one'}]};const result=await automaticDialogueOperation(3,4,draft,false,current,async value=>{body=value;return {chapter_id:3,current_revision:5,dialogue_segments:2,skipped_narration_segments:0}},async()=>{reloads++});
  assert.deepEqual(body,{expected_revision:4,plan:draft,use_local_model:false});assert.equal(result.dialogue_segments,2);assert.equal(reloads,1);
  let resolve;const pending=automaticDialogueOperation(3,5,draft,true,current,()=>new Promise(r=>{resolve=r}),async()=>{reloads++});
  text='new edits';resolve({chapter_id:3,current_revision:6,dialogue_segments:1,skipped_narration_segments:0});
  await assert.rejects(pending,/newer edits were kept/);assert.equal(reloads,1);
  await assert.rejects(automaticDialogueOperation(3,5,draft,true,current,async()=>({chapter_id:3,current_revision:5,dialogue_segments:1,skipped_narration_segments:0}),async()=>{reloads++}),/response was invalid/);
 }finally{rmSync(target,{force:true})}
});
