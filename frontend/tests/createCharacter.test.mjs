import {test} from 'node:test';
import assert from 'node:assert/strict';
import {build} from 'esbuild';
import {createRequire} from 'node:module';
import {fileURLToPath} from 'node:url';
import {rmSync} from 'node:fs';

test('character creation sends the name and refreshes the cast',async()=>{
 const target=fileURLToPath(new URL('./.create-character.cjs',import.meta.url)),oldFetch=globalThis.fetch;
 try{
  await build({stdin:{contents:"export {default as Create} from './CreateCharacter.tsx'; export {render,reset} from 'react';",resolveDir:fileURLToPath(new URL('../src',import.meta.url)),loader:'js'},outfile:target,bundle:true,platform:'node',format:'cjs',logLevel:'silent',plugins:[{name:'react-test',setup(b){
   b.onResolve({filter:/^react$/},()=>({path:'react',namespace:'r'}));b.onResolve({filter:/^react\/jsx-runtime$/},()=>({path:'jsx',namespace:'j'}));
   b.onLoad({filter:/.*/,namespace:'j'},()=>({contents:"export const jsx=(type,props)=>({type,props});export const jsxs=jsx;",loader:'js'}));
   b.onLoad({filter:/.*/,namespace:'r'},()=>({contents:"let values=[],i=0;export function reset(){values=[]}export function render(c,p){i=0;return c(p)}export function useState(v){let n=i++;if(!(n in values))values[n]=v;return [values[n],x=>{values[n]=typeof x==='function'?x(values[n]):x}]}"}));
  }}]});
  const {Create,render,reset}=createRequire(import.meta.url)(target);let refreshed=0,calls=0;
  const props={novelId:3,disabled:false,onCreated:async()=>{refreshed++}};
  const walk=node=>Array.isArray(node)?node.flatMap(walk):node&&typeof node==='object'&&node.props?[node,...walk(node.props.children)]:[];
  globalThis.fetch=async(url,options)=>{calls++;assert.equal(url,'/api/novels/3/characters');assert.deepEqual(JSON.parse(options.body),{name:'Mira'});return {ok:true,json:async()=>({id:8,name:'Mira'})}};
  reset();let tree=walk(render(Create,props));tree.find(node=>node.props.id==='new-character-name').props.onChange({target:{value:' Mira '}});
  tree=walk(render(Create,props));await tree.find(node=>node.type==='form').props.onSubmit({preventDefault(){}});
  assert.equal(calls,1);assert.equal(refreshed,1);tree=walk(render(Create,props));assert.equal(tree.find(node=>node.props.id==='new-character-name').props.value,'');
 }finally{globalThis.fetch=oldFetch;rmSync(target,{force:true})}
});
