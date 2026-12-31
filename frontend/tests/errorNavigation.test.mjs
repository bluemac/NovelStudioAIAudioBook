import {test} from 'node:test';
import assert from 'node:assert/strict';
import {build} from 'esbuild';
import {createRequire} from 'node:module';
import {fileURLToPath} from 'node:url';
import {rmSync} from 'node:fs';

test('errors lead to the appropriate corrective area without initiating work',async()=>{
 const outfile=fileURLToPath(new URL('./.error-navigation-test.cjs',import.meta.url));
 try{
  await build({entryPoints:[fileURLToPath(new URL('../src/errorNavigation.ts',import.meta.url))],outfile,bundle:true,platform:'node',format:'cjs',logLevel:'silent'});
  const {errorTarget}=createRequire(import.meta.url)(outfile);
  assert.deepEqual(errorTarget('Choose and approve an animation allocation before regenerating a scene'),{kind:'animation',label:'Go to animation allocation'});
  assert.equal(errorTarget('Monthly reservation limit is too low').kind,'cost');
  assert.equal(errorTarget('Provider selection is not configured; check backend model, endpoint and voice settings').kind,'settings');
  assert.equal(errorTarget('Save your plan or discard your edits before leaving.').kind,'plan');
  assert.equal(errorTarget('Assign and save a scene illustration before creating an animation candidate').kind,'scene');
  assert.equal(errorTarget('Animation request may be billable. Check its recovery record and provider history').kind,'local');
  assert.equal(errorTarget('An unexpected error occurred').kind,'local');
 }finally{rmSync(outfile,{force:true})}
});

test('clicking the allocation error opens and focuses the planner without starting generation',async()=>{
 const outfile=fileURLToPath(new URL('./.error-navigation-dom-test.cjs',import.meta.url));
 const saved={document:globalThis.document,window:globalThis.window,MutationObserver:globalThis.MutationObserver,HTMLDetailsElement:globalThis.HTMLDetailsElement};
 try{
  await build({entryPoints:[fileURLToPath(new URL('../src/errorNavigation.ts',import.meta.url))],outfile,bundle:true,platform:'node',format:'cjs',logLevel:'silent'});
  let focused=false,scrolled=false,observed=false;const attrs=new Map([['role','alert']]);
  const summary={focus:()=>{focused=true}};
  class FakeDetails {constructor(){this.open=false;this.parentElement=null}scrollIntoView(){scrolled=true}matches(){return false}closest(){return null}querySelector(){return summary}}
  const planner=new FakeDetails();
  const error={textContent:'Choose and approve an animation allocation before regenerating a scene',dataset:{},parentElement:null,
   closest(selector){return selector==='.error,[role="alert"]'?this:null},matches(){return false},
   getAttribute(name){return attrs.get(name)??null},setAttribute(name,value){attrs.set(name,String(value))},removeAttribute(name){attrs.delete(name)}};
  const listeners={};const root={querySelectorAll:()=>[error],addEventListener:(name,fn)=>{listeners[name]=fn},removeEventListener:()=>{}};
  globalThis.HTMLDetailsElement=FakeDetails;
  globalThis.document={querySelector:selector=>selector==='#animation-planner'?planner:null,querySelectorAll:()=>[]};
  globalThis.window={setTimeout,clearTimeout,requestAnimationFrame:fn=>fn()};
  globalThis.MutationObserver=class{constructor(cb){this.cb=cb}observe(){observed=true}disconnect(){}};
  const {installErrorNavigation}=createRequire(import.meta.url)(outfile);
  const cleanup=installErrorNavigation(root);assert.equal(observed,true);assert.equal(error.dataset.errorTarget,'animation');
  listeners.click({target:error});assert.equal(planner.open,true);assert.equal(scrolled,true);assert.equal(focused,true);
  assert.equal(attrs.get('role'),'alert');assert.match(attrs.get('aria-label'),/Press Enter/);
  cleanup();assert.equal(error.dataset.errorGuide,undefined);
 }finally{for(const [key,value] of Object.entries(saved)){if(value===undefined)delete globalThis[key];else globalThis[key]=value}rmSync(outfile,{force:true})}
});
