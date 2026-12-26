import {test} from 'node:test';
import assert from 'node:assert/strict';
import {build} from 'esbuild';
import {createRequire} from 'node:module';
import {fileURLToPath} from 'node:url';
import {rmSync} from 'node:fs';

test('settings retain drafts and explain uncertain save outcomes', async()=>{
 const target=fileURLToPath(new URL('./.settings-recovery.cjs',import.meta.url));
 const oldFetch=globalThis.fetch;
 try{
  await build({stdin:{contents:`export {default as Rates} from './PlanningRates.tsx';export {render,reset,runEffects} from 'react';`,resolveDir:fileURLToPath(new URL('../src',import.meta.url)),loader:'js'},outfile:target,bundle:true,platform:'node',format:'cjs',logLevel:'silent',plugins:[{name:'fake-react',setup(build){
   build.onResolve({filter:/^react$/},()=>({path:'react',namespace:'fake-react'}));
   build.onResolve({filter:/^react\/jsx-runtime$/},()=>({path:'jsx',namespace:'fake-jsx'}));
   build.onLoad({filter:/.*/,namespace:'fake-jsx'},()=>({contents:`export const jsx=(type,props)=>({type,props});export const jsxs=jsx;export const Fragment='fragment';`,loader:'js'}));
   build.onLoad({filter:/.*/,namespace:'fake-react'},()=>({contents:`let values=[],index=0,effects=[];export function reset(){values=[];index=0;effects=[]}export function render(component,props){index=0;return component(props)}export function runEffects(){effects.splice(0).forEach(fn=>fn())}export function useState(initial){let i=index++;if(!(i in values))values[i]=initial;return [values[i],v=>{values[i]=typeof v==='function'?v(values[i]):v}]}export function useEffect(fn){let i=index++;if(!(i in values)){values[i]=true;effects.push(fn)}}`,loader:'js'}));
  }}]});
  const {Rates,render,reset,runEffects}=createRequire(import.meta.url)(target);
  let fail='network';
  globalThis.fetch=async (_url,options)=>{
   if(options?.method==='PUT'){
    if(fail==='network')throw new TypeError('network disconnected');
    if(fail==='conflict')return {ok:false,status:409};
    if(fail==='missing-revision')return {ok:true,json:async()=>({image_per_image:'0.5'})};
    if(fail==='partial')return {ok:true,json:async()=>({image_per_image:'0.5',revision:1})};
    return {ok:true,json:async()=>{throw new SyntaxError('bad response')}};
   }
   return {ok:true,status:200,json:async()=>({llm_per_1000_tokens:null,voice_per_1000_characters:null,image_per_image:null,video_per_second:null,sound_per_second:null,revision:0})};
  };
  const walk=node=>Array.isArray(node)?node.flatMap(walk):node&&typeof node==='object'&&node.props?[node,...walk(node.props.children)]:[];
  reset();render(Rates,{});runEffects();await new Promise(resolve=>setImmediate(resolve));
  let tree=walk(render(Rates,{}));tree.find(item=>item.props.id==='rate-image_per_image').props.onChange({target:{value:'0.5'}});
  tree=walk(render(Rates,{}));
  tree.find(item=>item.props.id==='rate-image_per_image').props.onChange({target:{value:'',validity:{badInput:true}}});
  tree=walk(render(Rates,{}));assert.equal(tree.find(item=>item.props.id==='rate-image_per_image').props.value,'0.5');
  assert.equal(tree.find(item=>item.type==='button'&&item.props.children==='Save planning rates').props.disabled,true);
  tree.find(item=>item.props.id==='rate-image_per_image').props.onChange({target:{value:'0.5',validity:{badInput:false}}});
  tree=walk(render(Rates,{}));await tree.find(item=>item.type==='button'&&item.props.children==='Save planning rates').props.onClick();
  tree=walk(render(Rates,{}));assert.equal(tree.find(item=>item.props.id==='rate-image_per_image').props.value,'0.5');
  assert.match(tree.find(item=>item.props.role==='alert').props.children,/may have completed/);
  fail='invalid';await tree.find(item=>item.type==='button'&&item.props.children==='Save planning rates').props.onClick();
  tree=walk(render(Rates,{}));assert.equal(tree.find(item=>item.props.id==='rate-image_per_image').props.value,'0.5');
  assert.match(tree.find(item=>item.props.role==='alert').props.children,/response was unreadable/);
  fail='missing-revision';await tree.find(item=>item.type==='button'&&item.props.children==='Save planning rates').props.onClick();
  tree=walk(render(Rates,{}));assert.equal(tree.find(item=>item.props.id==='rate-image_per_image').props.value,'0.5');
  assert.match(tree.find(item=>item.props.role==='alert').props.children,/response was invalid/);
  fail='partial';await tree.find(item=>item.type==='button'&&item.props.children==='Save planning rates').props.onClick();
  tree=walk(render(Rates,{}));assert.match(tree.find(item=>item.props.role==='alert').props.children,/response was invalid/);
  fail='conflict';await tree.find(item=>item.type==='button'&&item.props.children==='Save planning rates').props.onClick();
  tree=walk(render(Rates,{}));assert.equal(tree.find(item=>item.props.id==='rate-image_per_image').props.value,'0.5');
  assert.equal(tree.find(item=>item.type==='button'&&item.props.children==='Save planning rates').props.disabled,true);
  assert.ok(tree.some(item=>item.type==='button'&&item.props.children==='Discard draft and reload planning rates'));
 }finally{globalThis.fetch=oldFetch;rmSync(target,{force:true})}
});

