import {test} from 'node:test';
import assert from 'node:assert/strict';
import {build} from 'esbuild';
import {createRequire} from 'node:module';
import {fileURLToPath} from 'node:url';
import {rmSync} from 'node:fs';
const target=fileURLToPath(new URL('./.paid-batch-test.cjs',import.meta.url));
await build({stdin:{contents:"export * from './paidBatch'; export * from './pendingCreation';",resolveDir:fileURLToPath(new URL('../src',import.meta.url)),loader:'ts'},outfile:target,bundle:true,platform:'node',format:'cjs',logLevel:'silent'});
const {estimatePaidBatch,queuePaidBatch,readPendingCreations}=createRequire(import.meta.url)(target);
test.after(()=>rmSync(target,{force:true}));

const storage=()=>{const map=new Map();return {getItem:key=>map.get(key)??null,setItem:(key,value)=>map.set(key,value)}};
const chapter=id=>({id,title:`Chapter ${id}`,plan_revision:id});
const quote=id=>({provider:'runpod',plan_revision:id,image_count:1,image_unit_micros:100000,estimated_max_micros:100000,
 monthly_limit_micros:1000000,monthly_reserved_micros:200000,paid_required:true,voice_estimated_micros:0,voice_segment_count:0,
 video_estimated_micros:0,estimated_paid_total_micros:100000,estimate_token:'a'.repeat(64)});

test('batch estimates bind each saved revision and enforce combined budget',async()=>{
 const store=storage();const result=await estimatePaidBatch([chapter(1),chapter(2)],'runpod',store,async id=>quote(id),2);
 assert.equal(result.total,200000);assert.equal(result.reserved,200000);assert.equal(result.limit,1000000);
 await assert.rejects(estimatePaidBatch([chapter(1)],'runpod',store,async()=>quote(2),2),/saved plan changed/);
 await assert.rejects(estimatePaidBatch([chapter(1)],'runpod',store,async()=>({...quote(1),monthly_reserved_micros:950000}),2),/monthly/);
 await assert.rejects(estimatePaidBatch([chapter(1)],'runpod',store,async()=>quote(1),0),/image/);
 let loaded=false;
 await assert.rejects(estimatePaidBatch([chapter(1)],'runpod',store,async()=>{loaded=true;return quote(1)},NaN),/invalid/);
 assert.equal(loaded,false);
});

test('batch stops on an uncertain episode and retains its recovery key',async()=>{
 const store=storage();const plan=await estimatePaidBatch([chapter(1),chapter(2),chapter(3)],'runpod',store,async id=>quote(id),2);
 const sent=[],queued=[],uncertain=[];
 await assert.rejects(queuePaidBatch(plan,store,{resolution:'720p',max_images:2},async(id,body,key)=>{
  sent.push({id,body,key});if(id===2)throw new TypeError('lost response');return {id:100+id,chapter_id:id};
 },id=>queued.push(id),id=>uncertain.push(id)),/lost response/);
 assert.deepEqual(sent.map(item=>item.id),[1,2]);assert.deepEqual(queued,[1]);assert.deepEqual(uncertain,[2]);
 assert.equal(sent[0].body.max_cost,'0.100000');assert.equal(sent[0].body.paid_confirmed,true);
 assert.ok(readPendingCreations(store)['episode-job:2']);assert.equal(readPendingCreations(store)['episode-job:1'],undefined);
});

test('batch queues each approved revision and never dispatches after an invalid response',async()=>{
 const store=storage();const plan=await estimatePaidBatch([chapter(1),chapter(2)],'runpod',store,async id=>quote(id),2);
 const queued=[],uncertain=[],sent=[];
 await assert.rejects(queuePaidBatch(plan,store,{resolution:'720p',max_images:2},async(id,body)=>{
  sent.push(id);assert.equal(body.expected_plan_revision,id);
  return id===1?{id:101,chapter_id:1}:{id:0,chapter_id:2};
 },id=>queued.push(id),id=>uncertain.push(id)),/response was invalid/);
 assert.deepEqual(sent,[1,2]);assert.deepEqual(queued,[1]);assert.deepEqual(uncertain,[2]);
 assert.ok(readPendingCreations(store)['episode-job:2']);
 await assert.rejects(estimatePaidBatch([chapter(2)],'runpod',store,async()=>quote(2),2),/pending request/);
});

