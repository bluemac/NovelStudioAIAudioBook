import {test} from 'node:test';
import assert from 'node:assert/strict';
import {build} from 'esbuild';
import {createRequire} from 'node:module';
import {fileURLToPath} from 'node:url';
import {rmSync} from 'node:fs';

test('a rejected concurrent sound leaves no false pending request',async()=>{
 const target=fileURLToPath(new URL('./.paid-sound-concurrency.cjs',import.meta.url));
 const oldFetch=globalThis.fetch,oldStorage=globalThis.localStorage,oldWindow=globalThis.window;
 try{
  await build({stdin:{contents:"export {default as Sound} from './PaidSoundGenerator.tsx';export {render,reset} from 'react';",resolveDir:fileURLToPath(new URL('../src',import.meta.url)),loader:'js'},outfile:target,bundle:true,platform:'node',format:'cjs',logLevel:'silent',plugins:[{name:'fake-react',setup(b){
   b.onResolve({filter:/^react$/},()=>({path:'react',namespace:'fake-react'}));b.onResolve({filter:/^react\/jsx-runtime$/},()=>({path:'jsx',namespace:'fake-jsx'}));
   b.onLoad({filter:/.*/,namespace:'fake-jsx'},()=>({contents:"export const jsx=(type,props)=>({type,props});export const jsxs=jsx;export const Fragment='fragment';",loader:'js'}));
   b.onLoad({filter:/.*/,namespace:'fake-react'},()=>({contents:"let values=[],index=0;export function reset(){values=[];index=0}export function render(component,props){index=0;return component(props)}export function useEffect(){}export function useState(initial){let i=index++;if(!(i in values))values[i]=typeof initial==='function'?initial():initial;return [values[i],v=>{values[i]=typeof v==='function'?v(values[i]):v}]}export function useRef(value){let i=index++;if(!(i in values))values[i]={current:value};return values[i]}",loader:'js'}));
  }}]});
  const {Sound,render,reset}=createRequire(import.meta.url)(target);const storage=new Map();
  globalThis.localStorage={getItem:key=>storage.get(key)??null,setItem:(key,value)=>storage.set(key,value),removeItem:key=>storage.delete(key)};
  globalThis.window={confirm:()=>true};
  const detail='Another sound request for this novel may still be running. Check its history and provider status before starting another.';
  globalThis.fetch=async url=>url.endsWith('/paid-estimate')?{ok:true,status:200,json:async()=>({estimate_token:'a'.repeat(64),estimate_micros:100,monthly_limit_micros:5000,monthly_reserved_micros:0})}:{ok:false,status:409,json:async()=>({detail})};
  const sound={id:7,name:'Thunder',source_type:'elevenlabs',generation_json:JSON.stringify({prompt:'distant thunder',duration:3})};
  const props={novelId:1,sounds:[sound],initialSound:sound,onCreated:async()=>{}};
  const walk=node=>Array.isArray(node)?node.flatMap(walk):node&&typeof node==='object'&&node.props?[node,...walk(node.props.children)]:[];
  reset();let tree=walk(render(Sound,props));await tree.find(node=>node.type==='button'&&node.props.children==='Review sound cost').props.onClick();
  tree=walk(render(Sound,props));await tree.find(node=>node.type==='button'&&node.props.children==='Generate paid sound').props.onClick();
  tree=walk(render(Sound,props));assert.equal(storage.size,0);assert.ok(tree.some(node=>node.props.role==='alert'&&node.props.children===detail));
  assert.ok(tree.some(node=>node.type==='button'&&node.props.children==='Find recent sound requests'));
 }finally{globalThis.fetch=oldFetch;globalThis.localStorage=oldStorage;globalThis.window=oldWindow;rmSync(target,{force:true})}
});
