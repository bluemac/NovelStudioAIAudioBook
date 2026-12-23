import {test} from 'node:test';
import assert from 'node:assert/strict';
import {build} from 'esbuild';
import {createRequire} from 'node:module';
import {fileURLToPath} from 'node:url';
import {rmSync} from 'node:fs';

test('entity creation followed by a failed link preserves the created entity for recovery',async()=>{
 const target=fileURLToPath(new URL('./.entity-recovery.cjs',import.meta.url)),oldFetch=globalThis.fetch;
 try {
  await build({stdin:{contents:`export {default as Review} from './FactEntityReview.tsx';export {render,runEffects,reset} from 'react';`,resolveDir:fileURLToPath(new URL('../src',import.meta.url)),loader:'js'},outfile:target,bundle:true,platform:'node',format:'cjs',logLevel:'silent',plugins:[{name:'fake-react',setup(build){
   build.onResolve({filter:/^react$/},()=>({path:'react',namespace:'react-test'}));
   build.onResolve({filter:/^react\/jsx-runtime$/},()=>({path:'jsx',namespace:'jsx-test'}));
   build.onLoad({filter:/.*/,namespace:'jsx-test'},()=>({contents:`export const jsx=(type,props)=>({type,props});export const jsxs=jsx;export const Fragment='fragment';`,loader:'js'}));
   build.onLoad({filter:/.*/,namespace:'react-test'},()=>({contents:`let values=[],index=0,effects=[];export function reset(){values=[];index=0;effects=[]}export function render(component,props){index=0;return component(props)}export function runEffects(){effects.splice(0).forEach(fn=>fn())}export function useState(initial){let i=index++;if(!(i in values))values[i]=initial;return [values[i],v=>{values[i]=typeof v==='function'?v(values[i]):v}]}export function useRef(initial){let i=index++;if(!(i in values))values[i]={current:initial};return values[i]}export function useEffect(fn){index++;effects.push(fn)}`,loader:'js'}));
  }}]});
  const {Review,render,runEffects,reset}=createRequire(import.meta.url)(target);
  const entity={id:4,name:'Tower',category:'character',known_from:1};let created=false;const searches=[];
  globalThis.fetch=async(url,options={})=>{
   if(options.method==='POST'&&url.endsWith('/story-entities')){created=true;return {ok:true,status:201,json:async()=>entity}}
   if(options.method==='POST'&&url.endsWith('/entities'))return {ok:false,status:400,json:async()=>({detail:'Link failed'})};
   if(url.includes('/story-entities?')){const search=new URL(url,'http://localhost').searchParams.get('q');searches.push(search);return {ok:true,status:200,json:async()=>created&&search==='Tower'?[entity]:[]}}
   return {ok:true,status:200,json:async()=>[]};
  };
  const props={factId:1,novelId:1,startChapter:1};
  const walk=node=>Array.isArray(node)?node.flatMap(walk):node&&typeof node==='object'&&node.props?[node,...walk(node.props.children)]:[];
  reset();let tree=walk(render(Review,props));tree.find(node=>node.props.id==='entity-search-1').props.onChange({target:{value:'Unrelated'}});tree.find(node=>node.type==='details').props.onToggle({currentTarget:{open:true}});
  render(Review,props);runEffects();await new Promise(resolve=>setImmediate(resolve));
  tree=walk(render(Review,props));tree.find(node=>node.props.id==='entity-name-1').props.onChange({target:{value:'Tower'}});
  tree=walk(render(Review,props));const creating=tree.find(node=>node.type==='button'&&node.props.children==='Create and link entity').props.onClick();
  tree=walk(render(Review,props));assert.equal(tree.find(node=>node.props.id==='entity-name-1').props.disabled,true);
  await creating;
  tree=walk(render(Review,props));
  assert.equal(tree.find(node=>node.props.id==='entity-name-1').props.value,'');
  assert.ok(tree.some(node=>node.props.role==='alert'&&String(node.props.children).includes('entity was created')));
  assert.ok(tree.some(node=>node.type==='button'&&node.props.children==='Link'));
  assert.ok(searches.includes('Unrelated')&&searches.includes('Tower'));
  created=false;
  const originalFetch=globalThis.fetch;
  globalThis.fetch=async(url,options={})=>{
   if(options.method==='POST'&&url.endsWith('/story-entities')){created=true;return {ok:true,status:201,json:async()=>{throw new SyntaxError('unreadable')}}}
   return originalFetch(url,options);
  };
  reset();tree=walk(render(Review,props));tree.find(node=>node.type==='details').props.onToggle({currentTarget:{open:true}});
  render(Review,props);runEffects();await new Promise(resolve=>setImmediate(resolve));
  tree=walk(render(Review,props));tree.find(node=>node.props.id==='entity-name-1').props.onChange({target:{value:'Tower'}});
  tree=walk(render(Review,props));await tree.find(node=>node.type==='button'&&node.props.children==='Create and link entity').props.onClick();
  tree=walk(render(Review,props));
  assert.equal(tree.find(node=>node.props.id==='entity-name-1').props.value,'Tower');
  assert.equal(tree.find(node=>node.type==='button'&&node.props.children==='Create and link entity').props.disabled,true);
  assert.ok(tree.some(node=>node.props.role==='alert'&&String(node.props.children).includes('may have completed')));
  await tree.find(node=>node.type==='button'&&node.props.children==='Refresh entity information').props.onClick();
  tree=walk(render(Review,props));
  assert.ok(tree.some(node=>node.type==='button'&&node.props.children==='Link'));
  assert.equal(tree.find(node=>node.type==='button'&&node.props.children==='Create and link entity').props.disabled,false);
  let linked=false,unlinkUrl='';
  globalThis.fetch=async(url,options={})=>{
   if(options.method==='POST'&&url.endsWith('/entities')){linked=true;return {ok:true,status:201,json:async()=>({...entity,link_id:11})}}
   if(options.method==='DELETE'){unlinkUrl=url;linked=false;return {ok:true,status:204}}
   if(url.endsWith('/story-facts/1/entities'))return {ok:true,status:200,json:async()=>linked?[{...entity,link_id:11}]:[]};
   if(url.includes('/story-entities?'))return {ok:true,status:200,json:async()=>[entity]};
   return {ok:true,status:200,json:async()=>[]};
  };
  await tree.find(node=>node.type==='button'&&node.props.children==='Link').props.onClick();
  tree=walk(render(Review,props));
  await tree.find(node=>node.type==='button'&&node.props.children==='Unlink').props.onClick();
  assert.match(unlinkUrl,/expected_link_id=11/);
 } finally {globalThis.fetch=oldFetch;rmSync(target,{force:true})}
});
