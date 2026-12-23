import {test} from 'node:test';
import assert from 'node:assert/strict';
import {build} from 'esbuild';
import {createRequire} from 'node:module';
import {fileURLToPath} from 'node:url';
import {rmSync} from 'node:fs';

test('episode downloads show only verified available exports',async()=>{
 const target=fileURLToPath(new URL('./.episode-exports.cjs',import.meta.url)),oldFetch=globalThis.fetch;
 try{
  await build({stdin:{contents:"export {default as Exports,validExports} from './EpisodeExports.tsx';export {render,reset,runEffects} from 'react';",resolveDir:fileURLToPath(new URL('../src',import.meta.url)),loader:'js'},outfile:target,bundle:true,platform:'node',format:'cjs',logLevel:'silent',plugins:[{name:'fake-react',setup(build){
   build.onResolve({filter:/^react$/},()=>({path:'react',namespace:'fake-react'}));build.onResolve({filter:/^react\/jsx-runtime$/},()=>({path:'jsx',namespace:'fake-jsx'}));
   build.onLoad({filter:/.*/,namespace:'fake-jsx'},()=>({contents:"export const jsx=(type,props)=>({type,props});export const jsxs=jsx;export const Fragment='fragment';",loader:'js'}));
   build.onLoad({filter:/.*/,namespace:'fake-react'},()=>({contents:"let values=[],index=0,effects=[];export function reset(){values=[];index=0;effects=[]}export function render(component,props){index=0;return component(props)}export function runEffects(){effects.splice(0).forEach(fn=>fn())}export function useState(initial){let i=index++;if(!(i in values))values[i]=initial;return [values[i],v=>{values[i]=typeof v==='function'?v(values[i]):v}]}export function useEffect(fn){let i=index++;if(!(i in values)){values[i]=true;effects.push(fn)}}",loader:'js'}));
  }}]});
  const {Exports,validExports,render,reset,runEffects}=createRequire(import.meta.url)(target);
  const walk=node=>Array.isArray(node)?node.flatMap(walk):node&&typeof node==='object'&&node.props?[node,...walk(node.props.children)]:[];
  const response={mp4:true,mp3:true,m4a:false,srt:true};
  assert.equal(validExports(response),true);assert.equal(validExports({...response,m4a:'yes'}),false);
  globalThis.fetch=async()=>({ok:true,status:200,json:async()=>response});
  reset();render(Exports,{jobId:9});runEffects();await new Promise(resolve=>setImmediate(resolve));
  const tree=walk(render(Exports,{jobId:9}));
  assert.ok(tree.some(node=>node.type==='a'&&node.props.href==='/api/jobs/9/files/mp3'));
  assert.equal(tree.some(node=>node.type==='a'&&node.props.href==='/api/jobs/9/files/m4a'),false);
  assert.ok(tree.some(node=>node.type==='p'&&String(node.props.children).includes('older episodes')));
 }finally{globalThis.fetch=oldFetch;rmSync(target,{force:true})}
});
