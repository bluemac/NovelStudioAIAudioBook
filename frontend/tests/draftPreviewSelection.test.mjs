import {test} from 'node:test';
import assert from 'node:assert/strict';
import {build} from 'esbuild';
import {createRequire} from 'node:module';
import {fileURLToPath} from 'node:url';
import {rmSync} from 'node:fs';

test('draft preview follows a scene after reorder and resets after deletion', async()=>{
 const target=fileURLToPath(new URL('./.draft-preview-selection.cjs',import.meta.url));
 const oldWindow=globalThis.window;
 try {
  await build({stdin:{contents:`export {default as Preview} from './DraftScenePreview.tsx';export {render,runEffects} from 'react';`,resolveDir:fileURLToPath(new URL('../src',import.meta.url)),loader:'js'},outfile:target,bundle:true,platform:'node',format:'cjs',logLevel:'silent',plugins:[{name:'fake-react',setup(build){
   build.onResolve({filter:/^react$/},()=>({path:'react',namespace:'react-test'}));
   build.onResolve({filter:/^react\/jsx-runtime$/},()=>({path:'jsx',namespace:'jsx-test'}));
   build.onLoad({filter:/.*/,namespace:'jsx-test'},()=>({contents:`export const jsx=(type,props)=>({type,props});export const jsxs=jsx;`,loader:'js'}));
   build.onLoad({filter:/.*/,namespace:'react-test'},()=>({contents:`let values=[],index=0,effects=[];export function render(component,props){index=0;return component(props)}export function runEffects(){effects.splice(0).forEach(fn=>fn())}export function useState(initial){let i=index++;if(!(i in values))values[i]=typeof initial==='function'?initial():initial;return [values[i],v=>{values[i]=typeof v==='function'?v(values[i]):v}]}export function useRef(initial){let i=index++;if(!(i in values))values[i]={current:initial};return values[i]}export function useEffect(fn){index++;effects.push(fn)}`,loader:'js'}));
  }}]});
  globalThis.window={speechSynthesis:{cancel(){}}};
  const {Preview,render,runEffects}=createRequire(import.meta.url)(target);
  const walk=node=>Array.isArray(node)?node.flatMap(walk):node&&typeof node==='object'&&node.props?[node,...walk(node.props.children)]:[];
  const scene=(description,id)=>({timeline_id:String(id),description,image_asset_id:id,segments:[]});
  const value=scenes=>JSON.stringify({scenes});
  const both=value([scene('First',1),scene('Second',2)]);
  let tree=walk(render(Preview,{value:both}));runEffects();
  tree.find(node=>node.type==='select').props.onChange({target:{value:'id:2'}});
  render(Preview,{value:both});runEffects();
  tree=walk(render(Preview,{value:value([scene('Second',2),scene('First',1)])}));
  assert.equal(tree.find(node=>node.type==='select').props.value,'id:2');
  runEffects();tree=walk(render(Preview,{value:value([scene('Second',2),scene('First',1)])}));
  assert.equal(tree.find(node=>node.type==='img').props.src,'/api/images/2/file');
  tree=walk(render(Preview,{value:value([scene('First',1)])}));
  assert.equal(tree.find(node=>node.type==='select').props.value,'id:1');
  runEffects();tree=walk(render(Preview,{value:value([scene('First',1)])}));
  assert.equal(tree.find(node=>node.type==='img').props.src,'/api/images/1/file');
 } finally {globalThis.window=oldWindow;rmSync(target,{force:true})}
});
