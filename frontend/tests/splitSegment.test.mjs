import {test} from 'node:test';
import assert from 'node:assert/strict';
import {build} from 'esbuild';
import {createRequire} from 'node:module';
import {fileURLToPath} from 'node:url';
import {rmSync} from 'node:fs';

test('split preserves source, delivery, original offset and trailing pause',async()=>{
 const target=fileURLToPath(new URL('./.split-segment-test.cjs',import.meta.url));
 try{
  await build({entryPoints:[fileURLToPath(new URL('../src/splitSegment.ts',import.meta.url))],outfile:target,bundle:true,platform:'node',format:'cjs',logLevel:'silent'});
  const {splitSegment,segmentSplitIndex}=createRequire(import.meta.url)(target);
  const original={id:'old',text:'First line\n  then the second.',kind:'dialogue',speaker:'Mira',emotion:'fear',pause_after:0.8,start_offset:4};
  const [first,second]=splitSegment(original,'new');
  assert.equal(first.text+second.text,original.text);
  assert.equal(first.id,'old');assert.equal(second.id,'new');
  assert.equal(first.start_offset,4);assert.equal(second.start_offset,null);
  assert.equal(first.pause_after,0);assert.equal(second.pause_after,0.8);
  assert.equal(second.speaker,'Mira');assert.equal(second.emotion,'fear');
  assert.equal(segmentSplitIndex('  unbroken  '),null);
  assert.equal(splitSegment({...original,subtitle_text:'custom'},'new'),null);
  assert.equal(splitSegment({...original,text:'one'},'new'),null);
 }finally{rmSync(target,{force:true})}
});

test('scene editor applies the split only when the segment can be safely divided',async()=>{
 const target=fileURLToPath(new URL('./.split-editor-test.cjs',import.meta.url));
 try{
  await build({stdin:{contents:"export {default as Editor} from './SceneEditor.tsx';export {render} from 'react';",resolveDir:fileURLToPath(new URL('../src',import.meta.url)),loader:'js'},outfile:target,bundle:true,platform:'node',format:'cjs',logLevel:'silent',plugins:[{name:'fake-react',setup(b){
   b.onResolve({filter:/^react$/},()=>({path:'react',namespace:'fake-react'}));b.onResolve({filter:/^react\/jsx-runtime$/},()=>({path:'jsx',namespace:'fake-jsx'}));
   b.onLoad({filter:/.*/,namespace:'fake-jsx'},()=>({contents:"export const jsx=(type,props)=>({type,props});export const jsxs=jsx;export const Fragment='fragment';",loader:'js'}));
   b.onLoad({filter:/.*/,namespace:'fake-react'},()=>({contents:"export function render(component,props){return component(props)}export function useState(v){return [v,()=>{}]}export function useRef(v){return {current:v}}export function useEffect(){}",loader:'js'}));
  }}]});
  const {Editor,render}=createRequire(import.meta.url)(target);
  const walk=node=>Array.isArray(node)?node.flatMap(walk):node&&typeof node==='object'&&node.props?[node,...walk(node.props.children)]:[];
  const plan={scenes:[{id:'one',description:'Forest',visual_prompt:'forest',camera:'static',segments:[{id:'old',kind:'dialogue',speaker:'Mira',text:'The gate opens.',emotion:'fear'}]}]};
  let saved;const props={value:JSON.stringify(plan),onChange:value=>saved=JSON.parse(value),regenerate:[],onRegenerate:()=>{},regenerateSpeech:[],onRegenerateSpeech:()=>{},regenerateSounds:[],onRegenerateSounds:()=>{},sounds:[],images:[],references:[],imageProvider:'mock'};
  let button=walk(render(Editor,props)).find(node=>node.type==='button'&&node.props.children==='Split segment at word boundary');
  assert.equal(button.props.disabled,false);button.props.onClick();
  assert.equal(saved.scenes[0].segments.length,2);
  assert.equal(saved.scenes[0].segments.map(item=>item.text).join(''),'The gate opens.');
  plan.scenes[0].segments[0].subtitle_text='Custom subtitle';
  button=walk(render(Editor,{...props,value:JSON.stringify(plan)})).find(node=>node.type==='button'&&node.props.children==='Split segment at word boundary');
  assert.equal(button.props.disabled,true);
 }finally{rmSync(target,{force:true})}
});
