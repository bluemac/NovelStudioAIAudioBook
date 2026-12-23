import {test} from 'node:test';
import assert from 'node:assert/strict';
import {build} from 'esbuild';
import {createRequire} from 'node:module';
import {fileURLToPath} from 'node:url';
import {rmSync} from 'node:fs';

test('read timeouts abort stalled requests and are cleared on success',async()=>{
 const target=fileURLToPath(new URL('./.timed-read-test.cjs',import.meta.url));
 const original=globalThis.fetch;
 try {
  await build({entryPoints:[fileURLToPath(new URL('../src/timedRead.ts',import.meta.url))],outfile:target,bundle:true,platform:'node',format:'cjs',logLevel:'silent'});
  const {timedRead}=createRequire(import.meta.url)(target);
  let signal,cache;
  globalThis.fetch=async (_url,options)=>{signal=options.signal;cache=options.cache;return {ok:true,json:async()=>({value:1})}};
  assert.equal((await timedRead('/test',5)).response.ok,true);
  assert.equal(cache,'no-store');
  await new Promise(resolve=>setTimeout(resolve,15));
  assert.equal(signal.aborted,false);
  let sent;
  globalThis.fetch=async (_url,options)=>{sent=options;return {ok:true,json:async()=>({})}};
  await timedRead('/estimate',50,undefined,{headers:{'Content-Type':'application/json'},body:'{}'});
  assert.equal(sent.method,'POST');assert.equal(sent.body,'{}');
  globalThis.fetch=async ()=>({ok:true,status:204,json:()=>{throw new Error('must not parse an empty response')}});
  assert.equal((await timedRead('/test',5)).data,null);
  globalThis.fetch=async ()=>({ok:false,status:503,statusText:'Unavailable',json:async()=>{throw new Error('not JSON')}});
  assert.deepEqual((await timedRead('/test',5)).data,{detail:'Unavailable'});
  globalThis.fetch=(_url,options)=>new Promise((_resolve,reject)=>options.signal.addEventListener('abort',()=>reject(new Error('aborted'))));
  await assert.rejects(timedRead('/test',5),/timed out/);
  globalThis.fetch=async (_url,options)=>({ok:true,json:()=>new Promise((_resolve,reject)=>options.signal.addEventListener('abort',()=>reject(new Error('body aborted'))))});
  await assert.rejects(timedRead('/test',5),/timed out/);
  // A mocked, buggy or nonstandard fetch/body may ignore AbortSignal entirely.
  globalThis.fetch=()=>new Promise(()=>{});
  await assert.rejects(timedRead('/test',5),/timed out/);
  globalThis.fetch=async ()=>({ok:true,json:()=>new Promise(()=>{})});
  await assert.rejects(timedRead('/test',5),/timed out/);
  const cancelled=new AbortController();
  const pending=timedRead('/test',1000,cancelled.signal);
  cancelled.abort();
  await assert.rejects(pending,{name:'AbortError'});
  await assert.rejects(timedRead('/test',1000,cancelled.signal),{name:'AbortError'});
 } finally {globalThis.fetch=original;rmSync(target,{force:true})}
});
