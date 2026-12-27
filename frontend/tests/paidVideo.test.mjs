import {test} from 'node:test';
import assert from 'node:assert/strict';
import {addPaidAnimationEstimate,isPaidVideoProvider} from '../src/paidVideo.ts';

test('paid animation allocation is included in the combined episode estimate',()=>{
 const approval={mode:'cinematic',seconds:12,budgetMicros:400000};
 for(const provider of ['runpod_hailuo','runway_kling']){
  const params=new URLSearchParams();addPaidAnimationEstimate(params,provider,approval);
  assert.equal(isPaidVideoProvider(provider),true);
  assert.deepEqual(Object.fromEntries(params),{animation_mode:'cinematic',max_animated_seconds:'12',max_animation_cost_micros:'400000'});
 }
 const local=new URLSearchParams();addPaidAnimationEstimate(local,'local_http',approval);
 assert.equal(local.size,0);assert.equal(isPaidVideoProvider(undefined),false);
});
