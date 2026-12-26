import {test} from 'node:test';
import assert from 'node:assert/strict';
import {build} from 'esbuild';
import {createRequire} from 'node:module';
import {fileURLToPath} from 'node:url';
import {rmSync} from 'node:fs';

test('batch analysis processes only unplanned chapters in order and stops after a failure',async()=>{
 const target=fileURLToPath(new URL('./.batch-analysis.cjs',import.meta.url)),oldFetch=globalThis.fetch;
 try{
  await build({stdin:{contents:"export {default as Analysis} from './BatchChapterAnalysis.tsx';export {render,reset} from 'react';",resolveDir:fileURLToPath(new URL('../src',import.meta.url)),loader:'js'},outfile:target,bundle:true,platform:'node',format:'cjs',logLevel:'silent',plugins:[{name:'fake-react',setup(b){
   b.onResolve({filter:/^react$/},()=>({path:'react',namespace:'fake-react'}));b.onResolve({filter:/^react\/jsx-runtime$/},()=>({path:'jsx',namespace:'fake-jsx'}));
   b.onLoad({filter:/.*/,namespace:'fake-jsx'},()=>({contents:"export const jsx=(type,props)=>({type,props});export const jsxs=jsx;export const Fragment='fragment';",loader:'js'}));
   b.onLoad({filter:/.*/,namespace:'fake-react'},()=>({contents:"let values=[],i=0;export function reset(){values=[];i=0}export function render(c,p){i=0;return c(p)}export function useState(initial){let n=i++;if(!(n in values))values[n]=typeof initial==='function'?initial():initial;return [values[n],v=>{values[n]=typeof v==='function'?v(values[n]):v}]}export function useRef(initial){let n=i++;if(!(n in values))values[n]={current:initial};return values[n]}export function useEffect(){}",loader:'js'}));
  }}]});
  const {Analysis,render,reset}=createRequire(import.meta.url)(target);
  const walk=node=>Array.isArray(node)?node.flatMap(walk):node&&typeof node==='object'&&node.props?[node,...walk(node.props.children)]:[];
  const chapters=[{id:3,number:3,title:'Third',plan:null,plan_revision:0},{id:2,number:2,title:'Saved',plan:'{}',plan_revision:1},{id:1,number:1,title:'First',plan:null,plan_revision:0},{id:4,number:4,title:'Fourth',plan:null,plan_revision:0}];
  const calls=[];let refreshes=0;
  const props={chapters,provider:'mock',disabled:false,onRefresh:async()=>{refreshes++}};
  globalThis.fetch=async url=>{calls.push(String(url));if(calls.length===2)throw new TypeError('offline');const id=Number(String(url).match(/chapters\/(\d+)/)[1]);return {ok:true,json:async()=>({scenes:[{chapter_id:id}]})}};
  reset();let tree=walk(render(Analysis,props));await tree.find(n=>n.type==='button'&&n.props.children.join?.('')==='Analyze 3 unplanned chapters').props.onClick();
  assert.equal(calls.length,2);assert.match(calls[0],/chapters\/1\/analyze/);assert.match(calls[1],/chapters\/3\/analyze/);
  assert.match(calls[0],/expected_revision=0/);assert.match(calls[0],/only_if_unplanned=true/);assert.equal(refreshes,1);
  tree=walk(render(Analysis,props));assert.ok(tree.some(n=>n.props.role==='status'&&String(n.props.children).includes('may have completed')));
  assert.ok(tree.some(n=>n.type==='button'&&n.props.children.join?.('')==='Analyze 2 unplanned chapters'));
  reset();tree=walk(render(Analysis,{...props,provider:'openai'}));assert.equal(tree.find(n=>n.type==='button').props.disabled,true);
  assert.ok(tree.some(n=>n.type==='p'&&String(n.props.children).includes('Paid Directors require individual')));
  // Stopping does not interrupt the current request or submit the next one.
  reset();let release;calls.length=0;
  globalThis.fetch=async url=>{calls.push(String(url));return new Promise(resolve=>{release=()=>resolve({ok:true,json:async()=>({scenes:[{chapter_id:1}]})})})};
  tree=walk(render(Analysis,props));const operation=tree.find(n=>n.type==='button'&&n.props.children.join?.('')==='Analyze 3 unplanned chapters').props.onClick();
  tree=walk(render(Analysis,props));tree.find(n=>n.type==='button'&&n.props.children==='Stop after current chapter').props.onClick();release();await operation;
  tree=walk(render(Analysis,props));assert.equal(calls.length,1);assert.ok(tree.some(n=>n.props.role==='status'&&String(n.props.children).includes('stopped before the next chapter')));
  // A failed refresh blocks another run until the chapter list is refreshed.
  reset();let canRefresh=false;calls.length=0;
  globalThis.fetch=async url=>{calls.push(String(url));const id=Number(String(url).match(/chapters\/(\d+)/)[1]);return {ok:true,json:async()=>({scenes:[{chapter_id:id}]})}};
  const refreshProps={...props,onRefresh:async()=>{if(!canRefresh)throw new Error('offline')}};
  tree=walk(render(Analysis,refreshProps));await tree.find(n=>n.type==='button'&&n.props.children.join?.('')==='Analyze 3 unplanned chapters').props.onClick();
  tree=walk(render(Analysis,refreshProps));assert.ok(tree.some(n=>n.type==='button'&&n.props.children==='Refresh chapters before continuing'));
  canRefresh=true;await tree.find(n=>n.type==='button'&&n.props.children==='Refresh chapters before continuing').props.onClick();
  tree=walk(render(Analysis,refreshProps));assert.equal(tree.some(n=>n.type==='button'&&n.props.children==='Refresh chapters before continuing'),false);
 }finally{globalThis.fetch=oldFetch;rmSync(target,{force:true})}
});
