import {test} from 'node:test';
import assert from 'node:assert/strict';
import {build} from 'esbuild';
import {createRequire} from 'node:module';
import {fileURLToPath} from 'node:url';
import {rmSync} from 'node:fs';

test('whole-novel review imports batches in order and preserves unfinished work after interruption',async()=>{
 const target=fileURLToPath(new URL('./.whole-novel-import.cjs',import.meta.url));
 const oldFetch=globalThis.fetch,oldWindow=globalThis.window;
 try{
  await build({stdin:{contents:"export {default as Import} from './EpubSectionImport.tsx';export {render,reset} from 'react';",resolveDir:fileURLToPath(new URL('../src',import.meta.url)),loader:'js'},outfile:target,bundle:true,platform:'node',format:'cjs',logLevel:'silent',plugins:[{name:'fake-react',setup(b){
   b.onResolve({filter:/^react$/},()=>({path:'react',namespace:'fake-react'}));b.onResolve({filter:/^react\/jsx-runtime$/},()=>({path:'jsx',namespace:'fake-jsx'}));
   b.onLoad({filter:/.*/,namespace:'fake-jsx'},()=>({contents:"export const jsx=(type,props)=>({type,props});export const jsxs=jsx;export const Fragment='fragment';",loader:'js'}));
   b.onLoad({filter:/.*/,namespace:'fake-react'},()=>({contents:"let values=[],index=0;export function reset(){values=[];index=0}export function render(component,props){index=0;return component(props)}export function useEffect(f){f()}export function useState(initial){let i=index++;if(!(i in values))values[i]=typeof initial==='function'?initial():initial;return [values[i],v=>{values[i]=typeof v==='function'?v(values[i]):v}]}export function useRef(value){let i=index++;if(!(i in values))values[i]={current:value};return values[i]}",loader:'js'}));
  }}]});
  const {Import,render,reset}=createRequire(import.meta.url)(target),storage=new Map(),listeners=new Map();
  globalThis.window={localStorage:{getItem:key=>storage.get(key)??null,setItem:(key,value)=>storage.set(key,value)},addEventListener:(type,cb)=>listeners.set(cb,type),removeEventListener:cb=>listeners.delete(cb),dispatchEvent:event=>{for(const [cb,type] of listeners)if(type===event.type)cb(event)}};
  const sections=Array.from({length:45},(_,i)=>({title:`Chapter ${i+1}`,text:`Original passage ${i+1}`}));
  const walk=node=>Array.isArray(node)?node.flatMap(walk):node&&typeof node==='object'&&node.props?[node,...walk(node.props.children)]:[];
  let batches=[],refreshes=0,uncertain=0,active=[];
  const props={novelId:7,nextNumber:4,disabled:false,onChanged:async()=>{refreshes++},onUncertain:()=>{uncertain++},onPreviewActiveChange:value=>active.push(value)};
  function configure(failSecond){globalThis.fetch=async(url,options)=>{
   if(String(url).endsWith('/text-preview'))return {ok:true,json:async()=>({sections})};
   const chapters=JSON.parse(options.body).chapters;batches.push(chapters);
   if(failSecond&&batches.length===2)throw new TypeError('connection lost');
   return {ok:true,json:async()=>chapters.map(c=>({id:c.number,novel_id:7,...c,status:'imported',plan:null,plan_revision:0}))};
  }}
  async function prepare(){
   let tree=walk(render(Import,props));tree.find(n=>n.props.id==='epub-preview-7').props.onChange({currentTarget:{files:[new File(['data'],'book.txt')],value:'x'}});
   await new Promise(resolve=>setImmediate(resolve));tree=walk(render(Import,props));
   tree.find(n=>n.type==='button'&&Array.isArray(n.props.children)&&n.props.children.join('')==='Select all 45 sections').props.onClick();
   return walk(render(Import,props));
  }
  configure(false);reset();let tree=await prepare();await tree.find(n=>n.type==='button'&&n.props.children==='Import selected sections').props.onClick();
  assert.deepEqual(batches.map(batch=>batch.length),[20,20,5]);
  assert.deepEqual(batches.flat().map(c=>c.number),Array.from({length:45},(_,i)=>i+4));
  assert.equal(refreshes,3);assert.equal(uncertain,0);assert.equal(active.at(-1),false);
  assert.deepEqual(JSON.parse(storage.get('novelstudio.pending-creations.v1')),{});
  storage.clear();batches=[];refreshes=0;uncertain=0;active=[];configure(true);reset();tree=await prepare();
  await tree.find(n=>n.type==='button'&&n.props.children==='Import selected sections').props.onClick();
  assert.deepEqual(batches.map(batch=>batch.length),[20,20]);assert.equal(refreshes,1);assert.equal(uncertain,1);
  assert.ok(storage.get('novelstudio.pending-creations.v1').includes('chapter:7'));
  assert.equal(storage.get('novelstudio.pending-creations.v1').includes('Original passage'),false);
  tree=walk(render(Import,props));assert.ok(tree.some(n=>n.props.role==='status'&&String(n.props.children).includes('20 sections imported')));
  assert.equal(tree.filter(n=>n.type==='input'&&n.props.type==='checkbox'&&n.props.checked).length,0);
  tree.find(n=>n.type==='button'&&n.props.children==='Next sections').props.onClick();tree=walk(render(Import,props));
  assert.equal(tree.filter(n=>n.type==='input'&&n.props.type==='checkbox'&&n.props.checked).length,5);
  assert.equal(active.at(-1),true);
  const pending=JSON.parse(storage.get('novelstudio.pending-creations.v1'))['chapter:7'];
  storage.set('novelstudio.pending-creations.v1','{}');
  window.dispatchEvent(new CustomEvent('novelstudio-chapter-recovered',{detail:{novelId:7,token:'different',resourceIds:Array.from({length:20},(_,i)=>i+24)}}));
  window.dispatchEvent(new CustomEvent('novelstudio-chapter-recovered',{detail:{novelId:7,token:pending.token,resourceIds:[24]}}));
  tree=walk(render(Import,props));assert.equal(tree.filter(n=>n.type==='input'&&n.props.type==='checkbox').length,5);
  assert.equal(tree.some(n=>n.props.role==='status'&&String(n.props.children).includes('already imported')),false);
  window.dispatchEvent(new CustomEvent('novelstudio-chapter-recovered',{detail:{novelId:7,token:pending.token,resourceIds:Array.from({length:20},(_,i)=>i+24)}}));
  tree=walk(render(Import,props));assert.equal(tree.filter(n=>n.type==='input'&&n.props.type==='checkbox').length,5);
  assert.equal(tree.filter(n=>n.type==='input'&&n.props.type==='checkbox'&&n.props.checked).length,5);
  assert.ok(tree.some(n=>n.props.role==='status'&&String(n.props.children).includes('already imported')));
  await tree.find(n=>n.type==='button'&&n.props.children==='Import selected sections').props.onClick();
  assert.deepEqual(batches[2].map(c=>c.number),[44,45,46,47,48]);assert.equal(active.at(-1),false);
  // A definite rejection keeps the rejected and later sections selected; a
  // retry begins after the confirmed batch without recreating it.
  storage.clear();batches=[];refreshes=0;uncertain=0;active=[];reset();
  globalThis.fetch=async(url,options)=>{
   if(String(url).endsWith('/text-preview'))return {ok:true,json:async()=>({sections})};
   const chapters=JSON.parse(options.body).chapters;batches.push(chapters);
   if(batches.length===2)return {ok:false,status:409,json:async()=>({detail:'Number already in use'})};
   return {ok:true,json:async()=>chapters.map(c=>({id:c.number,novel_id:7,...c,status:'imported',plan:null,plan_revision:0}))};
  };
  tree=await prepare();await tree.find(n=>n.type==='button'&&n.props.children==='Import selected sections').props.onClick();
  tree=walk(render(Import,props));assert.equal(uncertain,0);assert.deepEqual(JSON.parse(storage.get('novelstudio.pending-creations.v1')),{});
  assert.ok(tree.some(n=>n.props.role==='status'&&String(n.props.children).includes('20 sections imported')));
  await tree.find(n=>n.type==='button'&&n.props.children==='Import selected sections').props.onClick();
  assert.deepEqual(batches.map(batch=>batch.length),[20,20,20,5]);
  assert.deepEqual(batches.slice(2).flat().map(c=>c.number),Array.from({length:25},(_,i)=>i+24));
  assert.equal(active.at(-1),false);
  // A restored draft stays local and never preselects sections for import.
  reset();tree=walk(render(Import,props));const draft=JSON.stringify({version:1,novelId:7,sections:[{sourceIndex:4,title:'Revised title',text:'Revised passage',selected:true}],skippedPages:[3]});
  tree.find(n=>n.props.id==='import-draft-7').props.onChange({currentTarget:{files:[new File([draft],'draft.json')],value:'x'}});
  await new Promise(resolve=>setImmediate(resolve));tree=walk(render(Import,props));
  assert.equal(tree.find(n=>n.props.id==='epub-title-7-0').props.value,'Revised title');
  assert.equal(tree.find(n=>n.type==='input'&&n.props.type==='checkbox').props.checked,false);
  assert.ok(tree.some(n=>n.props.role==='alert'&&JSON.stringify(n.props.children).includes('3')));
  assert.ok(tree.some(n=>n.props.role==='status'&&String(n.props.children).includes('already imported')));
  assert.equal(active.at(-1),true);
 }finally{globalThis.fetch=oldFetch;globalThis.window=oldWindow;rmSync(target,{force:true})}
});
