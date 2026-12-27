import {test} from 'node:test';
import assert from 'node:assert/strict';
import {build} from 'esbuild';
import {createRequire} from 'node:module';
import {fileURLToPath} from 'node:url';
import {rmSync} from 'node:fs';

test('cast upload requires authorization and displays grouped review',async()=>{
 const target=fileURLToPath(new URL('./.cast-review.cjs',import.meta.url)),oldFetch=globalThis.fetch;
 try{
  await build({stdin:{contents:"export {default as Review} from './CastReview.tsx';export {render,reset} from 'react';",resolveDir:fileURLToPath(new URL('../src',import.meta.url)),loader:'js'},outfile:target,bundle:true,platform:'node',format:'cjs',logLevel:'silent',plugins:[{name:'fake-react',setup(b){
   b.onResolve({filter:/^react$/},()=>({path:'react',namespace:'r'}));b.onResolve({filter:/^react\/jsx-runtime$/},()=>({path:'jsx',namespace:'j'}));
   b.onLoad({filter:/.*/,namespace:'j'},()=>({contents:"export const jsx=(type,props)=>({type,props});export const jsxs=jsx;export const Fragment='fragment';",loader:'js'}));
   b.onLoad({filter:/.*/,namespace:'r'},()=>({contents:"let values=[],i=0;export function reset(){values=[]}export function render(c,p){i=0;return c(p)}export function useState(v){let n=i++;if(!(n in values))values[n]=typeof v==='function'?v():v;return [values[n],x=>{values[n]=typeof x==='function'?x(values[n]):x}]}export function useEffect(){}"}));
  }}]});
  const {Review,render,reset}=createRequire(import.meta.url)(target);
  const walk=node=>Array.isArray(node)?node.flatMap(walk):node&&typeof node==='object'&&node.props?[node,...walk(node.props.children)]:[];
  const job={id:8,novel_id:2,filename:'episode.mp4',status:'completed',purpose:'cast',error:null};
  const complete={...job,result:{groups:[{id:1,segments:[{start:1,end:3,text:'A sample'}]}],ungrouped:[],truncated:false},assignments:{},suggestions:{}};
  let posts=0;globalThis.fetch=async(url,options)=>{if(options?.method==='POST'){posts++;assert.equal(options.body.get('cast_review'),'true');assert.equal(options.body.get('authorized'),'true');return {ok:true,json:async()=>job}}return {ok:true,json:async()=>url.endsWith('/cast-review')?complete:[job]}};
  const props={novelId:2,characters:[{id:7,name:'Ari',revision:1,voice_provider:'system'}],disabled:false,onChanged:async()=>{}};
  reset();let tree=walk(render(Review,props));tree.find(n=>n.props.id==='cast-video-2').props.onChange({target:{files:[new File(['video'],'episode.mp4')]}});
  tree=walk(render(Review,props));assert.equal(tree.find(n=>n.type==='button'&&n.props.children==='Upload and analyze cast').props.disabled,true);assert.equal(posts,0);
  tree.find(n=>n.type==='input'&&n.props.type==='checkbox').props.onChange({target:{checked:true}});tree=walk(render(Review,props));await tree.find(n=>n.type==='button'&&n.props.children==='Upload and analyze cast').props.onClick();
  tree=walk(render(Review,props));await tree.find(n=>n.type==='button'&&n.props.children==='Review cast').props.onClick();
  tree=walk(render(Review,props));assert.equal(posts,1);assert.ok(tree.some(n=>typeof n.type==='function'&&n.type.name==='CastGroup'&&n.props.group.id===1));
 }finally{globalThis.fetch=oldFetch;rmSync(target,{force:true})}
});

