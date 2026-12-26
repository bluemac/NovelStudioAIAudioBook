import {test} from 'node:test';
import assert from 'node:assert/strict';
import {recoveryTokenFromEvent,removeOwnedRecovery,announceRecovery} from '../src/paidTabRecovery.ts';

test('announces a saved recovery record to controls in the same tab',()=>{
 const oldWindow=globalThis.window;let received;
 try{globalThis.window={dispatchEvent:event=>{received=event}};announceRecovery('paid:1');assert.equal(received.type,'novelstudio-recovery');assert.equal(received.detail,'paid:1')}
 finally{globalThis.window=oldWindow}
});

test('cross-tab preview recovery observes current records without clearing another request',()=>{
 const values=new Map(),storage={getItem:key=>values.get(key)??null,removeItem:key=>values.delete(key)};
 const key='preview:1',first='11111111-1111-4111-8111-111111111111',second='22222222-2222-4222-8222-222222222222';
 values.set(key,first);
 assert.equal(recoveryTokenFromEvent(key,{key,newValue:first},storage),first);
 assert.equal(recoveryTokenFromEvent(key,{key,newValue:second},storage),null);
 assert.equal(recoveryTokenFromEvent(key,{key:'other',newValue:first},storage),null);
 assert.equal(recoveryTokenFromEvent(key,{key,newValue:null},storage),null);
 values.set(key,second);
 assert.throws(()=>removeOwnedRecovery(storage,key,first),/Another recovery/);
 assert.equal(values.get(key),second);
 removeOwnedRecovery(storage,key,second);assert.equal(values.has(key),false);
});

test('another tab’s pending preview appears without submitting a request',async()=>{
 const {build}=await import('esbuild'),{createRequire}=await import('node:module'),{fileURLToPath}=await import('node:url'),{rmSync}=await import('node:fs');
 const target=fileURLToPath(new URL('./.paid-voice-tabs.cjs',import.meta.url));
 const oldWindow=globalThis.window,oldStorage=globalThis.localStorage;
 try{
  await build({stdin:{contents:"export {default as Preview} from './PaidVoicePreview.tsx';export {render} from 'react';",resolveDir:fileURLToPath(new URL('../src',import.meta.url)),loader:'js'},outfile:target,bundle:true,platform:'node',format:'cjs',logLevel:'silent',plugins:[{name:'fake-react',setup(b){
   b.onResolve({filter:/^react$/},()=>({path:'react',namespace:'fake-react'}));b.onResolve({filter:/^react\/jsx-runtime$/},()=>({path:'jsx',namespace:'fake-jsx'}));
   b.onLoad({filter:/.*/,namespace:'fake-jsx'},()=>({contents:"export const jsx=(type,props)=>({type,props});export const jsxs=jsx;export const Fragment='fragment';",loader:'js'}));
   b.onLoad({filter:/.*/,namespace:'fake-react'},()=>({contents:"let values=[],i=0;export function render(c,p){i=0;return c(p)}export function useState(initial){let n=i++;if(!(n in values))values[n]=typeof initial==='function'?initial():initial;return [values[n],v=>{values[n]=typeof v==='function'?v(values[n]):v}]}export function useEffect(f){f()}",loader:'js'}));
  }}]});
  const {Preview,render}=createRequire(import.meta.url)(target),data=new Map(),listeners=[];
  globalThis.localStorage={getItem:key=>data.get(key)??null,removeItem:key=>data.delete(key)};
  globalThis.window={addEventListener:(_type,cb)=>listeners.push(cb),removeEventListener:()=>{}};
  const walk=node=>Array.isArray(node)?node.flatMap(walk):node&&typeof node==='object'&&node.props?[node,...walk(node.props.children)]:[];
  let tree=walk(render(Preview,{characterId:1,provider:'openai_realtime'}));
  assert.ok(tree.some(node=>node.type==='button'&&node.props.children==='Review preview cost'));
  const key='novelstudio-paid-voice-preview:1',token='11111111-1111-4111-8111-111111111111';data.set(key,token);
  listeners[0]({key,newValue:token});tree=walk(render(Preview,{characterId:1,provider:'openai_realtime'}));
  assert.ok(tree.some(node=>node.type==='button'&&node.props.children==='Check request status'));
  assert.equal(tree.some(node=>node.type==='button'&&node.props.children==='Review preview cost'),false);
 }finally{globalThis.window=oldWindow;globalThis.localStorage=oldStorage;rmSync(target,{force:true})}
});

