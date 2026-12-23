import {test} from 'node:test';
import assert from 'node:assert/strict';
import {build} from 'esbuild';
import {createRequire} from 'node:module';
import {fileURLToPath} from 'node:url';
import {rmSync} from 'node:fs';

test('profile loading blocks edits and alias creation preserves drafts',async()=>{
 const target=fileURLToPath(new URL('./.profile-race-test.cjs',import.meta.url));
 const oldFetch=globalThis.fetch;
 try{
  await build({stdin:{contents:`export {default as Profile} from './CharacterProfile.tsx';export {render,reset,runEffects} from 'react';`,resolveDir:fileURLToPath(new URL('../src',import.meta.url)),loader:'js'},outfile:target,bundle:true,platform:'node',format:'cjs',logLevel:'silent',plugins:[{name:'fake-react',setup(build){
   build.onResolve({filter:/^react$/},()=>({path:'react',namespace:'fake-react'}));
   build.onResolve({filter:/^react\/jsx-runtime$/},()=>({path:'jsx',namespace:'fake-jsx'}));
   build.onLoad({filter:/.*/,namespace:'fake-jsx'},()=>({contents:`export const jsx=(type,props)=>({type,props});export const jsxs=jsx;`,loader:'js'}));
   build.onLoad({filter:/.*/,namespace:'fake-react'},()=>({contents:`let values=[],index=0,effects=[];export function reset(){values=[];index=0;effects=[]}export function render(component,props){index=0;return component(props)}export function runEffects(){effects.splice(0).forEach(fn=>fn())}export function useState(initial){let i=index++;if(!(i in values))values[i]=initial;return [values[i],v=>{values[i]=typeof v==='function'?v(values[i]):v}]}export function useRef(value){let i=index++;if(!(i in values))values[i]={current:value};return values[i]}export function useEffect(fn){let i=index++;if(!(i in values)){values[i]=true;effects.push(fn)}}`,loader:'js'}));
  }}]});
  const {Profile,render,reset,runEffects}=createRequire(import.meta.url)(target);
  let resolveFirst,reads=0,submitted;
  globalThis.fetch=async (_url,options)=>{
   if(options?.method==='POST')return {ok:true,status:200,json:async()=>({id:3,name:'Alias',known_from:1,revision:0})};
   if(options?.method==='PUT'){submitted=JSON.parse(options.body);return {ok:false,status:409,json:async()=>({detail:'Profile changed'})};}
   if(options?.method==='PATCH')return {ok:false,status:409,json:async()=>({detail:'Alias changed'})};
   reads++;
   if(reads===1)return new Promise(resolve=>{resolveFirst=resolve});
   return {ok:true,status:200,json:async()=>({profile:{appearance:'server value'},revision:1,aliases:[{id:3,name:'Alias',known_from:1}]})};
  };
  const walk=node=>Array.isArray(node)?node.flatMap(walk):node&&typeof node==='object'&&node.props?[node,...walk(node.props.children)]:[];
  const props={characterId:7};reset();let tree=walk(render(Profile,props));runEffects();
  assert.equal(tree.find(item=>item.props.id==='appearance-7').props.disabled,true);
  resolveFirst({ok:true,status:200,json:async()=>({profile:{appearance:'original'},revision:1,aliases:[]})});
  await new Promise(resolve=>setImmediate(resolve));tree=walk(render(Profile,props));
  assert.equal(tree.find(item=>item.props.id==='appearance-7').props.disabled,false);
  tree.find(item=>item.props.id==='appearance-7').props.onChange({target:{value:'unsaved draft'}});
  tree=walk(render(Profile,props));tree.find(item=>item.props.id==='relationships-7').props.onChange({target:{value:'Sibling of Rowan'}});
  tree=walk(render(Profile,props));tree.find(item=>item.props.id==='alias-7').props.onChange({target:{value:'Alias'}});
  tree=walk(render(Profile,props));tree.find(item=>item.props.id==='alias-chapter-7').props.onChange({target:{value:'',validity:{badInput:true}}});
  tree=walk(render(Profile,props));assert.equal(tree.find(item=>item.type==='button'&&item.props.children==='Add alias').props.disabled,true);
  tree.find(item=>item.props.id==='alias-chapter-7').props.onChange({target:{value:'1.5',validity:{badInput:false}}});
  tree=walk(render(Profile,props));assert.equal(tree.find(item=>item.type==='button'&&item.props.children==='Add alias').props.disabled,true);
  tree.find(item=>item.props.id==='alias-chapter-7').props.onChange({target:{value:'',validity:{badInput:false}}});
  tree=walk(render(Profile,props));await tree.find(item=>item.type==='button'&&item.props.children==='Add alias').props.onClick();
  tree=walk(render(Profile,props));
  assert.equal(tree.find(item=>item.props.id==='appearance-7').props.value,'unsaved draft');
  assert.ok(tree.some(item=>item.props.id==='alias-known-3'));
  assert.equal(reads,1);
  tree.find(item=>item.props.id==='alias-known-3').props.onChange({target:{value:'',validity:{badInput:true}}});
  tree=walk(render(Profile,props));assert.equal(tree.find(item=>item.type==='button'&&item.props.children==='Save chapter').props.disabled,true);
  tree.find(item=>item.props.id==='alias-known-3').props.onChange({target:{value:'0',validity:{badInput:false}}});
  tree=walk(render(Profile,props));assert.equal(tree.find(item=>item.type==='button'&&item.props.children==='Save chapter').props.disabled,true);
  tree.find(item=>item.props.id==='alias-known-3').props.onChange({target:{value:'4'}});
  tree=walk(render(Profile,props));await tree.find(item=>item.type==='button'&&item.props.children==='Save chapter').props.onClick();
  tree=walk(render(Profile,props));
  assert.equal(tree.find(item=>item.props.id==='alias-known-3').props.value,4);
  assert.equal(tree.find(item=>item.type==='button'&&item.props.children==='Save chapter').props.disabled,true);
  assert.ok(tree.some(item=>item.type==='button'&&item.props.children==='Discard alias drafts and reload'));
  await tree.find(item=>item.type==='button'&&item.props.children==='Save profile').props.onClick();
  tree=walk(render(Profile,props));
  assert.equal(tree.find(item=>item.props.id==='appearance-7').props.value,'unsaved draft');
  assert.equal(tree.find(item=>item.props.id==='relationships-7').props.value,'Sibling of Rowan');
  assert.equal(submitted.relationships,'Sibling of Rowan');
  assert.equal(tree.find(item=>item.type==='button'&&item.props.children==='Save profile').props.disabled,true);
  assert.ok(tree.some(item=>item.type==='button'&&item.props.children==='Discard profile and alias drafts and reload'));
  globalThis.fetch=async (_url,options)=>options?.method==='PUT'
    ? {ok:true,status:200,json:async()=>({})}
    : {ok:true,status:200,json:async()=>({profile:{appearance:'server'},revision:2,aliases:[]})};
  reset();render(Profile,props);runEffects();await new Promise(resolve=>setImmediate(resolve));
  tree=walk(render(Profile,props));tree.find(item=>item.props.id==='appearance-7').props.onChange({target:{value:'my draft'}});
  tree=walk(render(Profile,props));await tree.find(item=>item.type==='button'&&item.props.children==='Save profile').props.onClick();
  tree=walk(render(Profile,props));assert.equal(tree.find(item=>item.props.id==='appearance-7').props.value,'my draft');
  assert.equal(tree.find(item=>item.type==='button'&&item.props.children==='Save profile').props.disabled,true);
  assert.ok(tree.some(item=>item.props.role==='alert'));
  globalThis.fetch=async()=>({ok:true,status:200,json:async()=>({profile:{appearance:'missing revision'},aliases:[]})});
  reset();render(Profile,props);runEffects();await new Promise(resolve=>setImmediate(resolve));
  tree=walk(render(Profile,props));assert.equal(tree.find(item=>item.props.id==='appearance-7').props.disabled,true);
  assert.ok(tree.some(item=>item.type==='button'&&item.props.children==='Retry loading profile'));
  globalThis.fetch=async()=>({ok:true,status:200,json:async()=>({profile:{appearance:{bad:true}},revision:1,aliases:[]})});
  reset();render(Profile,props);runEffects();await new Promise(resolve=>setImmediate(resolve));
  tree=walk(render(Profile,props));assert.equal(tree.find(item=>item.props.id==='appearance-7').props.disabled,true);
 }finally{globalThis.fetch=oldFetch;rmSync(target,{force:true})}
});
