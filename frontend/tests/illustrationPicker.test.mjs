import {test} from 'node:test';
import assert from 'node:assert/strict';
import {build} from 'esbuild';
import {createRequire} from 'node:module';
import {fileURLToPath} from 'node:url';
import {rmSync} from 'node:fs';

test('illustrations can be browsed, searched and selected by thumbnail',async()=>{
 const target=fileURLToPath(new URL('./.illustration-picker.cjs',import.meta.url));
 try{
  await build({stdin:{contents:"export {default as Picker} from './IllustrationPicker.tsx';export {render,reset} from 'react';",resolveDir:fileURLToPath(new URL('../src',import.meta.url)),loader:'js'},outfile:target,bundle:true,platform:'node',format:'cjs',logLevel:'silent',plugins:[{name:'fake-react',setup(b){
   b.onResolve({filter:/^react$/},()=>({path:'react',namespace:'r'}));b.onResolve({filter:/^react\/jsx-runtime$/},()=>({path:'jsx',namespace:'j'}));
   b.onLoad({filter:/.*/,namespace:'j'},()=>({contents:"export const jsx=(type,props)=>({type,props});export const jsxs=jsx;export const Fragment='fragment';",loader:'js'}));
   b.onLoad({filter:/.*/,namespace:'r'},()=>({contents:"let values=[],i=0;export function reset(){values=[]}export function render(c,p){i=0;return c(p)}export function useState(v){let n=i++;if(!(n in values))values[n]=v;return [values[n],x=>{values[n]=typeof x==='function'?x(values[n]):x}]}"}));
  }}]});
  const {Picker,render,reset}=createRequire(import.meta.url)(target);
  const walk=node=>Array.isArray(node)?node.flatMap(walk):node&&typeof node==='object'&&node.props?[node,...walk(node.props.children)]:[];
  let value='';const props={pickerId:42,images:Array.from({length:14},(_,i)=>({id:i+1,name:`Frame ${i+1}`})),value,onChange:v=>{value=v}};
  reset();let tree=walk(render(Picker,props));
  assert.equal(tree.filter(n=>n.type==='img').length,12);
  tree.find(n=>n.type==='button'&&n.props.children==='Next').props.onClick();
  tree=walk(render(Picker,props));assert.equal(tree.filter(n=>n.type==='img').length,2);
  tree.find(n=>n.props['aria-label']==='Select Frame 13').props.onClick();assert.equal(value,'13');
  props.value=value;tree=walk(render(Picker,props));assert.ok(tree.some(n=>n.type==='img'&&n.props.alt==='Selected illustration: Frame 13'));
  tree.find(n=>n.type==='input').props.onChange({target:{value:'Frame 2'}});tree=walk(render(Picker,props));assert.equal(tree.filter(n=>n.props['aria-label']==='Select Frame 2').length,1);
 }finally{rmSync(target,{force:true})}
});
