import {test} from 'node:test';
import assert from 'node:assert/strict';
import {build} from 'esbuild';
import {createRequire} from 'node:module';
import {fileURLToPath} from 'node:url';
import {rmSync} from 'node:fs';

test('paid creation recovery checks receipt and job before unlocking',async()=>{
 const target=fileURLToPath(new URL('./.episode-creation-recovery.cjs',import.meta.url)),oldFetch=globalThis.fetch,oldWindow=globalThis.window;
 try{
  await build({stdin:{contents:"export {default as Recovery} from './EpisodeCreationRecovery.tsx';export {render,reset} from 'react';",resolveDir:fileURLToPath(new URL('../src',import.meta.url)),loader:'js'},outfile:target,bundle:true,platform:'node',format:'cjs',logLevel:'silent',plugins:[{name:'fake-react',setup(build){
   build.onResolve({filter:/^react$/},()=>({path:'react',namespace:'fake-react'}));build.onResolve({filter:/^react\/jsx-runtime$/},()=>({path:'jsx',namespace:'fake-jsx'}));
   build.onLoad({filter:/.*/,namespace:'fake-jsx'},()=>({contents:"export const jsx=(type,props)=>({type,props});export const jsxs=jsx;export const Fragment='fragment';",loader:'js'}));
   build.onLoad({filter:/.*/,namespace:'fake-react'},()=>({contents:"let values=[],index=0;export function reset(){values=[];index=0}export function render(component,props){index=0;return component(props)}export function useState(initial){let i=index++;if(!(i in values))values[i]=initial;return [values[i],v=>{values[i]=typeof v==='function'?v(values[i]):v}]}export function useRef(value){let i=index++;if(!(i in values))values[i]={current:value};return values[i]}",loader:'js'}));
  }}]});
  const {Recovery,render,reset}=createRequire(import.meta.url)(target),storage=new Map();
  const token='00000000-0000-4000-8000-000000000012';storage.set('novelstudio.pending-creations.v1',JSON.stringify({'episode-job:3':{token,scope:'episode-job:3'}}));
  globalThis.window={localStorage:{getItem:key=>storage.get(key)??null,setItem:(key,value)=>storage.set(key,value)}};
  let cleared=0,changed=0,jobChapter=4;
  const props={chapterId:3,onCleared:()=>{cleared++},onChanged:async()=>{changed++}};
  globalThis.fetch=async url=>({ok:true,status:200,json:async()=>String(url).includes('creation-receipts')?{status:'committed',scope:'episode-job:3',resource_ids:[8]}:{id:8,chapter_id:jobChapter}});
  const walk=node=>Array.isArray(node)?node.flatMap(walk):node&&typeof node==='object'&&node.props?[node,...walk(node.props.children)]:[];
  reset();let tree=walk(render(Recovery,props));await tree.find(n=>n.type==='button'&&n.props.children==='Check episode request').props.onClick();
  assert.equal(cleared,0);assert.ok(storage.get('novelstudio.pending-creations.v1').includes(token));
  jobChapter=3;tree=walk(render(Recovery,props));await tree.find(n=>n.type==='button'&&n.props.children==='Check episode request').props.onClick();
  assert.equal(cleared,1);assert.equal(changed,1);assert.deepEqual(JSON.parse(storage.get('novelstudio.pending-creations.v1')),{});
 }finally{globalThis.fetch=oldFetch;globalThis.window=oldWindow;rmSync(target,{force:true})}
});
