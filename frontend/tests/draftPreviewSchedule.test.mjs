import {test} from 'node:test';
import assert from 'node:assert/strict';
import {previewEvents} from '../src/draftPreviewSchedule.ts';

test('builds sorted scene-relative cut, sound and music events with bounded volume',()=>{
 const events=previewEvents({visual_cuts:[{offset:2,image_asset_id:5}],sound_cues:[{offset:.5,asset_id:7,volume:4}],music_clips:[{offset:1,asset_id:8,volume:.3,duration:4}]});
 assert.deepEqual(events,[{at:.5,kind:'sound',assetId:7,volume:1},{at:1,kind:'music',assetId:8,volume:.3,duration:4},{at:2,kind:'cut',assetId:5,volume:1}]);
});
test('skips malformed cues, invalid IDs, nonfinite times, and limits track count',()=>{
 const events=previewEvents({visual_cuts:[{offset:-1,image_asset_id:2},{offset:Infinity,image_asset_id:2},{offset:2,image_asset_id:0}],music_clips:[{offset:0,asset_id:2,duration:0}],sound_cues:Array.from({length:20},()=>({offset:0,asset_id:1}))});
 assert.equal(events.length,8);assert.ok(events.every(item=>item.kind==='sound'));
});
test('stopping preview cancels timers, releases audio and cancels speech',async()=>{
 const {stopPreviewResources}=await import('../src/draftPreviewSchedule.ts');
 const events=[];
 const source={pause:()=>events.push('pause'),removeAttribute:name=>events.push(`remove:${name}`),load:()=>events.push('load')};
 stopPreviewResources([1,2],[source],id=>events.push(`timer:${id}`),()=>events.push('speech'));
 assert.deepEqual(events,['timer:1','timer:2','pause','remove:src','load','speech']);
});
