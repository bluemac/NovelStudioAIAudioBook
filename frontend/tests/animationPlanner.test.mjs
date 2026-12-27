import {test} from 'node:test';
import assert from 'node:assert/strict';
import {build} from 'esbuild';
import {createRequire} from 'node:module';
import {fileURLToPath} from 'node:url';
import {rmSync} from 'node:fs';

test('estimate inputs stay fixed while loading and unsaved edits block approval', async () => {
  const target=fileURLToPath(new URL('./.animation-planner-test.cjs',import.meta.url));
  const originalFetch=globalThis.fetch;
  try {
    await build({stdin:{contents:`export {default as Planner} from './AnimationPlanner.tsx'; export {render,reset} from 'react';`,resolveDir:fileURLToPath(new URL('../src',import.meta.url)),loader:'js'},outfile:target,bundle:true,platform:'node',format:'cjs',jsx:'transform',logLevel:'silent',plugins:[{
      name:'test-react',setup(build){
        build.onResolve({filter:/^react$/},()=>({path:'react',namespace:'test-react'}));
        build.onResolve({filter:/^react\/jsx-runtime$/},()=>({path:'jsx',namespace:'test-jsx'}));
        build.onLoad({filter:/.*/,namespace:'test-jsx'},()=>({contents:`export const jsx=(type,props)=>({type,props}); export const jsxs=jsx;`,loader:'js'}));
        build.onLoad({filter:/.*/,namespace:'test-react'},()=>({contents:`
          let values=[], index=0;
          export function reset(){values=[];index=0}
          export function render(component, props){index=0;return component(props)}
          export function useState(initial){let slot=index++;if(!(slot in values))values[slot]=initial;return [values[slot],v=>{values[slot]=typeof v==='function'?v(values[slot]):v}]}
          export default {createElement:(type,props,...children)=>({type,props:{...props,children}})};
        `,loader:'js'}));
      }
    }]});
    const {Planner,render,reset}=createRequire(import.meta.url)(target);
    let resolveFetch;
    globalThis.fetch=()=>new Promise(resolve=>{resolveFetch=resolve});
    let approved;
    const props={chapterId:1,revision:2,dirty:false,onApprove:value=>{approved=value}};
    const walk=node=>Array.isArray(node)?node.flatMap(walk):node&&typeof node==='object'&&node.props?[node,...walk(node.props.children)]:[];
    reset();
    let tree=walk(render(Planner,props));
    const estimate=tree.find(item=>item.type==='button'&&item.props.children==='Estimate saved plan');
    const pending=estimate.props.onClick();
    tree=walk(render(Planner,props));
    for(const id of ['animation-mode','animation-seconds','animation-budget','animation-price'])
      assert.equal(tree.find(item=>item.props.id===id).props.disabled,true);
    resolveFetch({ok:true,json:async()=>({mode:'cinematic',plan_revision:2,estimated_seconds:2,estimated_cost_micros:0,estimate_token:'a'.repeat(64),generation_available:true,allocations:[{scene_id:'a',scene_index:0,allocated_seconds:2,priority:1,estimated_cost_micros:0,partial:false}]})});
    await pending;
    tree=walk(render(Planner,{...props,dirty:true}));
    assert.equal(tree.some(item=>item.type==='button'&&item.props.children==='Approve local animation allocation'),false);
    tree=walk(render(Planner,props));
    tree.find(item=>item.type==='button'&&item.props.children==='Approve local animation allocation').props.onClick();
    assert.equal(approved.token,'a'.repeat(64));
    // Clearing a price must not be interpreted as an explicit zero-dollar assumption.
    tree.find(item=>item.props.id==='animation-price').props.onChange({target:{value:'',validity:{badInput:false}}});
    tree=walk(render(Planner,props));
    assert.equal(approved,null);
    assert.equal(tree.find(item=>item.type==='button'&&item.props.children==='Estimate saved plan').props.disabled,true);
    assert.equal(tree.some(item=>item.type==='button'&&item.props.children==='Approve local animation allocation'),false);
    assert.ok(tree.some(item=>item.props.role==='alert'));
    tree.find(item=>item.props.id==='animation-price').props.onChange({target:{value:'0',validity:{badInput:false}}});
    tree=walk(render(Planner,props));
    assert.equal(tree.find(item=>item.type==='button'&&item.props.children==='Estimate saved plan').props.disabled,false);
    tree.find(item=>item.props.id==='animation-seconds').props.onChange({target:{value:'',validity:{badInput:true}}});
    tree=walk(render(Planner,props));
    assert.equal(tree.find(item=>item.type==='button'&&item.props.children==='Estimate saved plan').props.disabled,true);
    // A malformed response cannot become an approvable allocation or crash rendering.
    tree.find(item=>item.props.id==='animation-seconds').props.onChange({target:{value:'30',validity:{badInput:false}}});
    globalThis.fetch=async()=>({ok:true,json:async()=>({plan_revision:2,estimate_token:'x',generation_available:true,allocations:[]})});
    tree=walk(render(Planner,props));await tree.find(item=>item.type==='button'&&item.props.children==='Estimate saved plan').props.onClick();
    tree=walk(render(Planner,props));assert.ok(tree.some(item=>item.props.className==='error'));
    assert.equal(tree.some(item=>item.type==='button'&&item.props.children==='Approve local animation allocation'),false);
    // Paid clips use backend prices and retain the approved allocation budget.
    reset();const paidProps={...props,provider:'runpod_hailuo'};tree=walk(render(Planner,paidProps));
    assert.equal(tree.some(item=>item.props.id==='animation-price'),false);
    tree.find(item=>item.props.id==='animation-budget').props.onChange({target:{value:'0.2',validity:{badInput:false}}});
    globalThis.fetch=async(_url,options)=>{
      const request=JSON.parse(options.body);assert.equal(request.max_cost_micros,200000);assert.equal(request.price_per_second_micros,0);
      return {ok:true,json:async()=>({mode:'cinematic',plan_revision:2,estimated_seconds:6,estimated_cost_micros:200000,estimate_token:'b'.repeat(64),generation_available:true,allocations:[{scene_id:'a',scene_index:0,allocated_seconds:6,priority:1,estimated_cost_micros:200000,partial:false}]})};
    };
    tree=walk(render(Planner,paidProps));await tree.find(item=>item.type==='button'&&item.props.children==='Estimate saved plan').props.onClick();
    tree=walk(render(Planner,paidProps));tree.find(item=>item.type==='button'&&item.props.children==='Approve paid animation allocation').props.onClick();
    assert.equal(approved.budgetMicros,200000);assert.equal(approved.token,'b'.repeat(64));
    reset();const runwayProps={...props,provider:'runway_kling'};tree=walk(render(Planner,runwayProps));
    assert.equal(tree.some(item=>item.props.id==='animation-price'),false);
    tree.find(item=>item.props.id==='animation-budget').props.onChange({target:{value:'0.2',validity:{badInput:false}}});
    tree=walk(render(Planner,runwayProps));await tree.find(item=>item.type==='button'&&item.props.children==='Estimate saved plan').props.onClick();
    tree=walk(render(Planner,runwayProps));tree.find(item=>item.type==='button'&&item.props.children==='Approve paid animation allocation').props.onClick();
    assert.equal(approved.budgetMicros,200000);assert.equal(approved.token,'b'.repeat(64));
    reset();tree=walk(render(Planner,paidProps));
    tree.find(item=>item.props.id==='animation-mode').props.onChange({target:{value:'full'}});
    tree=walk(render(Planner,paidProps));tree.find(item=>item.props.id==='animation-budget').props.onChange({target:{value:'0.4',validity:{badInput:false}}});
    globalThis.fetch=async()=>({ok:true,json:async()=>({mode:'full',plan_revision:2,estimated_seconds:12,estimated_cost_micros:400000,estimate_token:'c'.repeat(64),generation_available:true,allocations:[{scene_id:'a',scene_index:0,allocated_seconds:12,clips:[6,6],continuation:'previous_frame',priority:1,estimated_cost_micros:400000,partial:false}]})});
    tree=walk(render(Planner,paidProps));await tree.find(item=>item.type==='button'&&item.props.children==='Estimate saved plan').props.onClick();
    tree=walk(render(Planner,paidProps));tree.find(item=>item.type==='button'&&item.props.children==='Approve paid animation allocation').props.onClick();
    assert.equal(approved.token,'c'.repeat(64));
    globalThis.fetch=async()=>({ok:true,json:async()=>({mode:'full',plan_revision:2,estimated_seconds:12,estimated_cost_micros:400000,estimate_token:'d'.repeat(64),generation_available:true,allocations:[{scene_id:'a',scene_index:0,allocated_seconds:12,clips:[6,10],priority:1,estimated_cost_micros:400000,partial:false}]})});
    tree=walk(render(Planner,paidProps));await tree.find(item=>item.type==='button'&&item.props.children==='Estimate saved plan').props.onClick();
    tree=walk(render(Planner,paidProps));assert.ok(tree.some(item=>item.props.className==='error'));
    globalThis.fetch=async()=>({ok:true,json:async()=>({mode:'full',plan_revision:2,estimated_seconds:12,estimated_cost_micros:400000,estimate_token:'e'.repeat(64),generation_available:true,allocations:[{scene_id:'a',scene_index:0,allocated_seconds:12,clips:[6,6],continuation:'unknown',priority:1,estimated_cost_micros:400000,partial:false}]})});
    tree=walk(render(Planner,paidProps));await tree.find(item=>item.type==='button'&&item.props.children==='Estimate saved plan').props.onClick();
    tree=walk(render(Planner,paidProps));assert.ok(tree.some(item=>item.props.className==='error'));
    // A well-formed-looking response with an understated total is also rejected.
    globalThis.fetch=async()=>({ok:true,json:async()=>({mode:'cinematic',plan_revision:2,estimated_seconds:1,estimated_cost_micros:0,estimate_token:'a'.repeat(64),generation_available:true,allocations:[{scene_id:'a',scene_index:0,allocated_seconds:2,priority:1,estimated_cost_micros:0,partial:false}]})});
    tree=walk(render(Planner,props));await tree.find(item=>item.type==='button'&&item.props.children==='Estimate saved plan').props.onClick();
    tree=walk(render(Planner,props));assert.ok(tree.some(item=>item.props.className==='error'));
    assert.equal(tree.some(item=>item.type==='button'&&item.props.children==='Approve local animation allocation'),false);
  } finally {globalThis.fetch=originalFetch;rmSync(target,{force:true})}
});
