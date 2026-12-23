import {test} from 'node:test';
import assert from 'node:assert/strict';
import {build} from 'esbuild';
import {createRequire} from 'node:module';
import {fileURLToPath} from 'node:url';
import {rmSync} from 'node:fs';

test('optional speech offset clears only when the editor commits a blank',async()=>{
 const target=fileURLToPath(new URL('./.timeline-input-test.cjs',import.meta.url));
 try {
  await build({stdin:{contents:"export {default as TimelineGraph} from './TimelineGraph.tsx';export {render,reset} from 'react';",resolveDir:fileURLToPath(new URL('../src',import.meta.url)),loader:'js'},outfile:target,bundle:true,platform:'node',format:'cjs',logLevel:'silent',plugins:[{name:'fake-react',setup(build){
   build.onResolve({filter:/^react$/},()=>({path:'react',namespace:'fake-react'}));
   build.onResolve({filter:/^react\/jsx-runtime$/},()=>({path:'jsx',namespace:'fake-jsx'}));
   build.onLoad({filter:/.*/,namespace:'fake-jsx'},()=>({contents:"export const jsx=(type,props)=>({type,props});export const jsxs=jsx;",loader:'js'}));
   build.onLoad({filter:/.*/,namespace:'fake-react'},()=>({contents:"let values=[],index=0;export function reset(){values=[];index=0}export function render(c,p){index=0;return c(p)}export function useState(v){let i=index++;if(!(i in values))values[i]=v;return [values[i],x=>{values[i]=typeof x==='function'?x(values[i]):x}]}export function useRef(v){let i=index++;if(!(i in values))values[i]={current:v};return values[i]}export function useEffect(){}",loader:'js'}));
  }}]});
  const {TimelineGraph,render,reset}=createRequire(import.meta.url)(target);
  const value=JSON.stringify({scenes:[{timeline_id:'scene',description:'A scene',segments:[{id:'speech',start_offset:2}],sound_cues:[{id:'sound',offset:1}]}]});
  const updates=[],props={value,onChange:value=>updates.push(JSON.parse(value))};
  const walk=node=>Array.isArray(node)?node.flatMap(walk):node&&typeof node==='object'&&node.props?[node,...walk(node.props.children)]:[];
  reset();let tree=walk(render(TimelineGraph,props));
  tree.find(node=>node.type==='button'&&String(node.props['aria-label']).startsWith('Speech item')).props.onClick();
  tree=walk(render(TimelineGraph,props));const input=tree.find(node=>node.props.id==='timeline-selected-start');
  assert.equal(input.props.optional,true);
  assert.equal(updates.length,0);
  input.props.onCommit(null);
  assert.equal(updates.length,1);assert.equal(updates[0].scenes[0].segments[0].start_offset,null);
  tree=walk(render(TimelineGraph,{...props,hasInvalidDrafts:true}));
  const sound=tree.find(node=>node.type==='button'&&String(node.props['aria-label']).startsWith('Effects item'));
  assert.equal(sound.props.disabled,true);assert.equal(sound.props.draggable,false);
 } finally {rmSync(target,{force:true})}
});