test('a voice group can be saved as narrator without creating a character',async()=>{
 const target=fileURLToPath(new URL('./.cast-narrator.cjs',import.meta.url)),oldFetch=globalThis.fetch;
 try{
  await build({stdin:{contents:"export {CastGroup} from './CastReview.tsx';export {render,reset} from 'react';",resolveDir:fileURLToPath(new URL('../src',import.meta.url)),loader:'js'},outfile:target,bundle:true,platform:'node',format:'cjs',logLevel:'silent',plugins:[{name:'fake-react',setup(b){
   b.onResolve({filter:/^react$/},()=>({path:'react',namespace:'r'}));b.onResolve({filter:/^react\/jsx-runtime$/},()=>({path:'jsx',namespace:'j'}));
   b.onLoad({filter:/.*/,namespace:'j'},()=>({contents:"export const jsx=(type,props)=>({type,props});export const jsxs=jsx;export const Fragment='fragment';",loader:'js'}));
   b.onLoad({filter:/.*/,namespace:'r'},()=>({contents:"let values=[],i=0;export function reset(){values=[]}export function render(c,p){i=0;return c(p)}export function useState(v){let n=i++;if(!(n in values))values[n]=typeof v==='function'?v():v;return [values[n],x=>{values[n]=typeof x==='function'?x(values[n]):x}]}export function useEffect(){}"}));
  }}]});
  const {CastGroup,render,reset}=createRequire(import.meta.url)(target);
  const walk=node=>Array.isArray(node)?node.flatMap(walk):node&&typeof node==='object'&&node.props?[node,...walk(node.props.children)]:[];
  const group={id:1,segments:[{start:1,end:3,text:'Narration'}]};let body=null;
  globalThis.fetch=async(_url,options)=>{body=JSON.parse(options.body);return {ok:true,json:async()=>({group_id:1,character_id:'narrator'})}};
  const props={job:{id:8},group,assigned:null,suggested:null,characters:[{id:7,name:'Ari',revision:1,voice_provider:'system'}],onSaved:async()=>{},onChanged:async()=>{}};
  reset();let tree=walk(render(CastGroup,props));assert.ok(tree.some(n=>n.type==='option'&&n.props.value==='narrator'));
  tree.find(n=>n.props.id==='cast-character-8-1').props.onChange({target:{value:'narrator'}});tree=walk(render(CastGroup,props));await tree.find(n=>n.type==='button'&&n.props.children==='Save match').props.onClick();
  assert.deepEqual(body,{character_id:'narrator'});
  reset();tree=walk(render(CastGroup,{...props,assigned:'narrator'}));assert.equal(tree.find(n=>n.props.id==='cast-character-8-1').props.value,'narrator');
 }finally{globalThis.fetch=oldFetch;rmSync(target,{force:true})}
});

test('suggestions are preselected for review, but saved matches take priority',async()=>{
 const target=fileURLToPath(new URL('./.cast-suggestions.cjs',import.meta.url)),oldFetch=globalThis.fetch;
 try{
  await build({stdin:{contents:"export {CastGroup} from './CastReview.tsx';export {render,reset} from 'react';",resolveDir:fileURLToPath(new URL('../src',import.meta.url)),loader:'js'},outfile:target,bundle:true,platform:'node',format:'cjs',logLevel:'silent',plugins:[{name:'fake-react',setup(b){
   b.onResolve({filter:/^react$/},()=>({path:'react',namespace:'r'}));b.onResolve({filter:/^react\/jsx-runtime$/},()=>({path:'jsx',namespace:'j'}));
   b.onLoad({filter:/.*/,namespace:'j'},()=>({contents:"export const jsx=(type,props)=>({type,props});export const jsxs=jsx;export const Fragment='fragment';",loader:'js'}));
   b.onLoad({filter:/.*/,namespace:'r'},()=>({contents:"let values=[],i=0;export function reset(){values=[]}export function render(c,p){i=0;return c(p)}export function useState(v){let n=i++;if(!(n in values))values[n]=typeof v==='function'?v():v;return [values[n],x=>{values[n]=typeof x==='function'?x(values[n]):x}]}export function useEffect(){}"}));
  }}]});
  const {CastGroup,render,reset}=createRequire(import.meta.url)(target);
  const walk=node=>Array.isArray(node)?node.flatMap(walk):node&&typeof node==='object'&&node.props?[node,...walk(node.props.children)]:[];
  const props={job:{id:8},group:{id:1,segments:[{start:1,end:3,text:'Speech'}]},assigned:null,suggested:'narrator',characters:[{id:7,name:'Ari',revision:1,voice_provider:'system'}],onSaved:async()=>{},onChanged:async()=>{}};
  let calls=0;globalThis.fetch=async(_url,options)=>{calls++;assert.equal(JSON.parse(options.body).character_id,7);return {ok:true,json:async()=>({group_id:1,character_id:7})}};
  reset();let tree=walk(render(CastGroup,props));assert.equal(tree.find(n=>n.props.id==='cast-character-8-1').props.value,'narrator');assert.equal(calls,0);
  tree.find(n=>n.props.id==='cast-character-8-1').props.onChange({target:{value:'7'}});tree=walk(render(CastGroup,props));assert.equal(tree.find(n=>n.props.id==='cast-character-8-1').props.value,'7');
  await tree.find(n=>n.type==='button'&&n.props.children==='Save match').props.onClick();assert.equal(calls,1);
  reset();tree=walk(render(CastGroup,{...props,assigned:7}));assert.equal(tree.find(n=>n.props.id==='cast-character-8-1').props.value,'7');
 }finally{globalThis.fetch=oldFetch;rmSync(target,{force:true})}
});
