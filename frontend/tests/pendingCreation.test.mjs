import {test} from 'node:test';
import assert from 'node:assert/strict';
import {build} from 'esbuild';
import {createRequire} from 'node:module';
import {fileURLToPath} from 'node:url';
import {rmSync} from 'node:fs';

test('pending operation identities survive reload and reject conflicting replacement',async()=>{
 const target=fileURLToPath(new URL('./.pending-creation-test.cjs',import.meta.url));
 try {
  await build({entryPoints:[fileURLToPath(new URL('../src/pendingCreation.ts',import.meta.url))],outfile:target,bundle:true,platform:'node',format:'cjs',logLevel:'silent'});
  const {readPendingCreations,beginPendingCreation,clearPendingCreation,inspectPendingCreation,cancelPendingCreation,resolveUnverifiedCreation,submitPersistedCreation}=createRequire(import.meta.url)(target);
  const map=new Map(),storage={getItem:key=>map.get(key)??null,setItem:(key,value)=>map.set(key,value)};
  const key='00000000-0000-4000-8000-000000000001',other='00000000-0000-4000-8000-000000000002';
  beginPendingCreation(storage,'episode-job:12','episode-job:12','00000000-0000-4000-8000-000000000007');
  assert.equal(readPendingCreations(storage)['episode-job:12'].scope,'episode-job:12');
  clearPendingCreation(storage,'episode-job:12','00000000-0000-4000-8000-000000000007');
  beginPendingCreation(storage,'novel','novel',key);
  beginPendingCreation(storage,'chapter:7','chapter-batch:7',other);
  beginPendingCreation(storage,'reference:8','reference-job:8','00000000-0000-4000-8000-000000000005');
  assert.equal(readPendingCreations(storage)['reference:8'].scope,'reference-job:8');
  clearPendingCreation(storage,'reference:8','00000000-0000-4000-8000-000000000005');
  beginPendingCreation(storage,'reference-retry:8:10','reference-retry:10','00000000-0000-4000-8000-000000000006');
  assert.equal(readPendingCreations(storage)['reference-retry:8:10'].scope,'reference-retry:10');
  clearPendingCreation(storage,'reference-retry:8:10','00000000-0000-4000-8000-000000000006');
  assert.throws(()=>beginPendingCreation(storage,'reference-retry:8:10','reference-retry:11',key),/invalid/);
  await assert.rejects(inspectPendingCreation(storage,'novel',()=>Promise.resolve({status:404,data:{}})),/invalid/);
  assert.equal((await inspectPendingCreation(storage,'novel',()=>Promise.resolve({status:404,data:{code:'receipt_not_found'}}))).resourceIds,null);
  await assert.rejects(inspectPendingCreation(storage,'novel',()=>Promise.resolve({status:410,data:{}})),/invalid/);
  assert.equal((await inspectPendingCreation(storage,'novel',()=>Promise.resolve({status:410,data:{code:'receipt_unverifiable'}}))).unverifiable,true);
  assert.equal(readPendingCreations(storage).novel.token,key);
  let released=0;
  await assert.rejects(cancelPendingCreation(storage,'novel',()=>{released++;return Promise.resolve({})},other),/changed/);
  await assert.rejects(resolveUnverifiedCreation(storage,'novel',()=>{released++;return Promise.resolve({})},other),/changed/);
  assert.equal(released,0);assert.equal(readPendingCreations(storage).novel.token,key);
  await assert.rejects(inspectPendingCreation(storage,'novel',()=>Promise.resolve({status:200,data:{status:'committed',scope:'novel',resource_ids:[0]}})),/invalid/);
  assert.deepEqual((await inspectPendingCreation(storage,'novel',()=>Promise.resolve({status:200,data:{status:'committed',scope:'novel',resource_ids:[9]}}))).resourceIds,[9]);
  await assert.rejects(cancelPendingCreation(storage,'novel',()=>Promise.reject(new Error('has completed'))),/has completed/);
  await assert.rejects(cancelPendingCreation(storage,'novel',()=>Promise.resolve({status:'abandoned',scope:'chapter:7',resource_ids:[]})),/Could not confirm/);
  assert.equal(readPendingCreations(storage).novel.token,key);
  assert.deepEqual(readPendingCreations(storage),{novel:{token:key,scope:'novel'},'chapter:7':{token:other,scope:'chapter-batch:7'}});
  assert.throws(()=>beginPendingCreation(storage,'novel','novel',other),/previous creation/);
  assert.throws(()=>clearPendingCreation(storage,'novel',other),/changed/);
  assert.deepEqual((await inspectPendingCreation(storage,'novel',()=>Promise.resolve({status:200,data:{status:'abandoned',scope:'novel',resource_ids:[]}}))).resourceIds,[]);
  await cancelPendingCreation(storage,'novel',()=>Promise.resolve({status:'abandoned',scope:'novel',resource_ids:[]}));
  assert.equal(readPendingCreations(storage).novel,undefined);
  await assert.rejects(resolveUnverifiedCreation(storage,'chapter:7',()=>Promise.reject(new Error('review failed'))),/review failed/);
  assert.equal(readPendingCreations(storage)['chapter:7'].token,other);
  // A resolution may commit even when its response is lost; retain the key.
  await assert.rejects(resolveUnverifiedCreation(storage,'chapter:7',()=>Promise.reject(new TypeError('response lost'))),/response lost/);
  assert.equal((await inspectPendingCreation(storage,'chapter:7',()=>Promise.resolve({status:200,data:{status:'abandoned',scope:'chapter-batch:7',resource_ids:[]}}))).resourceIds.length,0);
  await resolveUnverifiedCreation(storage,'chapter:7',()=>Promise.resolve({status:'abandoned',scope:'chapter-batch:7',resource_ids:[]}));
  assert.equal(readPendingCreations(storage)['chapter:7'],undefined);
  assert.throws(()=>beginPendingCreation(storage,'chapter:9','chapter:8',key),/invalid/);
  const failing={getItem:()=>null,setItem:()=>{throw new Error('storage full')}};
  assert.throws(()=>beginPendingCreation(failing,'novel','novel',key),/storage full/);
  let dispatched=false,uncertain=0;
  await assert.rejects(submitPersistedCreation(failing,'novel','novel',key,()=>{dispatched=true;return Promise.resolve()},()=>{uncertain++}),/No request was sent/);
  assert.equal(dispatched,false);
  await assert.rejects(submitPersistedCreation(storage,'novel','novel',key,()=>Promise.reject(new TypeError('offline')),()=>{uncertain++}),/offline/);
  assert.equal(uncertain,1);assert.equal(readPendingCreations(storage).novel.token,key);
  clearPendingCreation(storage,'novel',key);
  await assert.rejects(submitPersistedCreation(storage,'novel','novel',key,()=>Promise.reject(new Error('invalid')),()=>{uncertain++}),/invalid/);
  assert.equal(readPendingCreations(storage).novel,undefined);
  assert.equal(await submitPersistedCreation(storage,'novel','novel',key,()=>Promise.resolve('created'),()=>{uncertain++}),'created');
  assert.equal(readPendingCreations(storage).novel,undefined);
  const partial=new Map();let writes=0;
  const broken={getItem:k=>partial.get(k)??null,setItem:(k,v)=>{if(++writes>1)throw new Error('storage full');partial.set(k,v)}};
  await assert.rejects(submitPersistedCreation(broken,'novel','novel',key,()=>Promise.resolve('created'),()=>{uncertain++}),/could not be cleared/);
  assert.equal(readPendingCreations(broken).novel.token,key);assert.equal(uncertain,2);
  const rejectedMap=new Map();let rejectedWrites=0;
  const brokenAfterRejection={getItem:k=>rejectedMap.get(k)??null,setItem:(k,v)=>{if(++rejectedWrites>1)throw new Error('storage full');rejectedMap.set(k,v)}};
  await assert.rejects(submitPersistedCreation(brokenAfterRejection,'novel','novel',key,()=>Promise.reject(new Error('invalid')),()=>{uncertain++}),/recovery key could not be cleared/);
  assert.equal(readPendingCreations(brokenAfterRejection).novel.token,key);assert.equal(uncertain,3);
 } finally {rmSync(target,{force:true})}
});

