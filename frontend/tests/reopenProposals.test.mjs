import {test} from 'node:test';
import assert from 'node:assert/strict';
import {build} from 'esbuild';
import {createRequire} from 'node:module';
import {fileURLToPath} from 'node:url';
import {rmSync} from 'node:fs';
import React from 'react';
import {renderToStaticMarkup} from 'react-dom/server';

test('reviewed proposals offer reopening only when no accepted fact remains',async()=>{
 const target=fileURLToPath(new URL('./.reopen-proposals.cjs',import.meta.url));
 try {
  await build({entryPoints:[fileURLToPath(new URL('../src/ContinuityReview.tsx',import.meta.url))],outfile:target,bundle:true,platform:'node',format:'cjs',external:['react'],logLevel:'silent'});
  const {ReviewedProposals}=createRequire(import.meta.url)(target);
  const proposal=(id,status,accepted_fact_id,excerpt)=>({id,revision:0,status,accepted_fact_id,data:{excerpt}});
  const proposals=[proposal(1,'rejected',null,'A bell rang'),proposal(2,'accepted',null,'A tower fell'),proposal(3,'accepted',5,'Existing fact')];
  const html=renderToStaticMarkup(React.createElement(ReviewedProposals,{proposals,busy:false,onReopen:()=>{}}));
  assert.match(html,/Rejected/);assert.match(html,/Accepted fact removed/);
  assert.equal((html.match(/Reopen review/g)||[]).length,2);
  assert.doesNotMatch(html,/Existing fact/);
 } finally {rmSync(target,{force:true})}
});


test('continuity mutations distinguish an unreadable success from a rejected request',async()=>{
 const target=fileURLToPath(new URL('./.continuity-request.cjs',import.meta.url)),oldFetch=globalThis.fetch;
 try {
  await build({entryPoints:[fileURLToPath(new URL('../src/ContinuityReview.tsx',import.meta.url))],outfile:target,bundle:true,platform:'node',format:'cjs',external:['react'],logLevel:'silent'});
  const {request}=createRequire(import.meta.url)(target);
  globalThis.fetch=async()=>({ok:false,status:400,json:async()=>null});
  await assert.rejects(request('/continuity-proposals/1/reopen',{method:'POST'}),/Continuity request failed/);
  globalThis.fetch=async()=>({ok:false,status:500,json:async()=>({detail:'private'})});
  await assert.rejects(request('/continuity-proposals/1/reopen',{method:'POST'}),/may have completed/);
  globalThis.fetch=async()=>({ok:true,status:200,json:async()=>{throw new SyntaxError('broken')}});
  await assert.rejects(request('/continuity-proposals/1/reopen',{method:'POST'}),/may have completed/);
 } finally {globalThis.fetch=oldFetch;rmSync(target,{force:true})}
});
