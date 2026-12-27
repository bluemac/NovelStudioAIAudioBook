import {test} from 'node:test';
import assert from 'node:assert/strict';
import {build} from 'esbuild';
import {createRequire} from 'node:module';
import {fileURLToPath} from 'node:url';
import {rmSync} from 'node:fs';

test('image analysis fills empty fields and preserves the user draft',async()=>{
 const target=fileURLToPath(new URL('./.reference-vision.cjs',import.meta.url)),oldFetch=globalThis.fetch;
 try{
  await build({stdin:{contents:"export {ReferenceCard} from './ReferenceGallery.tsx';export {render,reset} from 'react';",resolveDir:fileURLToPath(new URL('../src',import.meta.url)),loader:'js'},outfile:target,bundle:true,platform:'node',format:'cjs',logLevel:'silent',plugins:[{name:'fake-react',setup(b){
   b.onResolve({filter:/^react$/},()=>({path:'react',namespace:'r'}));b.onResolve({filter:/^react\/jsx-runtime$/},()=>({path:'jsx',namespace:'j'}));
   b.onLoad({filter:/.*/,namespace:'j'},()=>({contents:"export const jsx=(type,props)=>({type,props});export const jsxs=jsx;export const Fragment='fragment';",loader:'js'}));
   b.onLoad({filter:/.*/,namespace:'r'},()=>({contents:"let values=[],i=0;export function reset(){values=[]}export function render(c,p){i=0;return c(p)}export function useState(v){let n=i++;if(!(n in values))values[n]=typeof v==='function'?v():v;return [values[n],x=>{values[n]=typeof x==='function'?x(values[n]):x}]}export function useRef(v){let n=i++;if(!(n in values))values[n]={current:v};return values[n]}export function useEffect(){}"}));
  }}]});
  const {ReferenceCard,render,reset}=createRequire(import.meta.url)(target);
  const item={id:12,character_id:1,revision:0,image_asset_id:4,label:'',angle:'',expression:'',pose:'',approved:false,start_chapter:null,end_chapter:null};
  const props={item,characterId:1,reload:async()=>[item]};
  const walk=node=>Array.isArray(node)?node.flatMap(walk):node&&typeof node==='object'&&node.props?[node,...walk(node.props.children)]:[];
  globalThis.fetch=async(url,options)=>{assert.equal(url,'/api/characters/1/references/12/analyze-image');assert.equal(options.method,'POST');return {ok:true,status:200,json:async()=>({character_id:1,reference_id:12,image_asset_id:4,label:'Portrait',angle:'front',expression:'calm',pose:'standing'})}};
  reset();let tree=walk(render(ReferenceCard,props));tree.find(n=>n.props.id==='reference-12-label').props.onChange({target:{value:'My label'}});
  tree=walk(render(ReferenceCard,props));await tree.find(n=>n.type==='button'&&n.props.children==='Analyze image and fill empty fields').props.onClick();
  tree=walk(render(ReferenceCard,props));assert.equal(tree.find(n=>n.props.id==='reference-12-label').props.value,'My label');assert.equal(tree.find(n=>n.props.id==='reference-12-angle').props.value,'front');assert.equal(tree.find(n=>n.props.id==='reference-12-expression').props.value,'calm');assert.equal(tree.find(n=>n.props.id==='reference-12-pose').props.value,'standing');
 }finally{globalThis.fetch=oldFetch;rmSync(target,{force:true})}
});