test('a lost response survives reload and is reconciled without resubmission',async()=>{
 const target=fileURLToPath(new URL('./.creation-recovery-integration.cjs',import.meta.url));
 try {
  await build({stdin:{contents:"export * from './pendingCreation'; export * from './novelCreation';",resolveDir:fileURLToPath(new URL('../src',import.meta.url)),loader:'ts'},outfile:target,bundle:true,platform:'node',format:'cjs',logLevel:'silent'});
  const {submitPersistedCreation,readPendingCreations,inspectPendingCreation,clearPendingCreation,reconcileNovelCreation}=createRequire(import.meta.url)(target);
  const map=new Map(),storage={getItem:key=>map.get(key)??null,setItem:(key,value)=>map.set(key,value)};
  const token='00000000-0000-4000-8000-000000000003';
  const novel={id:42,title:'Private story title',style:'fantasy',music_path:null,music_metadata:'{}'};
  let calls=0,uncertain=0;
  await assert.rejects(submitPersistedCreation(storage,'novel','novel',token,()=>{calls++;return Promise.reject(new TypeError('response lost'))},()=>{uncertain++}),/response lost/);
  assert.equal(uncertain,1);assert.equal(calls,1);
  assert.ok(![...map.values()].join('').includes(novel.title));
  // A new app instance reads the same storage and checks the committed receipt.
  assert.equal(readPendingCreations(storage).novel.token,token);
  const found=await inspectPendingCreation(storage,'novel',()=>Promise.resolve({status:200,data:{status:'committed',scope:'novel',resource_ids:[42]}}));
  let library=null;
  await reconcileNovelCreation(()=>Promise.resolve([novel]),value=>{library=value},()=>clearPendingCreation(storage,'novel',found.pending.token),found.resourceIds);
  assert.deepEqual(library,[novel]);assert.equal(readPendingCreations(storage).novel,undefined);assert.equal(calls,1);
 } finally {rmSync(target,{force:true})}
});

