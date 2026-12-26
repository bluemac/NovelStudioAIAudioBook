import {test} from 'node:test';
import assert from 'node:assert/strict';
import {build} from 'esbuild';
import {createRequire} from 'node:module';
import {fileURLToPath} from 'node:url';
import {rmSync} from 'node:fs';

test('EPUB preview is review-only and selected sections use durable atomic import',async()=>{
 const target=fileURLToPath(new URL('./.epub-sections-test.cjs',import.meta.url)),oldFetch=globalThis.fetch,oldWindow=globalThis.window;
 try{
  await build({stdin:{contents:"export {default as Import} from './EpubSectionImport.tsx';export {render,reset} from 'react';",resolveDir:fileURLToPath(new URL('../src',import.meta.url)),loader:'js'},outfile:target,bundle:true,platform:'node',format:'cjs',logLevel:'silent',plugins:[{name:'fake-react',setup(build){
   build.onResolve({filter:/^react$/},()=>({path:'react',namespace:'fake-react'}));build.onResolve({filter:/^react\/jsx-runtime$/},()=>({path:'jsx',namespace:'fake-jsx'}));
   build.onLoad({filter:/.*/,namespace:'fake-jsx'},()=>({contents:"export const jsx=(type,props)=>({type,props});export const jsxs=jsx;export const Fragment='fragment';",loader:'js'}));
   build.onLoad({filter:/.*/,namespace:'fake-react'},()=>({contents:"let values=[],index=0;export function reset(){values=[];index=0}export function render(component,props){index=0;return component(props)}export function useEffect(){}export function useState(initial){let i=index++;if(!(i in values))values[i]=typeof initial==='function'?initial():initial;return [values[i],v=>{values[i]=typeof v==='function'?v(values[i]):v}]}export function useRef(value){let i=index++;if(!(i in values))values[i]={current:value};return values[i]}",loader:'js'}));
  }}]});
  const {Import,render,reset}=createRequire(import.meta.url)(target),storage=new Map();globalThis.window={localStorage:{getItem:key=>storage.get(key)??null,setItem:(key,value)=>storage.set(key,value)}};
  let requests=[],refreshes=0,uncertain=0,previewEvents=[];
  const props={novelId:7,nextNumber:4,disabled:false,onChanged:async()=>{refreshes++},onUncertain:()=>{uncertain++},onPreviewActiveChange:value=>previewEvents.push(value)};
  globalThis.fetch=async(url,options)=>{requests.push({url,options});if(String(url).endsWith('/epub-preview'))return {ok:true,json:async()=>({sections:[{title:'One',text:'First text'},{title:'Two',text:'Second text'}]})};
   const {chapters}=JSON.parse(options.body);return {ok:true,json:async()=>chapters.map((c,i)=>({id:i+1,novel_id:7,...c,status:'imported',plan:null,plan_revision:0}))}};
  const walk=node=>Array.isArray(node)?node.flatMap(walk):node&&typeof node==='object'&&node.props?[node,...walk(node.props.children)]:[];
  reset();let tree=walk(render(Import,props));tree.find(n=>n.props.id==='epub-preview-7').props.onChange({currentTarget:{files:[new File(['data'],'book.epub')],value:'x'}});
  await new Promise(resolve=>setImmediate(resolve));tree=walk(render(Import,props));
  assert.equal(requests.length,1);assert.ok(String(requests[0].url).endsWith('/epub-preview'));
  assert.equal(previewEvents.at(-1),true);assert.equal(tree.find(n=>n.props.id==='epub-preview-7').props.disabled,true);
  tree.find(n=>n.props.id==='epub-preview-7').props.onChange({currentTarget:{files:[new File(['other'],'other.epub')],value:'x'}});
  await new Promise(resolve=>setImmediate(resolve));assert.equal(requests.length,1);
  assert.equal(tree.find(n=>n.type==='button'&&n.props.children==='Import selected sections').props.disabled,true);
  const boxes=tree.filter(n=>n.type==='input'&&n.props.type==='checkbox');boxes[0].props.onChange({target:{checked:true}});
  tree=walk(render(Import,props));tree.find(n=>n.props.id==='epub-title-7-0').props.onChange({target:{value:'Reviewed title'}});
  tree=walk(render(Import,props));await tree.find(n=>n.type==='button'&&n.props.children==='Import selected sections').props.onClick();
  assert.equal(refreshes,1);assert.equal(uncertain,0);assert.equal(requests.length,2);
  assert.ok(requests[1].options.headers['Idempotency-Key']);assert.deepEqual(JSON.parse(requests[1].options.body).chapters,[{title:'Reviewed title',number:4,text:'First text'}]);
  assert.deepEqual(JSON.parse(storage.get('novelstudio.pending-creations.v1')),{});
  tree=walk(render(Import,props));assert.ok(tree.some(n=>n.type==='summary'&&JSON.stringify(n.props.children).includes('Two')));
  assert.equal(tree.some(n=>n.type==='summary'&&JSON.stringify(n.props.children).includes('Reviewed title')),false);
  // A stale parent list cannot reuse an episode number after a successful batch.
  tree.find(n=>n.type==='input'&&n.props.type==='checkbox').props.onChange({target:{checked:true}});
  tree=walk(render(Import,props));await tree.find(n=>n.type==='button'&&n.props.children==='Import selected sections').props.onClick();
  assert.equal(JSON.parse(requests[2].options.body).chapters[0].number,5);
  assert.equal(previewEvents.at(-1),false);
  // A reviewer may choose a later starting episode, but cannot select a conflicting earlier one.
  storage.clear();reset();requests=[];
  tree=walk(render(Import,props));tree.find(n=>n.props.id==='epub-preview-7').props.onChange({currentTarget:{files:[new File(['data'],'book.epub')],value:'x'}});
  await new Promise(resolve=>setImmediate(resolve));tree=walk(render(Import,props));tree.find(n=>n.type==='input'&&n.props.type==='checkbox').props.onChange({target:{checked:true}});
  tree=walk(render(Import,props));tree.find(n=>n.props.id==='epub-start-7').props.onChange({currentTarget:{value:'3',validity:{badInput:false}}});
  tree=walk(render(Import,props));assert.equal(tree.find(n=>n.type==='button'&&n.props.children==='Import selected sections').props.disabled,true);
  tree.find(n=>n.props.id==='epub-start-7').props.onChange({currentTarget:{value:'10',validity:{badInput:false}}});
  tree=walk(render(Import,props));tree.find(n=>n.props.id==='epub-start-7').props.onChange({currentTarget:{value:'',validity:{badInput:true}}});
  tree=walk(render(Import,props));assert.equal(tree.find(n=>n.type==='button'&&n.props.children==='Import selected sections').props.disabled,true);
  tree.find(n=>n.props.id==='epub-start-7').props.onChange({currentTarget:{value:'',validity:{badInput:false}}});
  tree=walk(render(Import,props));assert.equal(tree.find(n=>n.type==='button'&&n.props.children==='Import selected sections').props.disabled,false);
  tree.find(n=>n.props.id==='epub-start-7').props.onChange({currentTarget:{value:'10',validity:{badInput:false}}});
  tree=walk(render(Import,props));await tree.find(n=>n.type==='button'&&n.props.children==='Import selected sections').props.onClick();
  assert.equal(JSON.parse(requests[1].options.body).chapters[0].number,10);
  tree=walk(render(Import,props));assert.equal(tree.find(n=>n.props.id==='epub-start-7').props.value,'');
  // An interrupted save keeps the recovery token, and no chapter text is stored.
  reset();requests=[];globalThis.fetch=async(url,options)=>{if(String(url).endsWith('/epub-preview'))return {ok:true,json:async()=>({sections:[{title:'One',text:'Private prose'}]})};throw new TypeError('connection lost')};
  tree=walk(render(Import,props));tree.find(n=>n.props.id==='epub-preview-7').props.onChange({currentTarget:{files:[new File(['data'],'book.epub')],value:'x'}});
  await new Promise(resolve=>setImmediate(resolve));tree=walk(render(Import,props));tree.find(n=>n.type==='input'&&n.props.type==='checkbox').props.onChange({target:{checked:true}});
  tree=walk(render(Import,props));await tree.find(n=>n.type==='button'&&n.props.children==='Import selected sections').props.onClick();
  assert.equal(uncertain,1);assert.ok(storage.get('novelstudio.pending-creations.v1').includes('chapter:7'));assert.equal(storage.get('novelstudio.pending-creations.v1').includes('Private prose'),false);
  tree=walk(render(Import,props));assert.equal(tree.find(n=>n.type==='input'&&n.props.type==='checkbox').props.checked,false);
  // A response from the wrong novel must not clear the saved recovery key.
  storage.clear();reset();uncertain=0;
  globalThis.fetch=async(url,options)=>String(url).endsWith('/epub-preview')?{ok:true,json:async()=>({sections:[{title:'One',text:'Text'}]})}:{ok:true,json:async()=>[{id:1,novel_id:999,number:4,title:'One',text:'Text',status:'imported',plan:null,plan_revision:0}]};
  tree=walk(render(Import,props));tree.find(n=>n.props.id==='epub-preview-7').props.onChange({currentTarget:{files:[new File(['data'],'book.epub')],value:'x'}});
  await new Promise(resolve=>setImmediate(resolve));tree=walk(render(Import,props));tree.find(n=>n.type==='input'&&n.props.type==='checkbox').props.onChange({target:{checked:true}});
  tree=walk(render(Import,props));await tree.find(n=>n.type==='button'&&n.props.children==='Import selected sections').props.onClick();
  assert.equal(uncertain,1);assert.ok(storage.get('novelstudio.pending-creations.v1').includes('chapter:7'));
  // TXT review uses the same candidate editor and never saves during preview.
  storage.clear();reset();requests=[];
  globalThis.fetch=async(url,options)=>{requests.push({url,options});return {ok:true,json:async()=>({sections:[{title:'Chapter 1',text:'Chapter 1\nOnce.'}]})}};
  tree=walk(render(Import,props));tree.find(n=>n.props.id==='epub-preview-7').props.onChange({currentTarget:{files:[new File(['Chapter 1\nOnce.'],'book.txt')],value:'x'}});
  await new Promise(resolve=>setImmediate(resolve));tree=walk(render(Import,props));
  assert.equal(requests.length,1);assert.ok(String(requests[0].url).endsWith('/text-preview'));
  assert.equal(tree.find(n=>n.props.id==='epub-text-7-0').props.value,'Chapter 1\nOnce.');
  // PDF review uses isolated page extraction and the same review editor.
  storage.clear();reset();requests=[];
  globalThis.fetch=async(url,options)=>{requests.push({url,options});return {ok:true,json:async()=>({sections:[{title:'Page 1',text:'Extracted page'}],skipped_pages:[2]})}};
  tree=walk(render(Import,props));tree.find(n=>n.props.id==='epub-preview-7').props.onChange({currentTarget:{files:[new File(['PDF'],'book.pdf')],value:'x'}});
  await new Promise(resolve=>setImmediate(resolve));tree=walk(render(Import,props));
  assert.equal(requests.length,1);assert.ok(String(requests[0].url).endsWith('/pdf-preview'));
  assert.equal(tree.find(n=>n.props.id==='epub-text-7-0').props.value,'Extracted page');
  assert.ok(tree.some(n=>n.props.role==='alert'&&JSON.stringify(n.props.children).includes('No text could be extracted')));
  // Count Unicode code points like the backend, not UTF-16 units.
  storage.clear();reset();const astral='😀'.repeat(100001);
  globalThis.fetch=async()=>({ok:true,json:async()=>({sections:[{title:'Unicode',text:astral}]})});
  tree=walk(render(Import,props));tree.find(n=>n.props.id==='epub-preview-7').props.onChange({currentTarget:{files:[new File(['data'],'book.txt')],value:'x'}});
  await new Promise(resolve=>setImmediate(resolve));tree=walk(render(Import,props));
  assert.equal(tree.find(n=>n.props.id==='epub-text-7-0').props.value,astral);
  tree.find(n=>n.type==='input'&&n.props.type==='checkbox').props.onChange({target:{checked:true}});
  tree=walk(render(Import,props));assert.equal(tree.find(n=>n.type==='button'&&n.props.children==='Import selected sections').props.disabled,false);
  tree.find(n=>n.props.id==='epub-text-7-0').props.onChange({target:{value:'x'.repeat(200001)},currentTarget:{selectionStart:0}});
  tree=walk(render(Import,props));assert.equal(tree.find(n=>n.type==='button'&&n.props.children==='Import selected sections').props.disabled,true);
  // A malformed list of omitted PDF pages must never be presented as complete.
  storage.clear();reset();previewEvents=[];
  globalThis.fetch=async()=>({ok:true,json:async()=>({sections:[{title:'Page 1',text:'Extracted page'}],skipped_pages:[2,2]})});
  tree=walk(render(Import,props));tree.find(n=>n.props.id==='epub-preview-7').props.onChange({currentTarget:{files:[new File(['data'],'book.pdf')],value:'x'}});
  await new Promise(resolve=>setImmediate(resolve));tree=walk(render(Import,props));
  assert.deepEqual(previewEvents,[true,false]);assert.equal(tree.filter(n=>n.type==='textarea').length,0);
  assert.ok(tree.some(n=>n.props.role==='status'&&String(n.props.children).includes('page information was invalid')));
  // Failed preview releases the navigation guard without retaining a draft.
  storage.clear();reset();previewEvents=[];globalThis.fetch=async()=>{throw new TypeError('offline')};
  tree=walk(render(Import,props));tree.find(n=>n.props.id==='epub-preview-7').props.onChange({currentTarget:{files:[new File(['data'],'book.epub')],value:'x'}});
  await new Promise(resolve=>setImmediate(resolve));tree=walk(render(Import,props));
  assert.deepEqual(previewEvents,[true,false]);assert.equal(tree.find(n=>n.props.id==='epub-preview-7').props.disabled,false);
  // Selection persists across pages and unselected sections remain after import.
  storage.clear();reset();let payload;
  const many=Array.from({length:21},(_,i)=>({title:`Section ${i+1}`,text:`Text ${i+1}`}));
  globalThis.fetch=async(url,options)=>String(url).endsWith('/epub-preview')?{ok:true,json:async()=>({sections:many})}:(payload=JSON.parse(options.body),{ok:true,json:async()=>payload.chapters.map((c,i)=>({id:i+20,novel_id:7,...c,status:'imported',plan:null,plan_revision:0}))});
  tree=walk(render(Import,props));tree.find(n=>n.props.id==='epub-preview-7').props.onChange({currentTarget:{files:[new File(['data'],'book.epub')],value:'x'}});
  await new Promise(resolve=>setImmediate(resolve));tree=walk(render(Import,props));assert.equal(tree.filter(n=>n.type==='input'&&n.props.type==='checkbox').length,20);
  tree.find(n=>n.type==='button'&&n.props.children==='Select next sections up to 20').props.onClick();tree=walk(render(Import,props));
  assert.equal(tree.filter(n=>n.type==='input'&&n.props.type==='checkbox'&&n.props.checked).length,20);
  assert.equal(tree.find(n=>n.type==='button'&&n.props.children==='Select next sections up to 20').props.disabled,true);
  tree.find(n=>n.type==='button'&&n.props.children==='Clear section selection').props.onClick();tree=walk(render(Import,props));
  assert.equal(tree.filter(n=>n.type==='input'&&n.props.type==='checkbox'&&n.props.checked).length,0);
  tree.find(n=>n.type==='input'&&n.props.type==='checkbox').props.onChange({target:{checked:true}});
  tree=walk(render(Import,props));tree.find(n=>n.type==='button'&&n.props.children==='Next sections').props.onClick();
  tree=walk(render(Import,props));assert.equal(tree.filter(n=>n.type==='input'&&n.props.type==='checkbox').length,1);tree.find(n=>n.type==='input'&&n.props.type==='checkbox').props.onChange({target:{checked:true}});
  tree=walk(render(Import,props));await tree.find(n=>n.type==='button'&&n.props.children==='Import selected sections').props.onClick();
  assert.deepEqual(payload.chapters.map(c=>c.title),['Section 1','Section 21']);tree=walk(render(Import,props));assert.equal(tree.filter(n=>n.type==='input'&&n.props.type==='checkbox').length,19);
  // A completed import with a failed refresh preserves remaining sections but blocks another import.
  storage.clear();reset();let refreshAttempt=0;
  const refreshProps={...props,onChanged:async()=>{if(++refreshAttempt===1)throw new Error('offline')}};
  globalThis.fetch=async(url,options)=>String(url).endsWith('/epub-preview')?{ok:true,json:async()=>({sections:many.slice(0,2)})}:(payload=JSON.parse(options.body),{ok:true,json:async()=>payload.chapters.map((c,i)=>({id:i+30,novel_id:7,...c,status:'imported',plan:null,plan_revision:0}))});
  tree=walk(render(Import,refreshProps));tree.find(n=>n.props.id==='epub-preview-7').props.onChange({currentTarget:{files:[new File(['data'],'book.epub')],value:'x'}});
  await new Promise(resolve=>setImmediate(resolve));tree=walk(render(Import,refreshProps));tree.find(n=>n.type==='input'&&n.props.type==='checkbox').props.onChange({target:{checked:true}});
  tree=walk(render(Import,refreshProps));await tree.find(n=>n.type==='button'&&n.props.children==='Import selected sections').props.onClick();
  tree=walk(render(Import,refreshProps));assert.equal(tree.find(n=>n.props.id==='epub-preview-7').props.disabled,true);assert.ok(tree.some(n=>n.type==='button'&&n.props.children==='Refresh chapters before continuing'));
  await tree.find(n=>n.type==='button'&&n.props.children==='Refresh chapters before continuing').props.onClick();tree=walk(render(Import,refreshProps));
  assert.equal(tree.find(n=>n.props.id==='epub-preview-7').props.disabled,true);
  tree.find(n=>n.type==='button'&&n.props.children==='Discard preview and choose another file').props.onClick();
  tree=walk(render(Import,refreshProps));assert.equal(tree.find(n=>n.props.id==='epub-preview-7').props.disabled,false);
  assert.equal(tree.filter(n=>n.type==='textarea').length,0);
  // Explicit split and merge preserve text and never split a surrogate pair.
  storage.clear();reset();globalThis.fetch=async()=>({ok:true,json:async()=>({sections:[{title:'One',text:'A😀B'},{title:'Two',text:'Next'}]})});
  tree=walk(render(Import,props));tree.find(n=>n.props.id==='epub-preview-7').props.onChange({currentTarget:{files:[new File(['data'],'book.epub')],value:'x'}});
  await new Promise(resolve=>setImmediate(resolve));tree=walk(render(Import,props));
  tree.find(n=>n.props.id==='epub-text-7-0').props.onSelect({currentTarget:{selectionStart:2}});
  tree.find(n=>n.type==='button'&&n.props.children==='Split at cursor').props.onClick();tree=walk(render(Import,props));
  assert.equal(tree.filter(n=>n.type==='textarea').length,2);assert.ok(tree.some(n=>n.props.role==='status'&&String(n.props.children).includes('middle of a character')));
  tree.find(n=>n.props.id==='epub-text-7-0').props.onSelect({currentTarget:{selectionStart:3}});
  tree.find(n=>n.type==='button'&&n.props.children==='Split at cursor').props.onClick();tree=walk(render(Import,props));
  assert.equal(tree.filter(n=>n.type==='textarea').length,3);assert.equal(tree.find(n=>n.props.id==='epub-text-7-0').props.value,'A😀');assert.equal(tree.find(n=>n.props.id==='epub-text-7-1').props.value,'B');
  tree.find(n=>n.type==='button'&&n.props.children==='Merge with next section').props.onClick();tree=walk(render(Import,props));assert.equal(tree.find(n=>n.props.id==='epub-text-7-0').props.value,'A😀B');
  tree.find(n=>n.type==='button'&&n.props.children==='Merge with next section').props.onClick();tree=walk(render(Import,props));assert.equal(tree.find(n=>n.props.id==='epub-text-7-0').props.value,'A😀B\n\nNext');
  // Reordering keeps selected candidates, and unrelated sections are separated on merge.
  reset();tree=walk(render(Import,props));tree.find(n=>n.props.id==='epub-preview-7').props.onChange({currentTarget:{files:[new File(['data'],'book.epub')],value:'x'}});
  await new Promise(resolve=>setImmediate(resolve));tree=walk(render(Import,props));tree.find(n=>n.props.id==='epub-text-7-0').props.onSelect({currentTarget:{selectionStart:3}});
  const split=tree.find(n=>n.type==='button'&&n.props.children==='Split at cursor');split.props.onClick();split.props.onClick();tree=walk(render(Import,props));assert.equal(tree.filter(n=>n.type==='textarea').length,3);
  tree.filter(n=>n.type==='button'&&n.props.children==='Move section down')[1].props.onClick();tree=walk(render(Import,props));
  assert.deepEqual(tree.filter(n=>n.type==='textarea').map(n=>n.props.value),['A😀','Next','B']);
  tree.find(n=>n.type==='button'&&n.props.children==='Merge with next section').props.onClick();tree=walk(render(Import,props));
  tree.find(n=>n.type==='button'&&n.props.children==='Merge with next section').props.onClick();tree=walk(render(Import,props));assert.equal(tree.find(n=>n.props.id==='epub-text-7-0').props.value,'A😀\n\nNext\n\nB');
 }finally{globalThis.fetch=oldFetch;globalThis.window=oldWindow;rmSync(target,{force:true})}
});