test('adding a candidate starts local analysis and attaches suggestions for review',async()=>{
 const target=fileURLToPath(new URL('./.reference-vision-add.cjs',import.meta.url)),oldFetch=globalThis.fetch,oldWindow=globalThis.window;
 try{
  await build({stdin:{contents:"export {default as Gallery} from './ReferenceGallery.tsx';export {render,reset,setAt} from 'react';",resolveDir:fileURLToPath(new URL('../src',import.meta.url)),loader:'js'},outfile:target,bundle:true,platform:'node',format:'cjs',logLevel:'silent',plugins:[{name:'fake-react',setup(b){
   b.onResolve({filter:/^react$/},()=>({path:'react',namespace:'r'}));b.onResolve({filter:/^react\/jsx-runtime$/},()=>({path:'jsx',namespace:'j'}));
   b.onLoad({filter:/.*/,namespace:'j'},()=>({contents:"export const jsx=(type,props)=>({type,props});export const jsxs=jsx;export const Fragment='fragment';",loader:'js'}));
   b.onLoad({filter:/.*/,namespace:'r'},()=>({contents:"let values=[],i=0;export function reset(){values=[]}export function setAt(n,v){values[n]=v}export function render(c,p){i=0;return c(p)}export function useState(v){let n=i++;if(!(n in values))values[n]=typeof v==='function'?v():v;return [values[n],x=>{values[n]=typeof x==='function'?x(values[n]):x}]}export function useRef(v){let n=i++;if(!(n in values))values[n]={current:v};return values[n]}export function useEffect(){}"}));
  }}]});
  const {Gallery,render,reset,setAt}=createRequire(import.meta.url)(target);
  const walk=node=>Array.isArray(node)?node.flatMap(walk):node&&typeof node==='object'&&node.props?[node,...walk(node.props.children)]:[];
  const item={id:12,character_id:1,revision:0,image_asset_id:4,label:'',angle:'',expression:'',pose:'',approved:0,start_chapter:null,end_chapter:null};
  let analyzed=0;globalThis.window={localStorage:{getItem:()=>null,setItem:()=>{},removeItem:()=>{}}};
  globalThis.fetch=async(url,options)=>{let data;if(url.endsWith('/analyze-image')){analyzed++;data={character_id:1,reference_id:12,image_asset_id:4,label:'Portrait',angle:'front',expression:'calm',pose:'standing'}}else if(options?.method==='POST')data=item;else if(url.endsWith('/reference-jobs'))data=[];else data=[item];return {ok:true,status:200,json:async()=>data}};
  const props={characterId:1,images:[{id:4,name:'Frame'}],provider:'mock'};reset();render(Gallery,props);setAt(0,true);setAt(10,true);
  let tree=walk(render(Gallery,props));const picker=tree.find(n=>typeof n.type==='function'&&n.type.name==='IllustrationPicker');assert.ok(picker);picker.props.onChange('4');
  tree=walk(render(Gallery,props));await tree.find(n=>n.type==='button'&&n.props.children==='Add candidate').props.onClick();
  await new Promise(resolve=>setImmediate(resolve));tree=walk(render(Gallery,props));const card=tree.find(n=>typeof n.type==='function'&&n.type.name==='ReferenceCard');assert.equal(analyzed,1);assert.equal(card.props.suggestions.angle,'front');
 }finally{globalThis.fetch=oldFetch;globalThis.window=oldWindow;rmSync(target,{force:true})}
});

