import {test} from 'node:test';
import assert from 'node:assert/strict';
import {build} from 'esbuild';
import {createRequire} from 'node:module';
import {fileURLToPath} from 'node:url';
import {rmSync} from 'node:fs';
test('video frames require authorization and are shown after import',async()=>{
 const target=fileURLToPath(new URL('./.video-references.cjs',import.meta.url)),oldFetch=globalThis.fetch;
 try{
  await build({stdin:{contents:"export {default as Import} from './VideoReferenceImport.tsx';export {render,reset} from 'react';",resolveDir:fileURLToPath(new URL('../src',import.meta.url)),loader:'js'},outfile:target,bundle:true,platform:'node',format:'cjs',logLevel:'silent',plugins:[{name:'fake-react',setup(b){
   b.onResolve({filter:/^react$/},()=>({path:'react',namespace:'r'}));b.onResolve({filter:/^react\/jsx-runtime$/},()=>({path:'jsx',namespace:'j'}));
   b.onLoad({filter:/.*/,namespace:'j'},()=>({contents:"export const jsx=(type,props)=>({type,props});export const jsxs=jsx;export const Fragment='fragment';",loader:'js'}));
   b.onLoad({filter:/.*/,namespace:'r'},()=>({contents:"let values=[],i=0;export function reset(){values=[]}export function render(c,p){i=0;return c(p)}export function useState(v){let n=i++;if(!(n in values))values[n]=v;return [values[n],x=>{values[n]=typeof x==='function'?x(values[n]):x}]}"}));
  }}]});
  const {Import,render,reset}=createRequire(import.meta.url)(target);let calls=0,refreshes=0;
  const props={novelId:4,disabled:false,onChanged:async()=>{refreshes++}};
  const walk=node=>Array.isArray(node)?node.flatMap(walk):node&&typeof node==='object'&&node.props?[node,...walk(node.props.children)]:[];
  globalThis.fetch=async(url,options)=>{calls++;assert.equal(url,'/api/novels/4/video-reference-frames');assert.equal(options.body.get('authorized'),'true');return {ok:true,json:async()=>({images:[{id:9,name:'Frame 1'}],limit_reached:false})}};
  reset();let tree=walk(render(Import,props));tree.find(n=>n.props.id==='reference-video-4').props.onChange({currentTarget:{files:[new File(['test'],'video.mp4')]}});
  tree=walk(render(Import,props));assert.equal(tree.find(n=>n.type==='button').props.disabled,true);assert.equal(calls,0);
  tree.find(n=>n.type==='input'&&n.props.type==='checkbox').props.onChange({target:{checked:true}});tree=walk(render(Import,props));
  await tree.find(n=>n.type==='button').props.onClick();tree=walk(render(Import,props));
  assert.equal(calls,1);assert.equal(refreshes,1);assert.ok(tree.some(n=>n.type==='img'&&n.props.src==='/api/images/9/file'));
 }finally{globalThis.fetch=oldFetch;rmSync(target,{force:true})}
});