test('provider settings preserve an edited draft after a conflict', async()=>{
 const target=fileURLToPath(new URL('./.provider-recovery.cjs',import.meta.url));
 const oldFetch=globalThis.fetch;
 try{
  await build({stdin:{contents:`export {default as Preferences} from './ProviderPreferences.tsx';export {render,reset,runEffects} from 'react';`,resolveDir:fileURLToPath(new URL('../src',import.meta.url)),loader:'js'},outfile:target,bundle:true,platform:'node',format:'cjs',logLevel:'silent',plugins:[{name:'fake-react',setup(build){
   build.onResolve({filter:/^react$/},()=>({path:'react',namespace:'fake-react'}));
   build.onResolve({filter:/^react\/jsx-runtime$/},()=>({path:'jsx',namespace:'fake-jsx'}));
   build.onLoad({filter:/.*/,namespace:'fake-jsx'},()=>({contents:`export const jsx=(type,props)=>({type,props});export const jsxs=jsx;export const Fragment='fragment';`,loader:'js'}));
   build.onLoad({filter:/.*/,namespace:'fake-react'},()=>({contents:`let values=[],index=0,effects=[];export function reset(){values=[];index=0;effects=[]}export function render(component,props){index=0;return component(props)}export function runEffects(){effects.splice(0).forEach(fn=>fn())}export function useState(initial){let i=index++;if(!(i in values))values[i]=initial;return [values[i],v=>{values[i]=typeof v==='function'?v(values[i]):v}]}export function useEffect(fn){let i=index++;if(!(i in values)){values[i]=true;effects.push(fn)}}`,loader:'js'}));
  }}]});
  const {Preferences,render,reset,runEffects}=createRequire(import.meta.url)(target);
  let submitted;
  globalThis.fetch=async (_url,options)=>{
   if(options?.method==='PUT'){submitted=JSON.parse(options.body);return {ok:false,status:409};}
   return {ok:true,status:200,json:async()=>({director:'mock',voice:null,image:null,video:null,lip_sync:null,revision:4,local_config:{piper_voice_map:null}})};
  };
  const walk=node=>Array.isArray(node)?node.flatMap(walk):node&&typeof node==='object'&&node.props?[node,...walk(node.props.children)]:[];
  reset();render(Preferences,{onSaved:()=>{}});runEffects();await new Promise(resolve=>setImmediate(resolve));
  let tree=walk(render(Preferences,{onSaved:()=>{}}));assert.ok(tree.some(item=>item.type==='option'&&item.props.value==='openai'));assert.ok(tree.some(item=>item.type==='option'&&item.props.value==='anthropic'));tree.find(item=>item.props.id==='local-ollama_model').props.onChange({target:{value:'local-draft'}});
  tree=walk(render(Preferences,{onSaved:()=>{}}));tree.find(item=>item.props.id==='continuity-provider').props.onChange({target:{value:'local_chat'}});
  tree=walk(render(Preferences,{onSaved:()=>{}}));tree.find(item=>item.props.id==='remote-runpod_image_endpoint_id').props.onChange({target:{value:'endpoint-one'}});
  tree=walk(render(Preferences,{onSaved:()=>{}}));tree.find(item=>item.props.id==='remote-runpod_director_model').props.onChange({target:{value:'model/one'}});
  tree=walk(render(Preferences,{onSaved:()=>{}}));await tree.find(item=>item.type==='button'&&item.props.children==='Save provider choices').props.onClick();
  tree=walk(render(Preferences,{onSaved:()=>{}}));
  assert.equal(submitted.expected_revision,4);assert.equal(submitted.revision,undefined);assert.equal(submitted.local_config.continuity_provider,'local_chat');
  assert.equal(submitted.local_config.runpod_image_endpoint_id,'endpoint-one');assert.equal(submitted.local_config.runpod_director_model,'model/one');
  assert.equal(tree.find(item=>item.props.id==='remote-runpod_image_endpoint_id').props.value,'endpoint-one');
  assert.equal(tree.find(item=>item.props.id==='local-ollama_model').props.value,'local-draft');
  assert.equal(tree.find(item=>item.type==='button'&&item.props.children==='Save provider choices').props.disabled,true);
  assert.ok(tree.some(item=>item.type==='button'&&item.props.children==='Discard draft and reload provider choices'));
 }finally{globalThis.fetch=oldFetch;rmSync(target,{force:true})}
});
