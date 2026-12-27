import {test} from 'node:test';
import assert from 'node:assert/strict';
import {build} from 'esbuild';
import {createRequire} from 'node:module';
import {fileURLToPath} from 'node:url';
import {rmSync} from 'node:fs';
test('local HTTP fallback uses random bytes and creates a version 4 UUID',async()=>{
 const target=fileURLToPath(new URL('./.secure-uuid.cjs',import.meta.url));
 try{
  await build({entryPoints:[fileURLToPath(new URL('../src/secureUuid.ts',import.meta.url))],outfile:target,bundle:true,platform:'node',format:'cjs',logLevel:'silent'});
  const {installUuidFallback}=createRequire(import.meta.url)(target);let calls=0;
  const fake={getRandomValues(bytes){calls++;bytes.fill(171);return bytes}};
  installUuidFallback(fake);assert.match(fake.randomUUID(),/^[0-9a-f]{8}-[0-9a-f]{4}-4[0-9a-f]{3}-[89ab][0-9a-f]{3}-[0-9a-f]{12}$/);assert.equal(calls,1);
  const native=()=> 'native';const existing={randomUUID:native,getRandomValues:fake.getRandomValues};installUuidFallback(existing);assert.equal(existing.randomUUID,native);
 }finally{rmSync(target,{force:true})}
});
