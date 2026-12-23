import {test} from 'node:test';
import assert from 'node:assert/strict';
import {build} from 'esbuild';
import {createRequire} from 'node:module';
import {fileURLToPath} from 'node:url';
import {rmSync} from 'node:fs';

test('a malformed measurement preserves the last valid storage summary',async()=>{
 const target=fileURLToPath(new URL('./.storage-manager.cjs',import.meta.url)),oldFetch=globalThis.fetch;
 try{
  await build({stdin:{contents:"export {default as Storage} from './StorageManager.tsx';export {render,reset} from 'react';",resolveDir:fileURLToPath(new URL('../src',import.meta.url)),loader:'js'},outfile:target,bundle:true,platform:'node',format:'cjs',logLevel:'silent',plugins:[{name:'fake-react',setup(build){
   build.onResolve({filter:/^react$/},()=>({path:'react',namespace:'react-test'}));build.onResolve({filter:/^react\/jsx-runtime$/},()=>({path:'jsx',namespace:'jsx-test'}));
   build.onLoad({filter:/.*/,namespace:'jsx-test'},()=>({contents:'export const jsx=(type,props)=>({type,props});export const jsxs=jsx;export const Fragment="fragment";',loader:'js'}));
   build.onLoad({filter:/.*/,namespace:'react-test'},()=>({contents:"let values=[],index=0;export function reset(){values=[];index=0}export function render(c,p){index=0;return c(p)}export function useState(initial){let i=index++;if(!(i in values))values[i]=initial;return [values[i],v=>{values[i]=typeof v==='function'?v(values[i]):v}]}export function useRef(initial){let i=index++;if(!(i in values))values[i]={current:initial};return values[i]}export default {};",loader:'js'}));
  }}]});
  const {Storage,render,reset}=createRequire(import.meta.url)(target);
  let response={categories:{episodes:{bytes:1024,files:1,unreadable:0}},total_bytes:1024,note:'Test data'};
  globalThis.fetch=async()=>({ok:true,status:200,json:async()=>response});
  const walk=node=>Array.isArray(node)?node.flatMap(walk):node&&typeof node==='object'&&node.props?[node,...walk(node.props.children)]:[];
  reset();let tree=walk(render(Storage,{}));await tree.find(n=>n.type==='button').props.onClick();
  tree=walk(render(Storage,{}));assert.ok(tree.some(n=>n.type==='span'&&n.props.children==='episodes'));
  response={categories:{episodes:{bytes:'broken'}},total_bytes:1024,note:'bad'};
  await tree.find(n=>n.type==='button').props.onClick();tree=walk(render(Storage,{}));
  assert.ok(tree.some(n=>n.type==='span'&&n.props.children==='episodes'));
  assert.ok(tree.some(n=>n.props.role==='alert'&&String(n.props.children).includes('out of date')));
  let presenceResponse={checked:2,unavailable:1,issues:[{kind:'image',id:1,label:'Missing artwork'}],truncated:false,issues_truncated:false,note:'Presence only'};
  globalThis.fetch=async url=>({ok:true,status:200,json:async()=>url.endsWith('/presence')?presenceResponse:response});
  tree=walk(render(Storage,{}));await tree.find(n=>n.type==='button'&&n.props.children==='Check referenced files').props.onClick();
  tree=walk(render(Storage,{}));assert.ok(tree.some(n=>n.type==='li'&&n.props.children.includes('Missing artwork')));
  presenceResponse={checked:'broken'};await tree.find(n=>n.type==='button'&&n.props.children==='Check referenced files').props.onClick();
  tree=walk(render(Storage,{}));assert.ok(tree.some(n=>n.type==='li'&&n.props.children.includes('Missing artwork')));assert.ok(tree.some(n=>n.props.role==='alert'&&String(n.props.children).includes('referenced files')));
  reset();let resolveRead,calls=0;globalThis.fetch=()=>{calls++;return new Promise(resolve=>{resolveRead=resolve})};
  tree=walk(render(Storage,{}));const button=tree.find(n=>n.type==='button');const first=button.props.onClick();await button.props.onClick();
  assert.equal(calls,1);resolveRead({ok:true,status:200,json:async()=>({categories:{cache:{bytes:0,files:0,unreadable:0}},total_bytes:0,note:'Test'})});await first;
 }finally{globalThis.fetch=oldFetch;rmSync(target,{force:true})}
});
