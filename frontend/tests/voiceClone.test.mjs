import {test} from 'node:test';
import assert from 'node:assert/strict';
import {build} from 'esbuild';
import {createRequire} from 'node:module';
import {fileURLToPath} from 'node:url';
import {rmSync} from 'node:fs';

test('voice cloning requires a reviewed quote and explicit consent',async()=>{
 const target=fileURLToPath(new URL('./.voice-clone.cjs',import.meta.url)),oldFetch=globalThis.fetch,oldWindow=globalThis.window;
 try{
  await build({stdin:{contents:"export {default as Clone} from './VoiceClone.tsx';export {render,reset} from 'react';",resolveDir:fileURLToPath(new URL('../src',import.meta.url)),loader:'js'},outfile:target,bundle:true,platform:'node',format:'cjs',logLevel:'silent',plugins:[{name:'fake-react',setup(b){
   b.onResolve({filter:/^react$/},()=>({path:'react',namespace:'r'}));b.onResolve({filter:/^react\/jsx-runtime$/},()=>({path:'jsx',namespace:'j'}));
   b.onLoad({filter:/.*/,namespace:'j'},()=>({contents:"export const jsx=(type,props)=>({type,props});export const jsxs=jsx;export const Fragment='fragment';",loader:'js'}));
   b.onLoad({filter:/.*/,namespace:'r'},()=>({contents:"let values=[],i=0;export function reset(){values=[]}export function render(c,p){i=0;return c(p)}export function useState(v){let n=i++;if(!(n in values))values[n]=v;return [values[n],x=>{values[n]=typeof x==='function'?x(values[n]):x}]}export function useRef(v){let n=i++;if(!(n in values))values[n]={current:v};return values[n]}export function useEffect(){}"}));
  }}]});
  const {Clone,render,reset}=createRequire(import.meta.url)(target);let posted=0,refreshed=0;
  const quote={estimate_token:'a'.repeat(64),estimate_micros:250000,monthly_limit_micros:5000000,monthly_reserved_micros:0,revision:2};
  const attempt={token:'00000000-0000-4000-8000-000000000001',character_id:7,status:'completed',voice_id:'voice_123',estimate_micros:250000,reviewed:false};
  globalThis.window={confirm:()=>true};
  globalThis.fetch=async(url,options)=>{if(options?.method==='POST'){posted++;assert.equal(options.body.get('consent'),'true');assert.equal(options.body.get('paid_confirmed'),'true');assert.ok(options.body.get('files'));return {ok:true,json:async()=>attempt}}return {ok:true,json:async()=>url.endsWith('/estimate')?quote:[]}};
  const props={characterId:7,revision:2,paidEnabled:true,onChanged:async()=>{refreshed++}};
  const walk=node=>Array.isArray(node)?node.flatMap(walk):node&&typeof node==='object'&&node.props?[node,...walk(node.props.children)]:[];
  reset();let tree=walk(render(Clone,props));tree.find(n=>n.props.id==='clone-samples-7').props.onChange({currentTarget:{files:[new File(['ID3voice'],'sample.mp3')]}});
  await tree.find(n=>n.type==='button'&&n.props.children==='Review clone estimate').props.onClick();tree=walk(render(Clone,props));
  assert.equal(tree.find(n=>n.type==='button'&&n.props.children==='Confirm and create voice clone').props.disabled,true);assert.equal(posted,0);
  tree.find(n=>n.type==='input'&&n.props.type==='checkbox').props.onChange({target:{checked:true}});tree=walk(render(Clone,props));
  assert.equal(tree.find(n=>n.type==='button'&&n.props.children==='Confirm and create voice clone').props.disabled,false);
  await tree.find(n=>n.type==='button'&&n.props.children==='Confirm and create voice clone').props.onClick();assert.equal(posted,1);assert.equal(refreshed,1);
 }finally{globalThis.fetch=oldFetch;globalThis.window=oldWindow;rmSync(target,{force:true})}
});
