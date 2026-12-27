import {test} from 'node:test';
import assert from 'node:assert/strict';
import {build} from 'esbuild';
import {createRequire} from 'node:module';
import {fileURLToPath} from 'node:url';
import {rmSync} from 'node:fs';

test('a timed dialogue match fills a character clip for review',async()=>{
 const target=fileURLToPath(new URL('./.clip-suggestion.cjs',import.meta.url)),oldFetch=globalThis.fetch;
 try{
  await build({stdin:{contents:"export {default as Picker} from './CharacterClipSuggestion.tsx';export {render,reset} from 'react';",resolveDir:fileURLToPath(new URL('../src',import.meta.url)),loader:'js'},outfile:target,bundle:true,platform:'node',format:'cjs',logLevel:'silent',plugins:[{name:'fake-react',setup(b){
   b.onResolve({filter:/^react$/},()=>({path:'react',namespace:'r'}));b.onResolve({filter:/^react\/jsx-runtime$/},()=>({path:'jsx',namespace:'j'}));
   b.onLoad({filter:/.*/,namespace:'j'},()=>({contents:"export const jsx=(type,props)=>({type,props});export const jsxs=jsx;export const Fragment='fragment';",loader:'js'}));
   b.onLoad({filter:/.*/,namespace:'r'},()=>({contents:"let values=[],i=0;export function reset(){values=[]}export function render(c,p){i=0;return c(p)}export function useState(v){let n=i++;if(!(n in values))values[n]=v;return [values[n],x=>{values[n]=typeof x==='function'?x(values[n]):x}]}"}));
  }}]});
  const {Picker,render,reset}=createRequire(import.meta.url)(target);
  const walk=node=>Array.isArray(node)?node.flatMap(walk):node&&typeof node==='object'&&node.props?[node,...walk(node.props.children)]:[];
  let chosen=null;const props={novelId:2,characterId:7,chapters:[{id:3,title:'Chapter',plan:'{}'}],disabled:false,onSelect:match=>{chosen=match}};
  globalThis.fetch=async(url)=>url.includes('transcription-voice-suggestion')?{ok:true,json:async()=>({character_id:7,transcription_id:8,chapter_id:3,suggestion:{start:5,end:11,dialogue:'We will see the stars tonight.'}})}:{ok:true,json:async()=>[{id:8,filename:'video.mp4',status:'completed',has_timings:true}]};
  reset();let tree=walk(render(Picker,props));await tree.find(n=>n.type==='button'&&n.props.children==='Load transcripts and chapters').props.onClick();
  tree=walk(render(Picker,props));await tree.find(n=>n.type==='button'&&n.props.children==='Automatically select dialogue segment').props.onClick();
  assert.deepEqual(chosen,{start:5,end:11,dialogue:'We will see the stars tonight.'});
 }finally{globalThis.fetch=oldFetch;rmSync(target,{force:true})}
});
