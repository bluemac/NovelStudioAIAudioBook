import {test} from 'node:test';
import assert from 'node:assert/strict';
import {build} from 'esbuild';
import {createRequire} from 'node:module';
import {fileURLToPath} from 'node:url';
import {rmSync} from 'node:fs';

test('voice sample extraction requires authorization and can be selected for a character',async()=>{
 const target=fileURLToPath(new URL('./.video-voice-sample.cjs',import.meta.url)),originalFetch=globalThis.fetch;
 try{
  await build({stdin:{contents:"export {default as Sample} from './VideoVoiceSample.tsx';export {render,reset} from 'react';",resolveDir:fileURLToPath(new URL('../src',import.meta.url)),loader:'js'},outfile:target,bundle:true,platform:'node',format:'cjs',logLevel:'silent',plugins:[{name:'fake-react',setup(b){
   b.onResolve({filter:/^react$/},()=>({path:'react',namespace:'r'}));b.onResolve({filter:/^react\/jsx-runtime$/},()=>({path:'jsx',namespace:'j'}));
   b.onLoad({filter:/.*/,namespace:'j'},()=>({contents:"export const jsx=(type,props)=>({type,props});export const jsxs=jsx;export const Fragment='fragment';",loader:'js'}));
   b.onLoad({filter:/.*/,namespace:'r'},()=>({contents:"let values=[],i=0;export function reset(){values=[]}export function render(c,p){i=0;return c(p)}export function useState(v){let n=i++;if(!(n in values))values[n]=v;return [values[n],x=>{values[n]=typeof x==='function'?x(values[n]):x}]}export function useEffect(f){f()}export function useRef(v){return {current:v}}"}));
  }}]});
  const {Sample,render,reset}=createRequire(import.meta.url)(target);
  const walk=node=>Array.isArray(node)?node.flatMap(walk):node&&typeof node==='object'&&node.props?[node,...walk(node.props.children)]:[];
  let selected=null,calls=0,refreshed=0;const props={characterId:7,revision:3,disabled:false,onUse:file=>{selected=file},onVoiceAssigned:async()=>{refreshed++}};
  globalThis.fetch=async(url,options)=>{calls++;if(url.endsWith('/auto-select-system-voice')){assert.equal(options.body.get('expected_revision'),'3');return {ok:true,json:async()=>({character_id:7,voice_id:'en-sc',provider:'system',revision:4})}}assert.equal(url,'/api/characters/7/video-voice-sample');assert.equal(options.body.get('authorized'),'true');assert.equal(options.body.get('start'),'0');assert.equal(options.body.get('end'),'10');return {ok:true,blob:async()=>new Blob([new Uint8Array(80)],{type:'audio/wav'})}};
  reset();let tree=walk(render(Sample,props));tree.find(n=>n.props.id==='voice-video-7').props.onChange({currentTarget:{files:[new File(['video'],'video.mp4',{type:'video/mp4'})]}});
  tree=walk(render(Sample,props));assert.equal(tree.find(n=>n.type==='button'&&n.props.children==='Extract sample').props.disabled,true);assert.equal(calls,0);
  tree.find(n=>n.type==='input'&&n.props.type==='checkbox').props.onChange({target:{checked:true}});
  tree=walk(render(Sample,props));await tree.find(n=>n.type==='button'&&n.props.children==='Extract sample').props.onClick();
  render(Sample,props);tree=walk(render(Sample,props));assert.ok(tree.some(n=>n.type==='audio'));
  tree.find(n=>n.type==='button'&&n.props.children==='Use this sample for this character').props.onClick();assert.equal(selected.name,'video-voice-sample.wav');assert.equal(calls,1);
  await tree.find(n=>n.type==='button'&&n.props.children==='Automatically select a system voice').props.onClick();assert.equal(calls,2);assert.equal(refreshed,1);
 }finally{globalThis.fetch=originalFetch;rmSync(target,{force:true})}
});
