import {test} from 'node:test';
import assert from 'node:assert/strict';
import {build} from 'esbuild';
import {createRequire} from 'node:module';
import {fileURLToPath} from 'node:url';
import {rmSync} from 'node:fs';

test('a reviewed paid sound can be applied to only the chosen cue',async()=>{
 const target=fileURLToPath(new URL('./.cue-paid.cjs',import.meta.url));
 const oldStorage=globalThis.localStorage;
 try{
  await build({stdin:{contents:"export {default as Editor} from './SceneEditor.tsx';export {default as Paid} from './PaidSoundGenerator.tsx';export {render,reset} from 'react';",resolveDir:fileURLToPath(new URL('../src',import.meta.url)),loader:'js'},outfile:target,bundle:true,platform:'node',format:'cjs',logLevel:'silent',plugins:[{name:'fake-react',setup(b){
   b.onResolve({filter:/^react$/},()=>({path:'react',namespace:'fake-react'}));b.onResolve({filter:/^react\/jsx-runtime$/},()=>({path:'jsx',namespace:'fake-jsx'}));
   b.onLoad({filter:/.*/,namespace:'fake-jsx'},()=>({contents:"export const jsx=(type,props)=>({type,props});export const jsxs=jsx;export const Fragment='fragment';",loader:'js'}));
   b.onLoad({filter:/.*/,namespace:'fake-react'},()=>({contents:"let values=[],index=0;export function reset(){values=[];index=0}export function render(component,props){index=0;return component(props)}export function useState(initial){let i=index++;if(!(i in values))values[i]=typeof initial==='function'?initial():initial;return [values[i],v=>{values[i]=typeof v==='function'?v(values[i]):v}]}export function useRef(value){let i=index++;if(!(i in values))values[i]={current:value};return values[i]}export function useEffect(){}",loader:'js'}));
  }}]});
  const {Editor,Paid,render,reset}=createRequire(import.meta.url)(target);
  const walk=node=>Array.isArray(node)?node.flatMap(walk):node&&typeof node==='object'&&node.props?[node,...walk(node.props.children)]:[];
  const sound={id:7,name:'Thunder',source_type:'elevenlabs',generation_json:JSON.stringify({prompt:'distant thunder',duration:3})};
  const cue={id:'cue-1',asset_id:7,offset:2,volume:0.4},other={id:'cue-2',asset_id:7,offset:3,volume:0.2};
  const plan={scenes:[{id:'one',timeline_id:'scene-1',description:'First',visual_prompt:'forest',camera:'static',segments:[],sound_cues:[cue,other]}]};
  let updated='';const props={value:JSON.stringify(plan),onChange:value=>updated=value,regenerate:[],onRegenerate:()=>{},regenerateSpeech:[],onRegenerateSpeech:()=>{},regenerateSounds:[],onRegenerateSounds:()=>{},sounds:[sound],images:[],references:[],imageProvider:'mock',novelId:1,onSoundCreated:async()=>{}};
  reset();let tree=walk(render(Editor,props));const buttons=tree.filter(node=>node.type==='button'&&node.props.children==='Prepare paid variation for this cue');assert.equal(buttons.length,2);buttons[0].props.onClick();
  tree=walk(render(Editor,props));const generator=tree.find(node=>node.type===Paid);assert.ok(generator);assert.equal(generator.props.initialSound.id,7);generator.props.onUseSound(12);
  const next=JSON.parse(updated);assert.equal(next.scenes[0].sound_cues[0].asset_id,12);assert.equal(next.scenes[0].sound_cues[0].offset,2);assert.equal(next.scenes[0].sound_cues[1].asset_id,7);
  reset();tree=walk(render(Editor,props));tree.filter(node=>node.type==='button'&&node.props.children==='Prepare paid variation for this cue')[0].props.onClick();
  const changed=structuredClone(plan);changed.scenes[0].sound_cues[0].asset_id=99;tree=walk(render(Editor,{...props,value:JSON.stringify(changed)}));assert.equal(tree.some(node=>node.type===Paid),false);
  globalThis.localStorage={getItem:()=>null};reset();tree=walk(render(Paid,{novelId:1,sounds:[sound],initialSound:sound,onCreated:async()=>{},instanceId:'cue-test'}));
  assert.equal(tree.find(node=>node.props.id==='paid-sound-1-cue-test-prompt').props.value,'distant thunder');
  assert.equal(tree.find(node=>node.props.id==='paid-sound-1-cue-test-duration').props.value,'3');
  assert.equal(tree.find(node=>node.type==='button'&&node.props.children==='Review sound cost').props.disabled,false);
 }finally{globalThis.localStorage=oldStorage;rmSync(target,{force:true})}
});