test('a simultaneous cross-tab creation is rejected before dispatch when Web Locks are available',async()=>{
 const target=fileURLToPath(new URL('./.creation-lock-test.cjs',import.meta.url));
 const oldNavigator=Object.getOwnPropertyDescriptor(globalThis,'navigator');
 try{
  await build({entryPoints:[fileURLToPath(new URL('../src/pendingCreation.ts',import.meta.url))],outfile:target,bundle:true,platform:'node',format:'cjs',logLevel:'silent'});
  const {submitPersistedCreation}=createRequire(import.meta.url)(target);
  let locked=false;
  Object.defineProperty(globalThis,'navigator',{configurable:true,value:{locks:{request:async(_name,options,callback)=>{
   assert.equal(options.ifAvailable,true);if(locked)return callback(null);locked=true;try{return await callback({})}finally{locked=false}
  }}}});
  const map=new Map(),storage={getItem:key=>map.get(key)??null,setItem:(key,value)=>map.set(key,value)};
  let release;const wait=new Promise(resolve=>{release=resolve});let calls=0;
  const first=submitPersistedCreation(storage,'novel','novel','00000000-0000-4000-8000-000000000001',async()=>{calls++;await wait;return 'created'},()=>{});
  await new Promise(resolve=>setImmediate(resolve));
  await assert.rejects(submitPersistedCreation(storage,'novel','novel','00000000-0000-4000-8000-000000000002',async()=>{calls++;return 'duplicate'},()=>{}),/Another tab/);
  assert.equal(calls,1);release();assert.equal(await first,'created');
 }finally{if(oldNavigator)Object.defineProperty(globalThis,'navigator',oldNavigator);else delete globalThis.navigator;rmSync(target,{force:true})}
});

test('shared pending creation changes notify this tab and other tabs',async()=>{
 const target=fileURLToPath(new URL('./.pending-events.cjs',import.meta.url));
 const oldWindow=globalThis.window;
 try {
  await build({entryPoints:[fileURLToPath(new URL('../src/pendingCreation.ts',import.meta.url))],outfile:target,bundle:true,platform:'node',format:'cjs',logLevel:'silent'});
  const {watchPendingCreations,beginPendingCreation,clearPendingCreation,PENDING_CREATION_KEY}=createRequire(import.meta.url)(target);
  const events=new EventTarget(),values=new Map(),storage={getItem:k=>values.get(k)??null,setItem:(k,v)=>values.set(k,v)};
  globalThis.window=events;let changes=0;const unsubscribe=watchPendingCreations(events,()=>changes++);
  const token='00000000-0000-4000-8000-000000000021';
  beginPendingCreation(storage,'episode-job:3','episode-job:3',token);assert.equal(changes,1);
  clearPendingCreation(storage,'episode-job:3',token);assert.equal(changes,2);
  const unrelated=new Event('storage');Object.defineProperty(unrelated,'key',{value:'unrelated'});events.dispatchEvent(unrelated);assert.equal(changes,2);
  const remote=new Event('storage');Object.defineProperty(remote,'key',{value:PENDING_CREATION_KEY});events.dispatchEvent(remote);assert.equal(changes,3);
  unsubscribe();events.dispatchEvent(remote);assert.equal(changes,3);
 }finally{globalThis.window=oldWindow;rmSync(target,{force:true})}
});
