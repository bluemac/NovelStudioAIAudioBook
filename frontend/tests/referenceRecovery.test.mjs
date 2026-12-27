import {test} from 'node:test';
import assert from 'node:assert/strict';
import {build} from 'esbuild';
import {createRequire} from 'node:module';
import {fileURLToPath} from 'node:url';
import {rmSync} from 'node:fs';

test('reference cards block unguarded revisions and retain drafts on malformed saves',async()=>{
 const target=fileURLToPath(new URL('./.reference-recovery.cjs',import.meta.url)),oldFetch=globalThis.fetch,oldWindow=globalThis.window;
 try{
  await build({stdin:{contents:`export {ReferenceCard,mergeReferenceJobs,default as ReferenceGallery} from './ReferenceGallery.tsx';export {render,reset} from 'react';`,resolveDir:fileURLToPath(new URL('../src',import.meta.url)),loader:'js'},outfile:target,bundle:true,platform:'node',format:'cjs',logLevel:'silent',plugins:[{name:'fake-react',setup(build){
   build.onResolve({filter:/^react$/},()=>({path:'react',namespace:'fake-react'}));
   build.onResolve({filter:/^react\/jsx-runtime$/},()=>({path:'jsx',namespace:'fake-jsx'}));
   build.onLoad({filter:/.*/,namespace:'fake-jsx'},()=>({contents:`export const jsx=(type,props)=>({type,props});export const jsxs=jsx;export const Fragment='fragment';`,loader:'js'}));
   build.onLoad({filter:/.*/,namespace:'fake-react'},()=>({contents:`let values=[],index=0;export function reset(){values=[];index=0}export function render(component,props){index=0;return component(props)}export function useState(initial){let i=index++;if(!(i in values))values[i]=typeof initial==='function'?initial():initial;return [values[i],v=>{values[i]=typeof v==='function'?v(values[i]):v}]}export function useRef(value){let i=index++;if(!(i in values))values[i]={current:value};return values[i]}export function useEffect(){}`,loader:'js'}));
  }}]});
  const {ReferenceCard,ReferenceGallery,mergeReferenceJobs,render,reset}=createRequire(import.meta.url)(target);
  const newest={id:3,status:'completed'},older={id:2,status:'failed'};
  assert.deepEqual(mergeReferenceJobs([newest],[{...newest,status:'running'},older]).map(job=>[job.id,job.status]),[[3,'completed'],[2,'failed']]);
  const item={id:12,character_id:1,revision:3,image_asset_id:4,label:'Original',angle:'front',expression:'calm',pose:'standing',approved:false,start_chapter:1,end_chapter:null};
  const props={item,characterId:1,reload:async()=>[item]};
  const walk=node=>Array.isArray(node)?node.flatMap(walk):node&&typeof node==='object'&&node.props?[node,...walk(node.props.children)]:[];
  // Invalid numeric edits must not erase a chapter boundary; an intentional blank may.
  reset();let numericTree=walk(render(ReferenceCard,props));
  for(const value of ['', '1e999']) numericTree.find(node=>node.props.id==='reference-12-start').props.onChange({target:{value,validity:{badInput:value===''}}});
  numericTree=walk(render(ReferenceCard,props));assert.equal(numericTree.find(node=>node.props.id==='reference-12-start').props.value,1);
  assert.equal(numericTree.find(node=>node.type==='button'&&node.props.children==='Save reference').props.disabled,true);
  numericTree.find(node=>node.props.id==='reference-12-start').props.onChange({target:{value:'',validity:{badInput:false}}});
  numericTree=walk(render(ReferenceCard,props));assert.equal(numericTree.find(node=>node.props.id==='reference-12-start').props.value,'');
  assert.equal(numericTree.find(node=>node.type==='button'&&node.props.children==='Save reference').props.disabled,false);
  numericTree.find(node=>node.props.id==='reference-12-end').props.onChange({target:{value:'3',validity:{badInput:false}}});
  numericTree=walk(render(ReferenceCard,props));assert.equal(numericTree.find(node=>node.type==='button'&&node.props.children==='Save reference').props.disabled,true);
  globalThis.fetch=async()=>({ok:true,status:200,json:async()=>({id:12,character_id:1,revision:4})});
  reset();let tree=walk(render(ReferenceCard,props));tree.find(node=>node.props.id==='reference-12-label').props.onChange({target:{value:'My draft'}});
  tree=walk(render(ReferenceCard,props));await tree.find(node=>node.type==='button'&&node.props.children==='Save reference').props.onClick();
  tree=walk(render(ReferenceCard,props));assert.equal(tree.find(node=>node.props.id==='reference-12-label').props.value,'My draft');
  assert.equal(tree.find(node=>node.type==='button'&&node.props.children==='Save reference').props.disabled,true);
  assert.ok(tree.some(node=>node.props.role==='alert'));
  reset();tree=walk(render(ReferenceCard,{...props,item:{...item,revision:undefined}}));
  assert.equal(tree.find(node=>node.type==='button'&&node.props.children==='Save reference').props.disabled,true);
  reset();globalThis.fetch=async()=>({ok:false,status:500,json:async()=>({detail:'Failed'})});
  tree=walk(render(ReferenceCard,props));await tree.find(node=>node.type==='button'&&node.props.children==='Save reference').props.onClick();
  tree=walk(render(ReferenceCard,props));assert.equal(tree.find(node=>node.type==='button'&&node.props.children==='Save reference').props.disabled,true);
  const failedProps={...props,reload:async()=>{throw new Error('offline')}};
  await tree.find(node=>node.type==='button'&&node.props.children==='Discard draft and load current version').props.onClick();
  tree=walk(render(ReferenceCard,props));assert.equal(tree.find(node=>node.type==='button'&&node.props.children==='Save reference').props.disabled,false);
  // A failed explicit refresh cannot unlock an uncertain reference edit.
  reset();tree=walk(render(ReferenceCard,failedProps));await tree.find(node=>node.type==='button'&&node.props.children==='Save reference').props.onClick();
  tree=walk(render(ReferenceCard,failedProps));await tree.find(node=>node.type==='button'&&node.props.children==='Discard draft and load current version').props.onClick();
  tree=walk(render(ReferenceCard,failedProps));assert.equal(tree.find(node=>node.type==='button'&&node.props.children==='Save reference').props.disabled,true);
  // A lost generation response blocks another start until a valid refresh.
  const storage=new Map();globalThis.window={localStorage:{getItem:key=>storage.get(key)??null,setItem:(key,value)=>storage.set(key,value)}};
  reset();const galleryProps={characterId:1,images:[],provider:'mock'};
  tree=walk(render(ReferenceGallery,galleryProps));tree.find(node=>node.type==='details').props.onToggle({currentTarget:{open:true}});
  tree=walk(render(ReferenceGallery,galleryProps));await tree.find(node=>node.type==='button'&&node.props.children==='Generate reference-sheet candidate').props.onClick();
  tree=walk(render(ReferenceGallery,galleryProps));assert.equal(tree.find(node=>node.type==='button'&&node.props.children==='Generate reference-sheet candidate').props.disabled,true);
  // A remounted gallery restores the pending operation from browser storage.
  reset();tree=walk(render(ReferenceGallery,galleryProps));tree.find(node=>node.type==='details').props.onToggle({currentTarget:{open:true}});
  tree=walk(render(ReferenceGallery,galleryProps));assert.equal(tree.find(node=>node.type==='button'&&node.props.children==='Generate reference-sheet candidate').props.disabled,true);
  globalThis.fetch=async()=>({ok:false,status:503,json:async()=>({})});
  await tree.find(node=>node.type==='button'&&node.props.children==='Refresh references and jobs').props.onClick();
  tree=walk(render(ReferenceGallery,galleryProps));assert.equal(tree.find(node=>node.type==='button'&&node.props.children==='Generate reference-sheet candidate').props.disabled,true);
  globalThis.fetch=async url=>({ok:true,status:200,json:async()=>url.includes('/creation-receipts/')?{status:'committed',scope:'reference-job:1',resource_ids:[88]}:url.includes('/reference-jobs/88')?{id:88,character_id:2,status:'completed',error:null,reference_id:null,cancel_requested:false}:[]});
  await tree.find(node=>node.type==='button'&&node.props.children==='Refresh references and jobs').props.onClick();
  tree=walk(render(ReferenceGallery,galleryProps));assert.equal(tree.find(node=>node.type==='button'&&node.props.children==='Generate reference-sheet candidate').props.disabled,true);
  globalThis.fetch=async url=>({ok:true,status:200,json:async()=>url.includes('/creation-receipts/')?{status:'committed',scope:'reference-job:1',resource_ids:[88]}:url.includes('/reference-jobs/88')?{id:88,character_id:1,status:'completed',error:null,reference_id:null,cancel_requested:false}:[]});
  await tree.find(node=>node.type==='button'&&node.props.children==='Refresh references and jobs').props.onClick();
  tree=walk(render(ReferenceGallery,galleryProps));assert.equal(tree.find(node=>node.type==='button'&&node.props.children==='Generate reference-sheet candidate').props.disabled,false);
  // A changed recovery key must never release the replacement request.
  const savedKey='00000000-0000-4000-8000-000000000010',replacement='00000000-0000-4000-8000-000000000012';
  storage.set('novelstudio.pending-creations.v1',JSON.stringify({'reference:1':{token:savedKey,scope:'reference-job:1'}}));
  reset();tree=walk(render(ReferenceGallery,galleryProps));
  globalThis.fetch=async url=>url.includes('/creation-receipts/')?{ok:false,status:404,json:async()=>({code:'receipt_not_found'})}:{ok:true,status:200,json:async()=>[]};
  await tree.find(node=>node.type==='button'&&node.props.children==='Refresh references and jobs').props.onClick();
  storage.set('novelstudio.pending-creations.v1',JSON.stringify({'reference:1':{token:replacement,scope:'reference-job:1'}}));
  let released=0;globalThis.fetch=async(_url,options)=>{if(options?.method==='POST')released++;return {ok:true,status:200,json:async()=>[]}};
  tree=walk(render(ReferenceGallery,galleryProps));await tree.find(node=>node.type==='button'&&node.props.children==='Cancel pending operation').props.onClick();
  assert.equal(released,0);assert.ok(storage.get('novelstudio.pending-creations.v1').includes(replacement));
  // Older job pages remain available for a manual review, without duplicating recent jobs.
  storage.clear();storage.set('novelstudio.pending-creations.v1',JSON.stringify({'reference:1':{token:'00000000-0000-4000-8000-000000000010',scope:'reference-job:1'}}));
  const job=id=>({id,character_id:1,status:'completed',error:null,reference_id:null,cancel_requested:false});
  let olderRequested=false;
  globalThis.fetch=async url=>({ok:true,status:200,json:async()=>{
   if(url.includes('/creation-receipts/'))return {status:'committed',scope:'reference-job:1',resource_ids:[100]};
   if(url.includes('/reference-jobs/100'))return job(100);
   if(url.includes('before_id=81')){olderRequested=true;return [80,79,78,77,76].map(job)}
   if(url.endsWith('/reference-jobs'))return Array.from({length:20},(_,index)=>job(100-index));
   return [];
  }});
  reset();tree=walk(render(ReferenceGallery,galleryProps));tree.find(node=>node.type==='details').props.onToggle({currentTarget:{open:true}});
  tree=walk(render(ReferenceGallery,galleryProps));await tree.find(node=>node.type==='button'&&node.props.children==='Refresh references and jobs').props.onClick();
  tree=walk(render(ReferenceGallery,galleryProps));await tree.find(node=>node.type==='button'&&node.props.children==='Load older reference jobs').props.onClick();
  tree=walk(render(ReferenceGallery,galleryProps));assert.equal(olderRequested,true);
  assert.equal(tree.filter(node=>node.type==='p'&&JSON.stringify(node.props.children).includes('Reference job #')).length,25);
  assert.equal(tree.some(node=>node.type==='button'&&node.props.children==='Load older reference jobs'),false);
  // An uncertain retry is restored on remount and reconciled by its job ID.
  storage.clear();storage.set('novelstudio.pending-creations.v1',JSON.stringify({'reference-retry:1:88':{token:'00000000-0000-4000-8000-000000000011',scope:'reference-retry:88'}}));
  globalThis.fetch=async url=>({ok:true,status:200,json:async()=>url.includes('/creation-receipts/')?{status:'committed',scope:'reference-retry:88',resource_ids:[88]}:url.includes('/reference-jobs/88')?{...job(88),status:'failed'}:[]});
  reset();tree=walk(render(ReferenceGallery,galleryProps));tree.find(node=>node.type==='details').props.onToggle({currentTarget:{open:true}});
  tree=walk(render(ReferenceGallery,galleryProps));assert.equal(tree.find(node=>node.type==='button'&&node.props.children==='Generate reference-sheet candidate').props.disabled,true);
  await tree.find(node=>node.type==='button'&&node.props.children==='Refresh retry status').props.onClick();
  tree=walk(render(ReferenceGallery,galleryProps));assert.equal(tree.some(node=>node.type==='button'&&node.props.children==='Refresh retry status'),false);
  assert.ok(tree.some(node=>node.type==='p'&&JSON.stringify(node.props.children).includes('Reference job #')));
  // A successful start remains visible and blocks a duplicate if list refresh fails.
  storage.clear();globalThis.fetch=async (_url,options)=>options?.method==='POST'?{ok:true,status:202,json:async()=>({...job(101),status:'queued'})}:{ok:false,status:503,json:async()=>({})};
  reset();tree=walk(render(ReferenceGallery,galleryProps));tree.find(node=>node.type==='details').props.onToggle({currentTarget:{open:true}});
  tree=walk(render(ReferenceGallery,galleryProps));await tree.find(node=>node.type==='button'&&node.props.children==='Generate reference-sheet candidate').props.onClick();
  tree=walk(render(ReferenceGallery,galleryProps));assert.equal(tree.find(node=>node.type==='button'&&node.props.children==='Generate reference-sheet candidate').props.disabled,true);
  assert.ok(tree.some(node=>node.type==='p'&&JSON.stringify(node.props.children).includes('101')));
  // Paid references cannot be submitted until a quote is reviewed and confirmed.
  storage.clear();let paidPosts=0,confirmed=0;
  globalThis.window.confirm=()=>{confirmed++;return true};
  globalThis.fetch=async (url,options)=>{if(url.endsWith('/reference-estimate'))return {ok:true,status:200,json:async()=>({estimate_token:'a'.repeat(64),estimate_micros:100000,monthly_reserved_micros:0,monthly_limit_micros:5000000})};if(options?.method==='POST'){paidPosts++;const body=JSON.parse(options.body);assert.equal(body.paid_confirmed,true);assert.equal(body.max_cost,'0.100000');return {ok:true,status:202,json:async()=>({...job(102),status:'queued'})}}return {ok:true,status:200,json:async()=>[]}};
  const paidProps={...galleryProps,provider:'runpod',paidEnabled:true};reset();tree=walk(render(ReferenceGallery,paidProps));
  assert.equal(tree.find(node=>node.type==='button'&&node.props.children==='Confirm and generate paid reference').props.disabled,true);
  await tree.find(node=>node.type==='button'&&node.props.children==='Review RunPod reference cost').props.onClick();
  tree=walk(render(ReferenceGallery,paidProps));assert.equal(tree.find(node=>node.type==='button'&&node.props.children==='Confirm and generate paid reference').props.disabled,false);
  tree.find(node=>node.type==='button'&&node.props.children==='Confirm and generate paid reference').props.onClick();
  await new Promise(resolve=>setTimeout(resolve,10));assert.equal(confirmed,1);assert.equal(paidPosts,1);
 }finally{globalThis.fetch=oldFetch;globalThis.window=oldWindow;rmSync(target,{force:true})}
});
