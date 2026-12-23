import {test} from 'node:test';
import assert from 'node:assert/strict';
import {timelineIssues} from '../src/timelineValidation.ts';

const scene=()=>({segments:[{text:'Run!',speaker:'Mira'}],visual_cuts:[],music_clips:[],sound_cues:[]});
test('valid overlapping music remains allowed',()=>{
  const s=scene();s.music_clips=[{offset:0,duration:2,fade_in:.5,fade_out:.5},{offset:1,duration:3,fade_in:0,fade_out:0}];
  assert.deepEqual(timelineIssues({scenes:[s]}),[]);
});
test('parallax masks require a still opening image and no visual cuts',()=>{
  const s=scene();s.parallax_mask_asset_id=2;
  assert.match(timelineIssues({scenes:[s]}).join(' '),/parallax mask requires/);
  s.image_asset_id=1;assert.deepEqual(timelineIssues({scenes:[s]}),[]);
  s.visual_cuts=[{offset:1,image_asset_id:1}];
  assert.match(timelineIssues({scenes:[s]}).join(' '),/no visual cuts/);
});
test('flags unordered cuts and starts at the target boundary',()=>{
  const s=scene();s.target_duration=2;s.visual_cuts=[{offset:1},{offset:1}];s.sound_cues=[{offset:2}];
  assert.match(timelineIssues({scenes:[s]}).join(' '),/strictly increasing/);
  assert.match(timelineIssues({scenes:[s]}).join(' '),/sound cue starts outside/);
});
test('flags impossible music fades and target speech starts',()=>{
  const s=scene();s.target_duration=1;s.segments[0].start_offset=1;s.music_clips=[{offset:0,duration:1,fade_in:.6,fade_out:.6}];
  assert.match(timelineIssues({scenes:[s]}).join(' '),/fades cannot exceed/);
  assert.match(timelineIssues({scenes:[s]}).join(' '),/speech starts outside/);
});
test('does not infer measured speech duration from estimates',()=>{
  const s=scene();s.estimated_duration=.1;s.segments[0].start_offset=30;
  assert.deepEqual(timelineIssues({scenes:[s]}),[]);
});

test('rejects incompatible scene crossfades and invalid sound gain',()=>{
  const a=scene(),b=scene();a.overlap_to_next=.5;a.visual_crossfade_to_next=.5;a.sound_gain=3;
  const issues=timelineIssues({scenes:[a,b]}).join(' ');
  assert.match(issues,/cannot be combined/);assert.match(issues,/sound track gain/);
});


test('reports invalid editable numeric values before attempting a save',()=>{
 const s=scene();s.visual_crossfade_to_next=.01;s.animation_priority=2.5;
 s.segments[0].volume=3;s.segments[0].pause_after=-1;s.segments[0].start_offset=-1;
 s.sound_cues=[{offset:-1,volume:2,fade_in:31}];
 s.music_clips=[{offset:0,duration:10,volume:2,fade_out:31}];
 const issues=timelineIssues({scenes:[s]}).join(' ');
 for(const text of ['visual crossfade','animation priority','speech gain','speech pause','speech start','sound cue start','sound cue gain','sound cue fades','music gain','music fades'])assert.match(issues,new RegExp(text));
});

test('legacy missing numeric fields use schema defaults while explicit nulls are rejected',()=>{
 const s=scene();s.segments[0].volume=null;s.sound_gain=null;s.overlap_to_next=null;
 const issues=timelineIssues({scenes:[s]}).join(' ');
 assert.match(issues,/speech gain/);assert.match(issues,/sound track gain/);assert.match(issues,/scene overlap/);
});


test('malformed advanced JSON returns actionable issues without throwing',()=>{
 assert.match(timelineIssues({scenes:null}).join(' '),/1 and 100 scenes/);
 assert.match(timelineIssues({scenes:[null]}).join(' '),/speech segment/);
 const s=scene();s.segments=[];assert.match(timelineIssues({scenes:[s]}).join(' '),/speech segment/);
 s.segments=[{text:'x',speaker:'y'}];s.sound_cues=[null];assert.match(timelineIssues({scenes:[s]}).join(' '),/sound cues/);
 s.sound_cues=[];s.music_clips=Array.from({length:9},()=>({}));assert.match(timelineIssues({scenes:[s]}).join(' '),/music clips/);
});


test('plan segment limit is checked across scenes before saving',()=>{
 const first=scene(),second=scene();
 first.segments=Array.from({length:2500},()=>({text:'a',speaker:'Narrator'}));
 second.segments=Array.from({length:2500},()=>({text:'b',speaker:'Narrator'}));
 assert.deepEqual(timelineIssues({scenes:[first,second]}),[]);
 second.segments.push({text:'c',speaker:'Narrator'});
 assert.match(timelineIssues({scenes:[first,second]}).join(' '),/too many speech and narration segments/);
});
