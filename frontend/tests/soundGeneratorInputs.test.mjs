import {test} from 'node:test';
import assert from 'node:assert/strict';
import {build} from 'esbuild';
import {createRequire} from 'node:module';
import {fileURLToPath} from 'node:url';
import {rmSync} from 'node:fs';

test('sound generation requires explicit valid duration and seed',async()=>{
 const target=fileURLToPath(new URL('./.sound-input.cjs',import.meta.url)),oldFetch=globalThis.fetch;
 try{
  await build({stdin:{contents:"export {default as Sounds} from './SoundGenerator.tsx';export {render,reset} from 'react';",resolveDir:fileURLToPath(new URL('../src',import.meta.url)),loader:'js'},outfile:target,bundle:true,platform:'node',format:'cjs',logLevel:'silent',plugins:[{name:'fake-react',setup(build){
   build.onResolve({filter:/^react$/},()=>({path:'react',namespace:'fake-react'}));build.onResolve({filter:/^react\/jsx-runtime$/},()=>({path:'jsx',namespace:'fake-jsx'}));
   build.onLoad({filter:/.*/,namespace:'fake-jsx'},()=>({contents:"export const jsx=(type,props)=>({type,props});export const jsxs=jsx;export const Fragment='fragment';",loader:'js'}));
   build.onLoad({filter:/.*/,namespace:'fake-react'},()=>({contents:"let values=[],index=0;export function reset(){values=[];index=0}export function render(component,props){index=0;return component(props)}export function useState(initial){let i=index++;if(!(i in values))values[i]=typeof initial==='function'?initial():initial;return [values[i],v=>{values[i]=typeof v==='function'?v(values[i]):v}]}export function useRef(value){let i=index++;if(!(i in values))values[i]={current:value};return values[i]}export function useEffect(){}",loader:'js'}));
  }}]});
  const {Sounds,render,reset}=createRequire(import.meta.url)(target),props={novelId:1,sounds:[],onCreated:async()=>{}};
  const walk=node=>Array.isArray(node)?node.flatMap(walk):node&&typeof node==='object'&&node.props?[node,...walk(node.props.children)]:[];
  reset();let tree=walk(render(Sounds,props));tree.find(n=>n.props.id==='sound-name').props.onChange({target:{value:'Wind'}});
  tree=walk(render(Sounds,props));tree.find(n=>n.props.id==='sound-seed').props.onChange({target:{value:'',validity:{badInput:false}}});
  tree=walk(render(Sounds,props));assert.equal(tree.find(n=>n.type==='button'&&n.props.children==='Create synthesized sound').props.disabled,true);
  tree.find(n=>n.props.id==='sound-seed').props.onChange({target:{value:'2',validity:{badInput:false}}});
  tree=walk(render(Sounds,props));tree.find(n=>n.props.id==='sound-duration').props.onChange({target:{value:'1e999',validity:{badInput:false}}});
  tree=walk(render(Sounds,props));assert.equal(tree.find(n=>n.type==='button'&&n.props.children==='Create synthesized sound').props.disabled,true);
  tree.find(n=>n.props.id==='sound-duration').props.onChange({target:{value:'1.5',validity:{badInput:false}}});
  let body;globalThis.fetch=async(_url,options)=>{body=JSON.parse(options.body);return {ok:true}};
  tree=walk(render(Sounds,props));await tree.find(n=>n.type==='button'&&n.props.children==='Create synthesized sound').props.onClick();
  assert.equal(body.duration,1.5);assert.equal(body.seed,2);
 }finally{globalThis.fetch=oldFetch;rmSync(target,{force:true})}
});
