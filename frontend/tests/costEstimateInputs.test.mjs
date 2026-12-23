import {test} from 'node:test';
import assert from 'node:assert/strict';
import {build} from 'esbuild';
import {createRequire} from 'node:module';
import {fileURLToPath} from 'node:url';
import {rmSync} from 'node:fs';

test('invalid optional cost quantities cannot silently become unknown',async()=>{
 const target=fileURLToPath(new URL('./.cost-inputs.cjs',import.meta.url));
 try{
  await build({stdin:{contents:"export {default as CostEstimate} from './CostEstimate.tsx';export {render,reset} from 'react';",resolveDir:fileURLToPath(new URL('../src',import.meta.url)),loader:'js'},outfile:target,bundle:true,platform:'node',format:'cjs',logLevel:'silent',plugins:[{name:'fake-react',setup(build){
   build.onResolve({filter:/^react$/},()=>({path:'react',namespace:'react-test'}));
   build.onResolve({filter:/^react\/jsx-runtime$/},()=>({path:'jsx',namespace:'jsx-test'}));
   build.onLoad({filter:/.*/,namespace:'jsx-test'},()=>({contents:'export const jsx=(type,props)=>({type,props});export const jsxs=jsx;export const Fragment="fragment";',loader:'js'}));
   build.onLoad({filter:/.*/,namespace:'react-test'},()=>({contents:"let values=[],index=0;export function reset(){values=[];index=0}export function render(c,p){index=0;return c(p)}export function useState(initial){let i=index++;if(!(i in values))values[i]=initial;return [values[i],v=>{values[i]=typeof v==='function'?v(values[i]):v}]}export default {};",loader:'js'}));
  }}]});
  const {CostEstimate,render,reset}=createRequire(import.meta.url)(target);
  const props={chapterId:1,revision:0,dirty:false};
  const walk=node=>Array.isArray(node)?node.flatMap(walk):node&&typeof node==='object'&&node.props?[node,...walk(node.props.children)]:[];
  const button=tree=>tree.find(node=>node.type==='button'&&node.props.children==='Estimate saved plan');
  reset();let tree=walk(render(CostEstimate,props));assert.equal(button(tree).props.disabled,false);
  tree.find(node=>node.props.id==='cost-video').props.onChange({target:{value:'',validity:{badInput:true}}});
  tree=walk(render(CostEstimate,props));assert.equal(button(tree).props.disabled,true);
  tree.find(node=>node.props.id==='cost-video').props.onChange({target:{value:'',validity:{badInput:false}}});
  tree=walk(render(CostEstimate,props));assert.equal(button(tree).props.disabled,false);
  tree.find(node=>node.props.id==='cost-tokens').props.onChange({target:{value:'1.2',validity:{badInput:false}}});
  tree=walk(render(CostEstimate,props));assert.equal(button(tree).props.disabled,true);
  tree.find(node=>node.props.id==='cost-tokens').props.onChange({target:{value:'0',validity:{badInput:false}}});
  tree=walk(render(CostEstimate,props));assert.equal(button(tree).props.disabled,false);
  tree.find(node=>node.props.id==='cost-sound').props.onChange({target:{value:'3601',validity:{badInput:false}}});
  tree=walk(render(CostEstimate,props));assert.equal(button(tree).props.disabled,true);
 }finally{rmSync(target,{force:true})}
});
