import {test} from 'node:test';
import assert from 'node:assert/strict';
import {build} from 'esbuild';
import {createRequire} from 'node:module';
import {fileURLToPath} from 'node:url';
import {rmSync} from 'node:fs';

test('chapter corrections preserve drafts on conflict and reload saved state explicitly',async()=>{
 const target=fileURLToPath(new URL('./.chapter-source-editor.cjs',import.meta.url)),oldFetch=globalThis.fetch;
 try{
  await build({stdin:{contents:"export {default as Editor} from './ChapterSourceEditor.tsx';export {render,reset} from 'react';",resolveDir:fileURLToPath(new URL('../src',import.meta.url)),loader:'js'},outfile:target,bundle:true,platform:'node',format:'cjs',logLevel:'silent',plugins:[{name:'fake-react',setup(b){
   b.onResolve({filter:/^react$/},()=>({path:'react',namespace:'fake-react'}));b.onResolve({filter:/^react\/jsx-runtime$/},()=>({path:'jsx',namespace:'fake-jsx'}));
   b.onLoad({filter:/.*/,namespace:'fake-jsx'},()=>({contents:"export const jsx=(type,props)=>({type,props});export const jsxs=jsx;export const Fragment='fragment';",loader:'js'}));
   b.onLoad({filter:/.*/,namespace:'fake-react'},()=>({contents:"let values=[],i=0;export function reset(){values=[];i=0}export function render(c,p){i=0;return c(p)}export function useState(initial){let n=i++;if(!(n in values))values[n]=typeof initial==='function'?initial():initial;return [values[n],v=>{values[n]=typeof v==='function'?v(values[n]):v}]}export function useRef(v){let n=i++;if(!(n in values))values[n]={current:v};return values[n]}",loader:'js'}));
  }}]});
  const {Editor,render,reset}=createRequire(import.meta.url)(target);
  const walk=node=>Array.isArray(node)?node.flatMap(walk):node&&typeof node==='object'&&node.props?[node,...walk(node.props.children)]:[];
  const chapter={id:1,novel_id:7,number:1,title:'Draft',text:'Old source.',status:'imported',plan:null,plan_revision:0};
  let changed=[],updated=[],sent;
  const props={chapter,disabled:false,onDirtyChange:value=>changed.push(value),onUpdated:async value=>updated.push(value)};
  reset();let tree=walk(render(Editor,props));tree.find(node=>node.props.id==='source-text-1').props.onChange({target:{value:'Corrected source.'}});
  tree=walk(render(Editor,props));assert.equal(changed.at(-1),true);
  globalThis.fetch=async(_url,options)=>{sent=JSON.parse(options.body);return {ok:true,json:async()=>({...chapter,...sent,plan_revision:1})}};
  await tree.find(node=>node.type==='button'&&node.props.children==='Save chapter source').props.onClick();
  assert.deepEqual(sent,{title:'Draft',text:'Corrected source.',expected_revision:0});assert.equal(updated.at(-1).plan_revision,1);assert.equal(changed.at(-1),false);
  tree=walk(render(Editor,props));tree.find(node=>node.props.id==='source-text-1').props.onChange({target:{value:'Unsaved draft.'}});
  globalThis.fetch=async(_url,options)=>options?.method==='PUT'?{ok:false,status:409,json:async()=>({detail:'changed'})}:{ok:true,json:async()=>({...chapter,text:'Other source.',plan_revision:2})};
  tree=walk(render(Editor,props));await tree.find(node=>node.type==='button'&&node.props.children==='Save chapter source').props.onClick();
  tree=walk(render(Editor,props));assert.equal(tree.find(node=>node.props.id==='source-text-1').props.value,'Unsaved draft.');assert.equal(tree.find(node=>node.props.id==='source-text-1').props.disabled,true);
  await tree.find(node=>node.type==='button'&&node.props.children==='Discard draft and reload saved chapter').props.onClick();
  tree=walk(render(Editor,props));assert.equal(tree.find(node=>node.props.id==='source-text-1').props.value,'Other source.');assert.equal(changed.at(-1),false);
  tree.find(node=>node.props.id==='source-text-1').props.onChange({target:{value:'  '}});tree=walk(render(Editor,props));
  assert.equal(tree.find(node=>node.type==='button'&&node.props.children==='Save chapter source').props.disabled,true);
  tree.find(node=>node.props.id==='source-text-1').props.onChange({target:{value:'Pending correction.'}});let calls=0;
  globalThis.fetch=async()=>{calls++;throw new TypeError('connection lost')};tree=walk(render(Editor,props));
  await tree.find(node=>node.type==='button'&&node.props.children==='Save chapter source').props.onClick();
  tree=walk(render(Editor,props));assert.equal(calls,1);assert.equal(tree.find(node=>node.props.id==='source-text-1').props.value,'Pending correction.');
  assert.equal(tree.find(node=>node.type==='button'&&node.props.children==='Save chapter source').props.disabled,true);
  assert.ok(tree.some(node=>node.props.role==='status'&&String(node.props.children).includes('may have saved')));
 }finally{globalThis.fetch=oldFetch;rmSync(target,{force:true})}
});
