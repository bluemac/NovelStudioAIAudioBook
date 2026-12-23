import {test} from 'node:test';
import assert from 'node:assert/strict';
import {locateSelection} from '../src/timelineGraphState.ts';
test('selection follows durable IDs after reorder and fails closed after removal',()=>{
 const a={timeline_id:'a',segments:[{id:'a1'},{id:'a2'}]},b={timeline_id:'b',segments:[{id:'b1'}]};
 const selected={sceneId:'a',track:'segments',itemId:'a2'};
 assert.deepEqual(locateSelection([a,b],selected),{sceneIndex:0,itemIndex:1});
 assert.deepEqual(locateSelection([b,{...a,segments:[a.segments[1],a.segments[0]]}],selected),{sceneIndex:1,itemIndex:0});
 assert.deepEqual(locateSelection([b,{...a,segments:[a.segments[0]]}],selected),{sceneIndex:1,itemIndex:-1});
});

test('drag offsets are bounded, rounded, and visual cuts remain positive',async()=>{
 const {dropOffset}=await import('../src/timelineGraphState.ts');
 assert.equal(dropOffset(50,0,100,10,'segments'),5);
 assert.equal(dropOffset(-10,0,100,10,'sound_cues'),0);
 assert.equal(dropOffset(110,0,100,10,'music_clips'),10);
 assert.equal(dropOffset(0,0,100,10,'visual_cuts'),0.1);
 assert.equal(dropOffset(50,0,0,10,'segments'),null);
 assert.equal(dropOffset(NaN,0,100,10,'segments'),null);
});