test('adding another candidate remains available while image analysis is waiting',async()=>{
 const target=fileURLToPath(new URL('./.reference-vision-background.cjs',import.meta.url)),oldFetch=globalThis.fetch,oldWindow=globalThis.window;
 try{
  await build({stdin:{contents:"export {default as Gallery} from './ReferenceGallery.tsx';export {render,reset,setAt} from 'react';",resolveDir:fileURLToPath(new URL('../src',import.meta.url)),loader:'js'},outfile:target,bundle:true,platform:'node',format:'cjs',logLevel:'silent',plugins:[{name:'fake-react',setup(b){
   b.onResolve({filter:/^react$/},()=>({path:'react',namespace:'r'}));b.onResolve({filter:/^react\/jsx-runtime$/},()=>({path:'jsx',namespace:'j'}));
   b.onLoad({filter:/.*/,namespace:'j'},()=>({contents:"export const jsx=(type,props)=>({type,props});export const jsxs=jsx;export const Fragment='fragment';",loader:'js'}));
   b.onLoad({filter:/.*/,namespace:'r'},()=>({contents:"let values=[],i=0;export function reset(){values=[]}export function setAt(n,v){values[n]=v}export function render(c,p){i=0;return c(p)}export function useState(v){let n=i++;if(!(n in values))values[n]=typeof v==='function'?v():v;return [values[n],x=>{values[n]=typeof x==='function'?x(values[n]):x}]}export function useRef(v){let n=i++;if(!(n in values))values[n]={current:v};return values[n]}export function useEffect(){}"}));
  }}]});
  const {Gallery,render,reset,setAt}=createRequire(import.meta.url)(target);
  const walk=node=>Array.isArray(node)?node.flatMap(walk):node&&typeof node==='object'&&node.props?[node,...walk(node.props.children)]:[];
  const item={id:12,character_id:1,revision:0,image_asset_id:4,label:'',angle:'',expression:'',pose:'',approved:0,start_chapter:null,end_chapter:null};
  globalThis.window={localStorage:{getItem:()=>null,setItem:()=>{},removeItem:()=>{}}};
  let resolveAnalysis;globalThis.fetch=async(url,options)=>{if(url.endsWith('/analyze-image'))return new Promise(resolve=>{resolveAnalysis=resolve});let data;if(options?.method==='POST')data=item;else if(url.endsWith('/reference-jobs'))data=[];else data=[item];return {ok:true,status:200,json:async()=>data}};
  const props={characterId:1,images:[{id:4,name:'First'},{id:5,name:'Second'}],provider:'mock'};reset();render(Gallery,props);setAt(0,true);setAt(10,true);
  let tree=walk(render(Gallery,props));tree.find(n=>typeof n.type==='function'&&n.type.name==='IllustrationPicker').props.onChange('4');
  tree=walk(render(Gallery,props));await Promise.race([tree.find(n=>n.type==='button'&&n.props.children==='Add candidate').props.onClick(),new Promise((_,reject)=>setTimeout(()=>reject(new Error('Adding is blocked by analysis')),1000))]);
  tree=walk(render(Gallery,props));tree.find(n=>typeof n.type==='function'&&n.type.name==='IllustrationPicker').props.onChange('5');
  tree=walk(render(Gallery,props));assert.equal(tree.find(n=>n.type==='button'&&n.props.children==='Add candidate').props.disabled,false);
  resolveAnalysis({ok:true,status:200,json:async()=>({character_id:1,reference_id:12,image_asset_id:4,label:'Portrait',angle:'front',expression:'calm',pose:'standing'})});await new Promise(resolve=>setImmediate(resolve));
 }finally{globalThis.fetch=oldFetch;globalThis.window=oldWindow;rmSync(target,{force:true})}
});

