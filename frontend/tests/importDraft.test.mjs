import {test} from 'node:test';
import assert from 'node:assert/strict';
import {build} from 'esbuild';
import {createRequire} from 'node:module';
import {fileURLToPath} from 'node:url';
import {rmSync} from 'node:fs';

test('import draft preserves edits but requires selection and novel review on restore',async()=>{
 const target=fileURLToPath(new URL('./.import-draft.cjs',import.meta.url));
 try{
  await build({entryPoints:[fileURLToPath(new URL('../src/importDraft.ts',import.meta.url))],outfile:target,bundle:true,platform:'node',format:'cjs',logLevel:'silent'});
  const {encodeImportDraft,decodeImportDraft}=createRequire(import.meta.url)(target);
  const sections=[{sourceIndex:0,title:'Dawn',text:'First part.',selected:true},{sourceIndex:1,title:'Dawn continued',text:'Second part.',selected:true,joinFrom:0,joinBefore:''}];
  const raw=encodeImportDraft(7,sections,[2,7]),restored=decodeImportDraft(7,raw);
  assert.deepEqual(restored.sections,sections.map(section=>({...section,selected:false})));assert.deepEqual(restored.skippedPages,[2,7]);
  assert.throws(()=>decodeImportDraft(8,raw),/different novel/);
  assert.throws(()=>decodeImportDraft(7,'not json'),/JSON/);
  assert.throws(()=>decodeImportDraft(7,JSON.stringify({version:1,novelId:7,sections:[sections[0],sections[0]]})),/invalid section/);
  const missing=decodeImportDraft(7,JSON.stringify({version:1,novelId:7,sections:[sections[1]]}));
  assert.equal(missing.sections[0].joinFrom,undefined);assert.equal(missing.sections[0].selected,false);
  assert.throws(()=>decodeImportDraft(7,JSON.stringify({version:1,novelId:7,sections:[sections[0]],skippedPages:[2,2]})),/page information/);
 }finally{rmSync(target,{force:true})}
});
