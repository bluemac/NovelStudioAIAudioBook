import {test} from 'node:test';
import assert from 'node:assert/strict';
import {build} from 'esbuild';
import {createRequire} from 'node:module';
import {fileURLToPath} from 'node:url';
import {rmSync} from 'node:fs';

test('malformed saved timing shows a retry while valid scene previews remain available',async()=>{
 const target=fileURLToPath(new URL('./.scene-recovery.cjs',import.meta.url));
 const oldFetch=globalThis.fetch;
 try{
  await build({stdin:{contents:`export {default as Preview} from './ScenePreviews.tsx';export {validTiming,validScenes} from './scenePreviewData.ts';export {render,reset,runEffects} from 'react';`,resolveDir:fileURLToPath(new URL('../src',import.meta.url)),loader:'js'},outfile:target,bundle:true,platform:'node',format:'cjs',logLevel:'silent',plugins:[{name:'fake-react',setup(build){
   build.onResolve({filter:/^react$/},()=>({path:'react',namespace:'fake-react'}));
   build.onResolve({filter:/^react\/jsx-runtime$/},()=>({path:'jsx',namespace:'fake-jsx'}));
   build.onLoad({filter:/.*/,namespace:'fake-jsx'},()=>({contents:`export const jsx=(type,props)=>({type,props});export const jsxs=jsx;export const Fragment='fragment';`,loader:'js'}));
   build.onLoad({filter:/.*/,namespace:'fake-react'},()=>({contents:`let values=[],index=0,effects=[];export function reset(){values=[];index=0;effects=[]}export function render(component,props){index=0;return component(props)}export function runEffects(){effects.splice(0).forEach(fn=>fn())}export function useState(initial){let i=index++;if(!(i in values))values[i]=initial;return [values[i],v=>{values[i]=typeof v==='function'?v(values[i]):v}]}export function useEffect(fn){let i=index++;if(!(i in values)){values[i]=true;effects.push(fn)}}`,loader:'js'}));
  }}]});
  const {Preview,validTiming,validScenes,render,reset,runEffects}=createRequire(import.meta.url)(target);
  assert.equal(validTiming({duration:1,music:'none',scenes:[{index:0,start:0,duration:1,speech:[{index:0,kind:'dialogue',speaker:'Mira',start:0,end:1,voice_provider:'system',voice_id:'en-us'}],sound_cues:[]}]}),true);
  assert.equal(validTiming({duration:12,music:'none',scenes:[{index:0,start:0,duration:12,speech:[],sound_cues:[],animation:{status:'runpod_hailuo',partial:true,allocated_seconds:6}}]}),true);
  assert.equal(validTiming({duration:12,music:'none',scenes:[{index:0,start:0,duration:12,speech:[],sound_cues:[],animation:{}}]}),true);
  assert.equal(validTiming({duration:12,music:'none',scenes:[{index:0,start:0,duration:12,speech:[],sound_cues:[],animation:{status:'runpod_hailuo',partial:'yes'}}]}),false);
  assert.equal(validScenes([{index:0,id:'one',description:'Opening',available:true}]),true);
  globalThis.fetch=async url=>({ok:true,status:200,json:async()=>url.endsWith('/timeline')?{duration:'corrupt',scenes:[]}:[{index:0,id:'one',description:'Opening',available:true}]});
  const walk=node=>Array.isArray(node)?node.flatMap(walk):node&&typeof node==='object'&&node.props?[node,...walk(node.props.children)]:[];
  reset();render(Preview,{jobId:4});runEffects();await new Promise(resolve=>setImmediate(resolve));
  const tree=walk(render(Preview,{jobId:4}));
  assert.ok(tree.some(item=>item.props.role==='alert'));
  assert.ok(tree.some(item=>item.type==='button'&&item.props.children==='Retry loading previews'));
  assert.ok(tree.some(item=>item.type==='video'&&item.props.src==='/api/jobs/4/scenes/0/preview'));
  globalThis.fetch=async url=>({ok:true,status:200,json:async()=>url.endsWith('/timeline')?{duration:12,music:'none',scenes:[{index:0,start:0,duration:12,speech:[],sound_cues:[],animation:{status:'runpod_hailuo',partial:true,allocated_seconds:6}}]}:[{index:0,id:'one',description:'Opening',available:true}]});
  reset();render(Preview,{jobId:5});runEffects();await new Promise(resolve=>setImmediate(resolve));
  const partialTree=walk(render(Preview,{jobId:5}));
  assert.ok(partialTree.some(item=>item.type==='p'&&JSON.stringify(item.props.children).includes('Partial animation')));
 }finally{globalThis.fetch=oldFetch;rmSync(target,{force:true})}
});
