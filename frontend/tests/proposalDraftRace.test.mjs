import {test} from 'node:test';
import assert from 'node:assert/strict';
import {build} from 'esbuild';
import {createRequire} from 'node:module';
import {fileURLToPath} from 'node:url';
import {rmSync} from 'node:fs';

test('a newer proposal revision blocks stale review while retaining the draft',async()=>{
 const target=fileURLToPath(new URL('./.proposal-draft-race.cjs',import.meta.url)),oldFetch=globalThis.fetch;
 try {
  await build({stdin:{contents:`export {ProposalCard} from './ContinuityReview.tsx';export {render,reset} from 'react';`,resolveDir:fileURLToPath(new URL('../src',import.meta.url)),loader:'js'},outfile:target,bundle:true,platform:'node',format:'cjs',logLevel:'silent',plugins:[{name:'fake-react',setup(build){
   build.onResolve({filter:/^react$/},()=>({path:'react',namespace:'react-test'}));
   build.onResolve({filter:/^react\/jsx-runtime$/},()=>({path:'jsx',namespace:'jsx-test'}));
   build.onLoad({filter:/.*/,namespace:'jsx-test'},()=>({contents:`export const jsx=(type,props)=>({type,props});export const jsxs=jsx;`,loader:'js'}));
   build.onLoad({filter:/.*/,namespace:'react-test'},()=>({contents:`let values=[],index=0;export function reset(){values=[];index=0}export function render(component,props){index=0;return component(props)}export function useState(initial){let i=index++;if(!(i in values))values[i]=initial;return [values[i],v=>{values[i]=typeof v==='function'?v(values[i]):v}]}export function useRef(initial){let i=index++;if(!(i in values))values[i]={current:initial};return values[i]}export function useEffect(){}`,loader:'js'}));
  }}]});
  const {ProposalCard,render,reset}=createRequire(import.meta.url)(target);
  const data={category:'event',subject:'Tower',content:'Original',start_chapter:1,end_chapter:null,excerpt:'Tower fell',source_start:0,source_end:10};
  let proposal={id:1,revision:0,status:'pending',accepted_fact_id:null,data};
  const props=()=>({proposal,novelId:1,onDone:async()=>{}});
  const walk=node=>Array.isArray(node)?node.flatMap(walk):node&&typeof node==='object'&&node.props?[node,...walk(node.props.children)]:[];
  reset();let tree=walk(render(ProposalCard,props()));
  tree.filter(node=>node.type==='input'&&node.props.type==='number')[0].props.onChange({target:{value:'',validity:{badInput:true}}});
  tree=walk(render(ProposalCard,props()));assert.equal(tree.find(node=>node.type==='button'&&node.props.children==='Accept fact').props.disabled,true);
  assert.equal(tree.find(node=>node.type==='button'&&node.props.children==='Find chapter-valid story entities').props.disabled,true);
  assert.equal(tree.find(node=>node.type==='button'&&node.props.children==='Reject').props.disabled,false);
  tree.filter(node=>node.type==='input'&&node.props.type==='number')[0].props.onChange({target:{value:'2',validity:{badInput:false}}});
  tree=walk(render(ProposalCard,props()));tree.filter(node=>node.type==='input'&&node.props.type==='number')[1].props.onChange({target:{value:'1',validity:{badInput:false}}});
  tree=walk(render(ProposalCard,props()));assert.equal(tree.find(node=>node.type==='button'&&node.props.children==='Accept fact').props.disabled,true);
  tree.filter(node=>node.type==='input'&&node.props.type==='number')[1].props.onChange({target:{value:'',validity:{badInput:false}}});
  tree=walk(render(ProposalCard,props()));assert.equal(tree.find(node=>node.type==='button'&&node.props.children==='Accept fact').props.disabled,false);
  tree.find(node=>node.type==='textarea').props.onChange({target:{value:'My draft'}});
  proposal={...proposal,revision:2,data:{...data,content:'Current'}};
  tree=walk(render(ProposalCard,props()));
  assert.equal(tree.find(node=>node.type==='textarea').props.value,'My draft');
  assert.equal(tree.find(node=>node.type==='button'&&node.props.children==='Accept fact').props.disabled,true);
  tree.find(node=>node.type==='button'&&node.props.children==='Discard draft and load current proposal').props.onClick();
  tree=walk(render(ProposalCard,props()));
  assert.equal(tree.find(node=>node.type==='textarea').props.value,'Current');
  assert.equal(tree.find(node=>node.type==='button'&&node.props.children==='Accept fact').props.disabled,false);
  tree.find(node=>node.type==='textarea').props.onChange({target:{value:'Unreviewed draft'}});
  proposal={...proposal,revision:3,status:'rejected'};
  tree=walk(render(ProposalCard,props()));
  assert.equal(tree.find(node=>node.type==='textarea').props.value,'Unreviewed draft');
  assert.equal(tree.find(node=>node.type==='button'&&node.props.children==='Accept fact').props.disabled,true);
  tree.find(node=>node.type==='button'&&node.props.children==='Discard draft and load current proposal').props.onClick();
  assert.deepEqual(walk(render(ProposalCard,props())),[]);
  reset();proposal={id:1,revision:0,status:'pending',accepted_fact_id:null,data};
  globalThis.fetch=async()=>({ok:true,status:200,json:async()=>({id:5})});
  const acceptedProps=()=>({proposal,novelId:1,onDone:async()=>{proposal={...proposal,revision:1,status:'accepted',accepted_fact_id:5}}});
  tree=walk(render(ProposalCard,acceptedProps()));
  tree.find(node=>node.type==='textarea').props.onChange({target:{value:'Accepted edit'}});
  tree=walk(render(ProposalCard,acceptedProps()));
  await tree.find(node=>node.type==='button'&&node.props.children==='Accept fact').props.onClick();
  assert.deepEqual(walk(render(ProposalCard,acceptedProps())),[]);
 } finally {globalThis.fetch=oldFetch;rmSync(target,{force:true})}
});
