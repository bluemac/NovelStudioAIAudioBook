import {test} from 'node:test';
import assert from 'node:assert/strict';
import {build} from 'esbuild';
import {createRequire} from 'node:module';
import {fileURLToPath} from 'node:url';
import {rmSync} from 'node:fs';

test('a saved RunPod preview can retrieve its existing job',async()=>{
 const target=fileURLToPath(new URL('./.paid-voice-resume.cjs',import.meta.url));
 const oldFetch=globalThis.fetch,oldStorage=globalThis.localStorage;
 try{
  await build({stdin:{contents:"export {default as Preview} from './PaidVoicePreview.tsx';export {render,reset} from 'react';",resolveDir:fileURLToPath(new URL('../src',import.meta.url)),loader:'js'},outfile:target,bundle:true,platform:'node',format:'cjs',logLevel:'silent',plugins:[{name:'fake-react',setup(b){
   b.onResolve({filter:/^react$/},()=>({path:'react',namespace:'fake-react'}));b.onResolve({filter:/^react\/jsx-runtime$/},()=>({path:'jsx',namespace:'fake-jsx'}));
   b.onLoad({filter:/.*/,namespace:'fake-jsx'},()=>({contents:"export const jsx=(type,props)=>({type,props});export const jsxs=jsx;export const Fragment='fragment';",loader:'js'}));
   b.onLoad({filter:/.*/,namespace:'fake-react'},()=>({contents:"let values=[],index=0;export function reset(){values=[];index=0}export function render(component,props){index=0;return component(props)}export function useEffect(){}export function useState(initial){let i=index++;if(!(i in values))values[i]=typeof initial==='function'?initial():initial;return [values[i],v=>{values[i]=typeof v==='function'?v(values[i]):v}]}",loader:'js'}));
  }}]});
  const {Preview,render,reset}=createRequire(import.meta.url)(target),key='00000000-0000-4000-8000-000000000010';
  globalThis.localStorage={getItem:()=>key};let calls=[];
  globalThis.fetch=async (url,options)=>{calls.push([url,options?.method||'GET']);const resumed=options?.method==='POST';return {ok:true,status:200,json:async()=>({token:key,character_id:1,status:resumed?'completed':'uncertain',estimate_micros:100,remote_id:'job-1',can_resume:!resumed,recovery_in_progress:false,confirmed_micros:resumed?250000:null})}};
  const props={characterId:1,provider:'runpod_voice'};const walk=node=>Array.isArray(node)?node.flatMap(walk):node&&typeof node==='object'&&node.props?[node,...walk(node.props.children)]:[];
  reset();let tree=walk(render(Preview,props));await tree.find(node=>node.type==='button'&&node.props.children==='Check request status').props.onClick();
  tree=walk(render(Preview,props));await tree.find(node=>node.type==='button'&&node.props.children==='Retrieve existing preview').props.onClick();
  tree=walk(render(Preview,props));assert.ok(tree.some(node=>node.type==='p'&&JSON.stringify(node.props.children).includes('Provider-reported charge')));assert.ok(tree.some(node=>node.type==='audio'&&node.props.src===`/api/paid-voice-previews/${key}/audio`));
  assert.deepEqual(calls,[[`/api/paid-voice-previews/${key}`,'GET'],[`/api/paid-voice-previews/${key}/resume`,'POST']]);
 }finally{globalThis.fetch=oldFetch;globalThis.localStorage=oldStorage;rmSync(target,{force:true})}
});