test('numeric placeholders can be cleared without removing other edits',async()=>{
 const target=fileURLToPath(new URL('./.reference-placeholders.cjs',import.meta.url));
 try{
  await build({stdin:{contents:"export {ReferenceCard} from './ReferenceGallery.tsx';export {render,reset} from 'react';",resolveDir:fileURLToPath(new URL('../src',import.meta.url)),loader:'js'},outfile:target,bundle:true,platform:'node',format:'cjs',logLevel:'silent',plugins:[{name:'fake-react',setup(b){
   b.onResolve({filter:/^react$/},()=>({path:'react',namespace:'r'}));b.onResolve({filter:/^react\/jsx-runtime$/},()=>({path:'jsx',namespace:'j'}));
   b.onLoad({filter:/.*/,namespace:'j'},()=>({contents:"export const jsx=(type,props)=>({type,props});export const jsxs=jsx;export const Fragment='fragment';",loader:'js'}));
   b.onLoad({filter:/.*/,namespace:'r'},()=>({contents:"let values=[],i=0;export function reset(){values=[]}export function render(c,p){i=0;return c(p)}export function useState(v){let n=i++;if(!(n in values))values[n]=typeof v==='function'?v():v;return [values[n],x=>{values[n]=typeof x==='function'?x(values[n]):x}]}export function useRef(v){let n=i++;if(!(n in values))values[n]={current:v};return values[n]}export function useEffect(){}"}));
  }}]});
  const {ReferenceCard,render,reset}=createRequire(import.meta.url)(target);
  const item={id:12,character_id:1,revision:0,image_asset_id:4,label:'My label',angle:'0.0',expression:'calm',pose:'0.0',approved:false,start_chapter:null,end_chapter:null};
  const props={item,characterId:1,reload:async()=>[item]};const walk=node=>Array.isArray(node)?node.flatMap(walk):node&&typeof node==='object'&&node.props?[node,...walk(node.props.children)]:[];
  reset();let tree=walk(render(ReferenceCard,props));tree.find(n=>n.type==='button'&&n.props.children==='Clear numeric placeholders').props.onClick();
  tree=walk(render(ReferenceCard,props));assert.equal(tree.find(n=>n.props.id==='reference-12-angle').props.value,'');assert.equal(tree.find(n=>n.props.id==='reference-12-pose').props.value,'');assert.equal(tree.find(n=>n.props.id==='reference-12-label').props.value,'My label');assert.equal(tree.find(n=>n.props.id==='reference-12-expression').props.value,'calm');
 }finally{rmSync(target,{force:true})}
});

test('unusable analysis output is not presented as successful',async()=>{
 const target=fileURLToPath(new URL('./.reference-invalid-output.cjs',import.meta.url)),oldFetch=globalThis.fetch;
 try{
  await build({stdin:{contents:"export {ReferenceCard} from './ReferenceGallery.tsx';export {render,reset} from 'react';",resolveDir:fileURLToPath(new URL('../src',import.meta.url)),loader:'js'},outfile:target,bundle:true,platform:'node',format:'cjs',logLevel:'silent',plugins:[{name:'fake-react',setup(b){
   b.onResolve({filter:/^react$/},()=>({path:'react',namespace:'r'}));b.onResolve({filter:/^react\/jsx-runtime$/},()=>({path:'jsx',namespace:'j'}));
   b.onLoad({filter:/.*/,namespace:'j'},()=>({contents:"export const jsx=(type,props)=>({type,props});export const jsxs=jsx;export const Fragment='fragment';",loader:'js'}));
   b.onLoad({filter:/.*/,namespace:'r'},()=>({contents:"let values=[],i=0;export function reset(){values=[]}export function render(c,p){i=0;return c(p)}export function useState(v){let n=i++;if(!(n in values))values[n]=typeof v==='function'?v():v;return [values[n],x=>{values[n]=typeof x==='function'?x(values[n]):x}]}export function useRef(v){let n=i++;if(!(n in values))values[n]={current:v};return values[n]}export function useEffect(){}"}));
  }}]});
  const {ReferenceCard,render,reset}=createRequire(import.meta.url)(target);
  const item={id:12,character_id:1,revision:0,image_asset_id:4,label:'',angle:'',expression:'',pose:'',approved:false,start_chapter:null,end_chapter:null};
  const props={item,characterId:1,reload:async()=>[item]};const walk=node=>Array.isArray(node)?node.flatMap(walk):node&&typeof node==='object'&&node.props?[node,...walk(node.props.children)]:[];
  globalThis.fetch=async()=>({ok:true,status:200,json:async()=>({character_id:1,reference_id:12,image_asset_id:4,label:'',angle:'0.0',expression:'',pose:'0.0'})});
  reset();let tree=walk(render(ReferenceCard,props));await tree.find(n=>n.type==='button'&&n.props.children==='Analyze image and fill empty fields').props.onClick();
  tree=walk(render(ReferenceCard,props));assert.equal(tree.find(n=>n.props.id==='reference-12-angle').props.value,'');assert.ok(tree.some(n=>n.props.role==='alert'&&String(n.props.children).includes('usable details')));
 }finally{globalThis.fetch=oldFetch;rmSync(target,{force:true})}
});
