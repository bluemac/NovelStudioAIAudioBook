import {test} from 'node:test';
import assert from 'node:assert/strict';
import {build} from 'esbuild';
import {createRequire} from 'node:module';
import {fileURLToPath} from 'node:url';
import {rmSync} from 'node:fs';

test('required number drafts block saving when blank and commit only finite values',async()=>{
 const target=fileURLToPath(new URL('./.draft-number.cjs',import.meta.url));
 try{
  await build({stdin:{contents:"export {default as Input} from './DraftNumberInput.tsx';export {render,reset,unmount} from 'react';",resolveDir:fileURLToPath(new URL('../src',import.meta.url)),loader:'js'},outfile:target,bundle:true,platform:'node',format:'cjs',logLevel:'silent',plugins:[{name:'fake-react',setup(build){
   build.onResolve({filter:/^react$/},()=>({path:'react',namespace:'react-test'}));build.onResolve({filter:/^react\/jsx-runtime$/},()=>({path:'jsx',namespace:'jsx-test'}));
   build.onLoad({filter:/.*/,namespace:'jsx-test'},()=>({contents:"export const jsx=(type,props)=>({type,props});export const jsxs=jsx;",loader:'js'}));
   build.onLoad({filter:/.*/,namespace:'react-test'},()=>({contents:"let values=[],index=0,cleanups=[];export function reset(){values=[];index=0;cleanups=[]}export function unmount(){cleanups.forEach(fn=>fn())}export function render(c,p){index=0;return c(p)}export function useState(v){let i=index++;if(!(i in values))values[i]=v;return [values[i],x=>{values[i]=typeof x==='function'?x(values[i]):x}]}export function useRef(v){let i=index++;if(!(i in values))values[i]={current:v};return values[i]}export function useEffect(fn){const cleanup=fn();if(typeof cleanup==='function')cleanups.push(cleanup)}",loader:'js'}));
  }}]});
  const {Input,render,reset,unmount}=createRequire(import.meta.url)(target),commits=[],validity=[];
  const props={id:'gain',draftKey:'scene:gain',value:1,min:0,max:2,step:.05,onCommit:value=>commits.push(value),onDraftValidity:(key,invalid)=>validity.push([key,invalid])};
  reset();let tree=render(Input,props);tree.props.onChange({currentTarget:{value:'',validity:{badInput:false}}});
  tree=render(Input,props);assert.equal(tree.props.value,'');assert.equal(tree.props['aria-invalid'],true);assert.deepEqual(commits,[]);assert.deepEqual(validity.at(-1),['scene:gain',true]);
  tree.props.onChange({currentTarget:{value:'1e999',validity:{badInput:false}}});assert.deepEqual(commits,[]);
  tree=render(Input,props);tree.props.onChange({currentTarget:{value:'1.25',validity:{badInput:false}}});
  tree=render(Input,props);assert.equal(tree.props.value,'1.25');assert.equal(tree.props['aria-invalid'],undefined);assert.deepEqual(commits,[1.25]);assert.deepEqual(validity.at(-1),['scene:gain',false]);
  tree.props.onChange({currentTarget:{value:'',validity:{badInput:true}}});assert.deepEqual(validity.at(-1),['scene:gain',true]);unmount();assert.deepEqual(validity.at(-1),['scene:gain',false]);
  reset();commits.length=0;validity.length=0;
  const optional={...props,optional:true,value:2};tree=render(Input,optional);
  tree.props.onChange({currentTarget:{value:'',validity:{badInput:true}}});assert.deepEqual(commits,[]);assert.deepEqual(validity.at(-1),['scene:gain',true]);
  tree=render(Input,optional);tree.props.onChange({currentTarget:{value:'',validity:{badInput:false}}});assert.deepEqual(commits,[null]);assert.deepEqual(validity.at(-1),['scene:gain',false]);
 }finally{rmSync(target,{force:true})}
});
