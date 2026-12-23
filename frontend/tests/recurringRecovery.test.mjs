import {test} from 'node:test';
import assert from 'node:assert/strict';
import {build} from 'esbuild';
import {createRequire} from 'node:module';
import {fileURLToPath} from 'node:url';
import {rmSync} from 'node:fs';

test('uncertain recurring creation survives reload and recovers its exact series',async()=>{
 const target=fileURLToPath(new URL('./.recurring-recovery.cjs',import.meta.url));
 const oldFetch=globalThis.fetch,oldWindow=globalThis.window;
 try{
  await build({stdin:{contents:"export {default as Schedules} from './RecurringSchedules.tsx';export {render,reset} from 'react';",resolveDir:fileURLToPath(new URL('../src',import.meta.url)),loader:'js'},outfile:target,bundle:true,platform:'node',format:'cjs',logLevel:'silent',plugins:[{name:'fake-react',setup(build){
   build.onResolve({filter:/^react$/},()=>({path:'react',namespace:'fake-react'}));
   build.onResolve({filter:/^react\/jsx-runtime$/},()=>({path:'jsx',namespace:'fake-jsx'}));
   build.onLoad({filter:/.*/,namespace:'fake-jsx'},()=>({contents:"export const jsx=(type,props)=>({type,props});export const jsxs=jsx;export const Fragment='fragment';",loader:'js'}));
   build.onLoad({filter:/.*/,namespace:'fake-react'},()=>({contents:"let values=[],index=0;export function reset(){values=[];index=0}export function render(component,props){index=0;return component(props)}export function useState(initial){let i=index++;if(!(i in values))values[i]=typeof initial==='function'?initial():initial;return [values[i],v=>{values[i]=typeof v==='function'?v(values[i]):v}]}export function useRef(value){let i=index++;if(!(i in values))values[i]={current:value};return values[i]}export function useEffect(){}",loader:'js'}));
  }}]});
  const {Schedules,render,reset}=createRequire(import.meta.url)(target);
  const storage=new Map();globalThis.window={localStorage:{getItem:key=>storage.get(key)??null,setItem:(key,value)=>storage.set(key,value)}};
  const props={jobs:[{id:7,chapter_id:1,status:'scheduled',scheduled_at:'2030-01-01T00:00:00Z'}],onChanged:async()=>{}};
  const walk=node=>Array.isArray(node)?node.flatMap(walk):node&&typeof node==='object'&&node.props?[node,...walk(node.props.children)]:[];
  let posts=0;globalThis.fetch=async()=>{posts++;throw new TypeError('lost response')};
  reset();let tree=walk(render(Schedules,props));tree.find(n=>n.props.id==='recurring-template').props.onChange({target:{value:'7'}});
  tree=walk(render(Schedules,props));tree.find(n=>n.props.id==='recurring-hours').props.onChange({target:{value:'',validity:{badInput:false}}});
  tree=walk(render(Schedules,props));assert.equal(tree.find(n=>n.type==='button'&&n.props.children==='Create recurring series').props.disabled,true);
  tree.find(n=>n.props.id==='recurring-hours').props.onChange({target:{value:'24',validity:{badInput:false}}});
  tree=walk(render(Schedules,props));await tree.find(n=>n.type==='button'&&n.props.children==='Create recurring series').props.onClick();
  assert.equal(posts,1);
  reset();tree=walk(render(Schedules,props));assert.equal(tree.find(n=>n.type==='button'&&n.props.children==='Create recurring series').props.disabled,true);
  const series={id:22,revision:1,template_job_id:7,interval_hours:24,max_occurrences:3,status:'active',occurrences:[{number:1,job_id:7,status:'scheduled'}]};
  globalThis.fetch=async url=>({ok:true,status:200,json:async()=>String(url).includes('creation-receipts')?{status:'committed',scope:'recurring:7',resource_ids:[22]}:series});
  await tree.find(n=>n.type==='button'&&n.props.children==='Check creation status').props.onClick();
  tree=walk(render(Schedules,props));assert.ok(tree.some(n=>n.type==='strong'&&JSON.stringify(n.props.children).includes('22')));
  assert.equal(tree.some(n=>n.type==='button'&&n.props.children==='Check creation status'),false);
  assert.deepEqual(JSON.parse(storage.get('novelstudio.pending-creations.v1')),{});
  let submitted;globalThis.fetch=async (_url,options)=>options?.method==='POST'?(submitted=JSON.parse(options.body),{ok:true,status:200,json:async()=>({...series,revision:2,status:'paused'})}):{ok:true,status:200,json:async()=>[{...series,revision:2,status:'paused'}]};
  await tree.find(n=>n.type==='button'&&n.props.children==='Pause').props.onClick();
  assert.deepEqual(submitted,{expected_revision:1});
  tree=walk(render(Schedules,props));assert.ok(tree.some(n=>n.type==='button'&&n.props.children==='Resume'));
  // Lost control responses trigger a refresh, and the next control uses the newer revision.
  globalThis.fetch=async (_url,options)=>{if(options?.method==='POST')throw new TypeError('lost response');return {ok:true,status:200,json:async()=>[{...series,revision:3,status:'active'}]}};
  await tree.find(n=>n.type==='button'&&n.props.children==='Resume').props.onClick();
  tree=walk(render(Schedules,props));assert.ok(tree.some(n=>n.type==='button'&&n.props.children==='Pause'));
  globalThis.fetch=async (_url,options)=>options?.method==='POST'?(submitted=JSON.parse(options.body),{ok:true,status:200,json:async()=>({...series,revision:4,status:'paused'})}):{ok:true,status:200,json:async()=>[{...series,revision:4,status:'paused'}]};
  await tree.find(n=>n.type==='button'&&n.props.children==='Pause').props.onClick();assert.deepEqual(submitted,{expected_revision:3});
  // Missing receipts are still potentially in flight until the server tombstones the key.
  storage.set('novelstudio.pending-creations.v1',JSON.stringify({'recurring:7':{token:'00000000-0000-4000-8000-000000000011',scope:'recurring:7'}}));
  reset();tree=walk(render(Schedules,props));
  globalThis.fetch=async (_url,options)=>options?.method==='POST'?{ok:true,status:200,json:async()=>({status:'abandoned',scope:'recurring:7',resource_ids:[]})}:{ok:false,status:404,json:async()=>({code:'receipt_not_found'})};
  await tree.find(n=>n.type==='button'&&n.props.children==='Check creation status').props.onClick();
  tree=walk(render(Schedules,props));assert.equal(tree.find(n=>n.type==='button'&&n.props.children==='Create recurring series').props.disabled,true);
  await tree.find(n=>n.type==='button'&&n.props.children==='Cancel pending operation').props.onClick();
  tree=walk(render(Schedules,props));assert.equal(tree.some(n=>n.type==='button'&&n.props.children==='Check creation status'),false);
  assert.deepEqual(JSON.parse(storage.get('novelstudio.pending-creations.v1')),{});
 }finally{globalThis.fetch=oldFetch;globalThis.window=oldWindow;rmSync(target,{force:true})}
});