test('another control’s paid sound request appears for the same novel',async()=>{
 const {build}=await import('esbuild'),{createRequire}=await import('node:module'),{fileURLToPath}=await import('node:url'),{rmSync}=await import('node:fs');
 const target=fileURLToPath(new URL('./.paid-sound-tabs.cjs',import.meta.url));
 const oldWindow=globalThis.window,oldStorage=globalThis.localStorage;
 try{
  await build({stdin:{contents:"export {default as Sound} from './PaidSoundGenerator.tsx';export {render} from 'react';",resolveDir:fileURLToPath(new URL('../src',import.meta.url)),loader:'js'},outfile:target,bundle:true,platform:'node',format:'cjs',logLevel:'silent',plugins:[{name:'fake-react',setup(b){
   b.onResolve({filter:/^react$/},()=>({path:'react',namespace:'fake-react'}));b.onResolve({filter:/^react\/jsx-runtime$/},()=>({path:'jsx',namespace:'fake-jsx'}));
   b.onLoad({filter:/.*/,namespace:'fake-jsx'},()=>({contents:"export const jsx=(type,props)=>({type,props});export const jsxs=jsx;export const Fragment='fragment';",loader:'js'}));
   b.onLoad({filter:/.*/,namespace:'fake-react'},()=>({contents:"let values=[],i=0;export function render(c,p){i=0;return c(p)}export function useState(initial){let n=i++;if(!(n in values))values[n]=typeof initial==='function'?initial():initial;return [values[n],v=>{values[n]=typeof v==='function'?v(values[n]):v}]}export function useEffect(f){f()}export function useRef(v){let n=i++;if(!(n in values))values[n]={current:v};return values[n]}",loader:'js'}));
  }}]});
  const {Sound,render}=createRequire(import.meta.url)(target),data=new Map(),listeners=[];
  globalThis.localStorage={getItem:key=>data.get(key)??null,removeItem:key=>data.delete(key)};
  globalThis.window={addEventListener:(_type,cb)=>listeners.push(cb),removeEventListener:()=>{}};
  const walk=node=>Array.isArray(node)?node.flatMap(walk):node&&typeof node==='object'&&node.props?[node,...walk(node.props.children)]:[];
  const props={novelId:1,sounds:[],onCreated:async()=>{}};
  let tree=walk(render(Sound,props));assert.ok(tree.some(node=>node.type==='button'&&node.props.children==='Review sound cost'));
  const key='novelstudio-paid-sound:1',token='11111111-1111-4111-8111-111111111111';data.set(key,token);listeners[1]({detail:key});
  tree=walk(render(Sound,props));assert.ok(tree.some(node=>node.type==='button'&&node.props.children==='Check request status'));
  assert.equal(tree.some(node=>node.type==='button'&&node.props.children==='Review sound cost'),false);
 }finally{globalThis.window=oldWindow;globalThis.localStorage=oldStorage;rmSync(target,{force:true})}
});

test('another tab’s paid Director analysis is visible for the same chapter',async()=>{
 const {build}=await import('esbuild'),{createRequire}=await import('node:module'),{fileURLToPath}=await import('node:url'),{rmSync}=await import('node:fs');
 const target=fileURLToPath(new URL('./.paid-director-tabs.cjs',import.meta.url));
 const oldWindow=globalThis.window,oldStorage=globalThis.localStorage;
 try{
  await build({stdin:{contents:"export {default as Director} from './PaidDirectorAnalysis.tsx';export {render} from 'react';",resolveDir:fileURLToPath(new URL('../src',import.meta.url)),loader:'js'},outfile:target,bundle:true,platform:'node',format:'cjs',logLevel:'silent',plugins:[{name:'fake-react',setup(b){
   b.onResolve({filter:/^react$/},()=>({path:'react',namespace:'fake-react'}));b.onResolve({filter:/^react\/jsx-runtime$/},()=>({path:'jsx',namespace:'fake-jsx'}));
   b.onLoad({filter:/.*/,namespace:'fake-jsx'},()=>({contents:"export const jsx=(type,props)=>({type,props});export const jsxs=jsx;export const Fragment='fragment';",loader:'js'}));
   b.onLoad({filter:/.*/,namespace:'fake-react'},()=>({contents:"let values=[],i=0;export function render(c,p){i=0;return c(p)}export function useState(initial){let n=i++;if(!(n in values))values[n]=typeof initial==='function'?initial():initial;return [values[n],v=>{values[n]=typeof v==='function'?v(values[n]):v}]}export function useEffect(f){f()}",loader:'js'}));
  }}]});
  const {Director,render}=createRequire(import.meta.url)(target),data=new Map(),listeners=[];
  globalThis.localStorage={getItem:key=>data.get(key)??null,removeItem:key=>data.delete(key)};
  globalThis.window={addEventListener:(_type,cb)=>listeners.push(cb),removeEventListener:()=>{}};
  const walk=node=>Array.isArray(node)?node.flatMap(walk):node&&typeof node==='object'&&node.props?[node,...walk(node.props.children)]:[];
  const props={chapterId:1,revision:1,mode:'preserve',disabled:false,paidEnabled:true};
  let tree=walk(render(Director,props));assert.ok(tree.some(node=>node.type==='button'&&node.props.children==='Review analysis cost'));
  const key='novelstudio-paid-analysis:1',token='11111111-1111-4111-8111-111111111111';data.set(key,token);listeners[0]({key,newValue:token});
  tree=walk(render(Director,props));assert.ok(tree.some(node=>node.type==='button'&&node.props.children==='Check request status'));
  assert.equal(tree.some(node=>node.type==='button'&&node.props.children==='Review analysis cost'),false);
 }finally{globalThis.window=oldWindow;globalThis.localStorage=oldStorage;rmSync(target,{force:true})}
});