test('paid batch binds each animation allocation to its episode quote',async()=>{
 const store=storage(),request={mode:'full',seconds:12,budgetMicros:400000};
 const animation=id=>({mode:'full',plan_revision:id,estimate_token:'b'.repeat(64),generation_available:true,
  estimated_seconds:6,estimated_cost_micros:200000,allocations:[{scene_id:`scene-${id}`,scene_index:0,priority:5,allocated_seconds:6,clips:[6],continuation:'previous_frame',estimated_cost_micros:200000,partial:true}]});
 const load=async id=>({...quote(id),video_estimated_micros:200000,estimated_paid_total_micros:300000});
 const plan=await estimatePaidBatch([chapter(1),chapter(2)],'runpod',store,load,2,request,async c=>animation(c.id));
 const sent=[];await queuePaidBatch(plan,store,{resolution:'720p',max_images:2},async(id,body)=>{sent.push(body);return {id:100+id,chapter_id:id}},()=>{},()=>{});
 assert.equal(plan.total,600000);assert.equal(sent[0].animation_mode,'full');assert.equal(sent[0].animation_estimate_token,'b'.repeat(64));
 assert.equal(sent[0].max_animated_seconds,12);assert.equal(sent[0].max_animation_cost_micros,400000);assert.equal(sent[0].max_cost,'0.300000');
 await assert.rejects(estimatePaidBatch([chapter(1)],'runpod',store,load,2,request,async()=>({...animation(1),estimated_cost_micros:1})),/animation estimate/);
 await assert.rejects(estimatePaidBatch([chapter(1)],'runpod',store,async()=>({...quote(1),video_estimated_micros:300000,estimated_paid_total_micros:400000}),2,request,async()=>animation(1)),/animation cost/);
 await assert.rejects(estimatePaidBatch([chapter(1)],'runpod',store,load,2,request,async()=>({...animation(1),allocations:[]})),/No animation fits/);
 const disabled=await estimatePaidBatch([chapter(1)],'runpod',store,load,2,request,async()=>({...animation(1),generation_available:false}));
 let submitted=false;await assert.rejects(queuePaidBatch(disabled,store,{},async()=>{submitted=true},()=>{},()=>{}),/not enabled/);assert.equal(submitted,false);
});

