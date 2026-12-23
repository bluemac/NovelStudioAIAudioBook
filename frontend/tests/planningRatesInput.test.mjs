import {test} from 'node:test';
import assert from 'node:assert/strict';
import {build} from 'esbuild';
import {createRequire} from 'node:module';
import {fileURLToPath} from 'node:url';
import {rmSync} from 'node:fs';

test('an unfinished rate cannot save the previous value',async()=>{
 const target=fileURLToPath(new URL('./.planning-inputs.cjs',import.meta.url)),originalFetch=globalThis.fetch;
 try{
  await build({stdin:{contents:"export {default as Rates} from './PlanningRates.tsx';export {render,reset,runEffects} from 'react';",resolveDir:fileURLToPath(new URL('../src',import.meta.url)),loader:'js'},outfile:target,bundle:true,platform:'node',format:'cjs',logLevel:'silent',plugins:[{name:'fake-react',setup(build){
   build.onResolve({filter:/^react$/},()=>({path:'react',namespace:'react-test'}));build.onResolve({filter:/^react\/jsx-runtime$/},()=>({path:'jsx',namespace:'jsx-test'}));
   build.onLoad({filter:/.*/,namespace:'jsx-test'},()=>({contents:'export const jsx=(type,props)=>({type,props});export const jsxs=jsx;export const Fragment="fragment";',loader:'js'}));
   build.onLoad({filter:/.*/,namespace:'react-test'},()=>({contents:"let values=[],index=0,effects=[];export function reset(){values=[];index=0;effects=[]}export function render(c,p){index=0;return c(p)}export function runEffects(){effects.splice(0).forEach(f=>f())}export function useState(initial){let i=index++;if(!(i in values))values[i]=initial;return [values[i],v=>{values[i]=typeof v==='function'?v(values[i]):v}]}export function useEffect(f){let i=index++;if(!(i in values)){values[i]=true;effects.push(f)}}export default {};",loader:'js'}));
  }}]});
  const {Rates,render,reset,runEffects}=createRequire(import.meta.url)(target);
  globalThis.fetch=async()=>({ok:true,status:200,json:async()=>({revision:1,llm_per_1000_tokens:'1',voice_per_1000_characters:null,image_per_image:null,video_per_second:null,sound_per_second:null})});
  const walk=node=>Array.isArray(node)?node.flatMap(walk):node&&typeof node==='object'&&node.props?[node,...walk(node.props.children)]:[];
  const save=tree=>tree.find(n=>n.type==='button'&&n.props.children==='Save planning rates');
  reset();render(Rates,{});runEffects();await new Promise(resolve=>setImmediate(resolve));
  let tree=walk(render(Rates,{}));assert.equal(save(tree).props.disabled,false);
  tree.find(n=>n.props.id==='rate-llm_per_1000_tokens').props.onChange({target:{value:'',validity:{badInput:true}}});
  tree=walk(render(Rates,{}));assert.equal(save(tree).props.disabled,true);assert.ok(tree.some(n=>n.props.role==='alert'));
  tree.find(n=>n.props.id==='rate-llm_per_1000_tokens').props.onChange({target:{value:'',validity:{badInput:false}}});
  tree=walk(render(Rates,{}));assert.equal(save(tree).props.disabled,false);assert.equal(tree.find(n=>n.props.id==='rate-llm_per_1000_tokens').props.value,'');
 }finally{globalThis.fetch=originalFetch;rmSync(target,{force:true})}
});
