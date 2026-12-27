import {test} from 'node:test';
import assert from 'node:assert/strict';
import {build} from 'esbuild';
import {createRequire} from 'node:module';
import {fileURLToPath} from 'node:url';
import {rmSync} from 'node:fs';

test('lost episode retry response survives reload and is reconciled without resubmission',async()=>{
 const target=fileURLToPath(new URL('./.episode-retry-test.cjs',import.meta.url)),oldFetch=globalThis.fetch,oldWindow=globalThis.window,oldNavigator=Object.getOwnPropertyDescriptor(globalThis,'navigator');
 try{
  await build({stdin:{contents:"export {default as Retry} from './EpisodeRetryControls.tsx';export {render,reset} from 'react';",resolveDir:fileURLToPath(new URL('../src',import.meta.url)),loader:'js'},outfile:target,bundle:true,platform:'node',format:'cjs',logLevel:'silent',plugins:[{name:'fake-react',setup(build){
   build.onResolve({filter:/^react$/},()=>({path:'react',namespace:'fake-react'}));build.onResolve({filter:/^react\/jsx-runtime$/},()=>({path:'jsx',namespace:'fake-jsx'}));
   build.onLoad({filter:/.*/,namespace:'fake-jsx'},()=>({contents:"export const jsx=(type,props)=>({type,props});export const jsxs=jsx;export const Fragment='fragment';",loader:'js'}));
   build.onLoad({filter:/.*/,namespace:'fake-react'},()=>({contents:"let values=[],index=0;export function reset(){values=[];index=0}export function render(component,props){index=0;return component(props)}export function useState(initial){let i=index++;if(!(i in values))values[i]=typeof initial==='function'?initial():initial;return [values[i],v=>{values[i]=typeof v==='function'?v(values[i]):v}]}export function useRef(value){let i=index++;if(!(i in values))values[i]={current:value};return values[i]}export function useEffect(){}",loader:'js'}));
  }}]});
  const {Retry,render,reset}=createRequire(import.meta.url)(target),storage=new Map();globalThis.window={localStorage:{getItem:key=>storage.get(key)??null,setItem:(key,value)=>storage.set(key,value)}};
  let posts=0,refreshes=0;const props={jobId:8,chapterId:3,retryable:true,disabled:false,maxImages:4,onChanged:async()=>{refreshes++}};
  const walk=node=>Array.isArray(node)?node.flatMap(walk):node&&typeof node==='object'&&node.props?[node,...walk(node.props.children)]:[];
  globalThis.fetch=async()=>{posts++;throw new TypeError('connection lost')};
  Object.defineProperty(globalThis,'navigator',{value:{locks:{request:async(_name,_options,callback)=>callback(null)}},configurable:true});
  reset();let locked=walk(render(Retry,props));await locked.find(n=>n.type==='button'&&n.props.children==='Retry with existing limit').props.onClick();
  assert.equal(posts,0);assert.equal(storage.size,0);
  if(oldNavigator)Object.defineProperty(globalThis,'navigator',oldNavigator);else delete globalThis.navigator;
  reset();let tree=walk(render(Retry,{...props,limitValid:false}));
  assert.equal(tree.find(n=>n.type==='button'&&n.props.children==='Approve image attempt limit & retry').props.disabled,true);
  assert.equal(tree.find(n=>n.type==='button'&&n.props.children==='Retry with existing limit').props.disabled,false);
  reset();tree=walk(render(Retry,props));await tree.find(n=>n.type==='button'&&n.props.children==='Retry with existing limit').props.onClick();assert.equal(posts,1);
  reset();tree=walk(render(Retry,props));assert.equal(tree.some(n=>n.type==='button'&&n.props.children==='Retry with existing limit'),false);
  globalThis.fetch=async url=>({ok:true,status:200,json:async()=>String(url).includes('creation-receipts')?{status:'committed',scope:'episode-retry:8',resource_ids:[8]}:{id:8,chapter_id:3,status:'failed'}});
  await tree.find(n=>n.type==='button'&&n.props.children==='Check retry status').props.onClick();
  tree=walk(render(Retry,props));assert.equal(refreshes,1);assert.ok(tree.some(n=>n.type==='button'&&n.props.children==='Retry with existing limit'));
  assert.deepEqual(JSON.parse(storage.get('novelstudio.pending-creations.v1')),{});
  // A missing receipt remains locked until the backend confirms abandonment.
  storage.set('novelstudio.pending-creations.v1',JSON.stringify({'episode-retry:8':{token:'00000000-0000-4000-8000-000000000012',scope:'episode-retry:8'}}));
  reset();tree=walk(render(Retry,props));globalThis.fetch=async(_url,options)=>options?.method==='POST'?{ok:true,status:200,json:async()=>({status:'abandoned',scope:'episode-retry:8',resource_ids:[]})}:{ok:false,status:404,json:async()=>({code:'receipt_not_found'})};
  await tree.find(n=>n.type==='button'&&n.props.children==='Check retry status').props.onClick();tree=walk(render(Retry,props));
  assert.equal(tree.some(n=>n.type==='button'&&n.props.children==='Retry with existing limit'),false);
  await tree.find(n=>n.type==='button'&&n.props.children==='Cancel pending retry').props.onClick();tree=walk(render(Retry,props));
  assert.ok(tree.some(n=>n.type==='button'&&n.props.children==='Retry with existing limit'));
 }finally{globalThis.fetch=oldFetch;globalThis.window=oldWindow;if(oldNavigator)Object.defineProperty(globalThis,'navigator',oldNavigator);else delete globalThis.navigator;rmSync(target,{force:true})}
});