test('batch review queues only the confirmed saved chapters and surfaces partial failure',async()=>{
 const uiTarget=fileURLToPath(new URL('./.paid-batch-ui-test.cjs',import.meta.url));
 const oldWindow=globalThis.window;
 try{
  await build({stdin:{contents:"export {default as Batch} from './PaidBatchGenerator.tsx'; export {render,reset} from 'react';",resolveDir:fileURLToPath(new URL('../src',import.meta.url)),loader:'ts'},outfile:uiTarget,bundle:true,platform:'node',format:'cjs',jsx:'transform',logLevel:'silent',plugins:[{name:'fake-react',setup(build){
   build.onResolve({filter:/^react$/},()=>({path:'react',namespace:'fake-react'}));
   build.onResolve({filter:/^react\/jsx-runtime$/},()=>({path:'jsx',namespace:'fake-jsx'}));
   build.onLoad({filter:/.*/,namespace:'fake-jsx'},()=>({contents:"export const jsx=(type,props)=>({type,props});export const jsxs=jsx;export const Fragment='fragment';",loader:'js'}));
   build.onLoad({filter:/.*/,namespace:'fake-react'},()=>({contents:`let values=[],index=0;export function reset(){values=[];index=0}export function render(component,props){index=0;return component(props)}export function useState(initial){const i=index++;if(!(i in values))values[i]=initial;return [values[i],v=>{values[i]=typeof v==='function'?v(values[i]):v}]}export function useRef(initial){const i=index++;if(!(i in values))values[i]={current:initial};return values[i]}export default {createElement:(type,props,...children)=>({type,props:{...props,children}})};`,loader:'js'}));
  }}]});
  const {Batch,render,reset}=createRequire(import.meta.url)(uiTarget);const store=storage();
  globalThis.window={localStorage:store,confirm:()=>true};
  const queued=[],uncertain=[],sent=[];let refreshed=0,rejectSecond;
  const heldFailure=new Promise((_resolve,reject)=>{rejectSecond=reject});
  const props={novelId:1,chapters:[chapter(1),chapter(2),chapter(3)],provider:'runpod',paidEnabled:true,disabled:false,
   options:{resolution:'720p',render_quality:'fast',video_encoder:'libx264',embed_subtitles:false,normalize_audio:false,aspect_ratio:'16:9',max_images:2,music_volume:.15,ducking_ratio:8,narrator_volume:1,scheduled_at:'',approval_expires_at:''},
   load:async id=>quote(id),submit:async(id)=>{sent.push(id);if(id===2)return heldFailure;return {id:100+id,chapter_id:id}},onQueued:id=>queued.push(id),onUncertain:id=>uncertain.push(id),onRefresh:async()=>{refreshed++},onBusyChange:()=>{}};
  const walk=node=>Array.isArray(node)?node.flatMap(walk):node&&typeof node==='object'&&node.props?[node,...walk(node.props.children)]:[];
  reset();let tree=walk(render(Batch,props));await tree.find(item=>item.type==='button'&&item.props.children==='Review selected episode costs').props.onClick();
  tree=walk(render(Batch,props));const confirm=tree.find(item=>item.type==='button'&&JSON.stringify(item.props.children).includes('Confirm and queue'));assert.ok(confirm);
  const running=confirm.props.onClick();await new Promise(resolve=>setImmediate(resolve));
  tree=walk(render(Batch,props));assert.ok(tree.some(item=>item.props.role==='status'&&JSON.stringify(item.props.children).includes('Queued')&&JSON.stringify(item.props.children).includes('1')));
  rejectSecond(new TypeError('lost response'));await running;
  tree=walk(render(Batch,props));assert.deepEqual(sent,[1,2]);assert.deepEqual(queued,[1]);assert.deepEqual(uncertain,[2]);assert.equal(refreshed,1);
  assert.ok(tree.some(item=>item.props.role==='status'&&JSON.stringify(item.props.children).includes('batch stopped')));
  assert.ok(readPendingCreations(store)['episode-job:2']);
  // An estimate returned after the user changes the selection cannot be approved.
  const fresh=storage();globalThis.window={localStorage:fresh,confirm:()=>true};
  let release;const held=new Promise(resolve=>{release=resolve});
  const slow={...props,load:async id=>{if(id===1)await held;return quote(id)}};
  reset();tree=walk(render(Batch,slow));const pending=tree.find(item=>item.type==='button'&&item.props.children==='Review selected episode costs').props.onClick();
  const changed={...slow,chapters:slow.chapters.slice(0,2)};render(Batch,changed);release();await pending;
  tree=walk(render(Batch,changed));assert.equal(tree.some(item=>item.type==='button'&&JSON.stringify(item.props.children).includes('Confirm and queue')),false);
  assert.ok(tree.some(item=>item.props.role==='status'&&JSON.stringify(item.props.children).includes('Selection or settings changed')));
  // A RunPod animation batch includes the reviewed per-episode allocation.
  globalThis.window={localStorage:storage(),confirm:()=>true};const animatedBodies=[];
  const animated={...props,chapters:[chapter(1)],videoProvider:'runpod_hailuo',lipAvailable:true,
   load:async()=>({...quote(1),video_estimated_micros:200000,estimated_paid_total_micros:300000}),
   loadAnimation:async()=>({mode:'full',plan_revision:1,estimate_token:'b'.repeat(64),generation_available:true,estimated_seconds:6,estimated_cost_micros:200000,allocations:[{scene_id:'scene-1',scene_index:0,priority:5,allocated_seconds:6,clips:[6],continuation:'previous_frame',estimated_cost_micros:200000,partial:true}]}),
   submit:async(id,body)=>{animatedBodies.push(body);return {id:101,chapter_id:id}}};
  reset();tree=walk(render(Batch,animated));tree.find(item=>item.props.id==='paid-batch-animation').props.onChange({target:{value:'full'}});
  tree=walk(render(Batch,animated));tree.find(item=>item.props.id==='paid-batch-video-budget').props.onChange({target:{value:'0.4'}});
  tree=walk(render(Batch,animated));tree.find(item=>item.type==='input'&&item.props.type==='checkbox').props.onChange({target:{checked:true}});
  tree=walk(render(Batch,animated));await tree.find(item=>item.type==='button'&&item.props.children==='Review selected episode costs').props.onClick();
  tree=walk(render(Batch,animated));await tree.find(item=>item.type==='button'&&JSON.stringify(item.props.children).includes('Confirm and queue')).props.onClick();
  assert.equal(animatedBodies[0].animation_mode,'full');assert.equal(animatedBodies[0].animation_estimate_token,'b'.repeat(64));assert.equal(animatedBodies[0].max_cost,'0.300000');
  assert.equal(animatedBodies[0].lip_sync,true);assert.equal(animatedBodies[0].lip_sync_authorized,true);
  globalThis.window={localStorage:storage(),confirm:()=>true};animatedBodies.length=0;
  const runway={...animated,videoProvider:'runway_kling'};reset();tree=walk(render(Batch,runway));
  tree.find(item=>item.props.id==='paid-batch-animation').props.onChange({target:{value:'full'}});
  tree=walk(render(Batch,runway));tree.find(item=>item.props.id==='paid-batch-video-budget').props.onChange({target:{value:'0.4'}});
  tree=walk(render(Batch,runway));await tree.find(item=>item.type==='button'&&item.props.children==='Review selected episode costs').props.onClick();
  tree=walk(render(Batch,runway));await tree.find(item=>item.type==='button'&&JSON.stringify(item.props.children).includes('Confirm and queue')).props.onClick();
  assert.equal(animatedBodies[0].animation_mode,'full');assert.equal(animatedBodies[0].animation_estimate_token,'b'.repeat(64));
 }finally{globalThis.window=oldWindow;rmSync(uiTarget,{force:true})}
});
