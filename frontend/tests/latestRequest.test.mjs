import {test} from 'node:test';
import assert from 'node:assert/strict';
import {build} from 'esbuild';
import {createRequire} from 'node:module';
import {fileURLToPath} from 'node:url';
import {rmSync} from 'node:fs';

test('only the newest reference refresh may publish, including after cleanup', async () => {
  const target=fileURLToPath(new URL('./.latest-request-test.cjs',import.meta.url));
  try {
    await build({entryPoints:[fileURLToPath(new URL('../src/latestRequest.ts',import.meta.url))],outfile:target,bundle:true,platform:'node',format:'cjs',logLevel:'silent'});
    const {LatestRequest}=createRequire(import.meta.url)(target);
    const guard=new LatestRequest();
    let resolveOld,resolveNew,shown='';
    const oldResponse=new Promise(resolve=>{resolveOld=resolve});
    const newResponse=new Promise(resolve=>{resolveNew=resolve});
    async function refresh(response){const token=guard.start();const value=await response;if(guard.isCurrent(token))shown=value}
    const old=refresh(oldResponse), current=refresh(newResponse);
    resolveNew('new'); await current;
    resolveOld('old'); await old;
    assert.equal(shown,'new');
    const pending=guard.start();
    guard.invalidate();
    assert.equal(guard.isCurrent(pending),false);
    assert.equal(guard.isCurrent(guard.start()),true);
  } finally {rmSync(target,{force:true})}
});
