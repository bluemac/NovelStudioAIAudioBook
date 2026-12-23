import {test} from 'node:test';
import assert from 'node:assert/strict';
import {build} from 'esbuild';
import {createRequire} from 'node:module';
import {fileURLToPath} from 'node:url';
import {rmSync} from 'node:fs';

test('chapter switch discards an older continuity extraction result',async()=>{
 const target=fileURLToPath(new URL('./.continuity-race-test.cjs',import.meta.url));
 const oldFetch=globalThis.fetch;
 try{
  await build({stdin:{contents:`export {default as Review} from './ContinuityReview.tsx'; export {render,reset} from 'react';`,resolveDir:fileURLToPath(new URL('../src',import.meta.url)),loader:'js'},outfile:target,bundle:true,platform:'node',format:'cjs',logLevel:'silent',plugins:[{name:'fake-react',setup(build){
   build.onResolve({filter:/^react$/},()=>({path:'react',namespace:'fake-react'}));
   build.onResolve({filter:/^react\/jsx-runtime$/},()=>({path:'jsx',namespace:'fake-jsx'}));
   build.onLoad({filter:/.*/,namespace:'fake-jsx'},()=>({contents:`export const jsx=(type,props)=>({type,props});export const jsxs=jsx;`,loader:'js'}));
   build.onLoad({filter:/.*/,namespace:'fake-react'},()=>({contents:`let values=[],index=0;export function reset(){values=[];index=0}export function render(component,props){index=0;return component(props)}export function useState(initial){let i=index++;if(!(i in values))values[i]=initial;return [values[i],v=>{values[i]=typeof v==='function'?v(values[i]):v}]}export function useRef(value){let i=index++;if(!(i in values))values[i]={current:value};return values[i]}export function useEffect(){}`,loader:'js'}));
  }}]});
  const {Review,render,reset}=createRequire(import.meta.url)(target);
  let resolveFetch;globalThis.fetch=()=>new Promise(resolve=>{resolveFetch=resolve});
  const props={chapters:[{id:1,number:1,title:'One'},{id:2,number:2,title:'Two'}],novelId:1,onChanged:async()=>{}};
  const walk=node=>Array.isArray(node)?node.flatMap(walk):node&&typeof node==='object'&&node.props?[node,...walk(node.props.children)]:[];
  reset();let tree=walk(render(Review,props));
  tree.find(item=>item.props.id==='proposal-chapter').props.onChange({target:{value:'1'}});
  tree=walk(render(Review,props));
  const pending=tree.find(item=>item.type==='button'&&item.props.children==='Extract proposals').props.onClick();
  tree=walk(render(Review,props));
  tree.find(item=>item.props.id==='proposal-chapter').props.onChange({target:{value:'2'}});
  resolveFetch({ok:true,json:async()=>[{id:99,status:'pending',data:{excerpt:'old'}}]});await pending;
  tree=walk(render(Review,props));
  assert.equal(tree.find(item=>item.props.id==='proposal-chapter').props.value,'2');
  assert.equal(tree.some(item=>item.props.proposal?.id===99),false);
 }finally{globalThis.fetch=oldFetch;rmSync(target,{force:true})}
});
