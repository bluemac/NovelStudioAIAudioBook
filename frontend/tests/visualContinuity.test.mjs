import {test} from 'node:test';
import assert from 'node:assert/strict';
import {suggestVisualContinuity} from '../src/visualContinuity.ts';

test('visual suggestions use only named characters and facts valid in the current chapter',()=>{
 const scenes=[{characters:['Mira'],visual_prompt:'Fantasy scene'},{characters:['Rowan'],visual_prompt:'Rowan: blue cloak'}];
 const facts=[{category:'appearance',subject:'MIRA',content:'silver hair',start_chapter:1,end_chapter:null},
  {category:'injury',subject:'Mira',content:'future scar',start_chapter:4,end_chapter:null},
  {category:'clothing',subject:'Rowan',content:'blue cloak',start_chapter:1,end_chapter:3},
  {category:'relationship',subject:'Mira',content:'secret sibling',start_chapter:1,end_chapter:null}];
 assert.deepEqual(suggestVisualContinuity(scenes,facts,2),[{index:0,text:'MIRA: silver hair'}]);
 assert.deepEqual(suggestVisualContinuity(scenes,facts,4),[{index:0,text:'MIRA: silver hair'},{index:0,text:'Mira: future scar'}]);
 assert.deepEqual(suggestVisualContinuity([{characters:['Rowan'],visual_prompt:'Fantasy'}],facts,4),[]);
});
test('visual suggestions do not exceed the paid prompt limit or guess missing names',()=>{
 const scenes=[{characters:['Mira'],visual_prompt:'x'.repeat(7998)},{characters:[],visual_prompt:'Fantasy'}];
 const facts=[{category:'appearance',subject:'Mira',content:'red hair',start_chapter:1,end_chapter:null}];
 assert.deepEqual(suggestVisualContinuity(scenes,facts,1),[]);
});
test('visual facts are bounded per scene and can be reviewed in later groups',()=>{
 const scene={characters:['Mira'],visual_prompt:'Fantasy'};
 const facts=Array.from({length:12},(_,i)=>({category:'appearance',subject:'Mira',content:`detail ${i}`,start_chapter:1,end_chapter:null}));
 const first=suggestVisualContinuity([scene],facts,1);assert.equal(first.length,10);
 scene.visual_prompt+=first.map(item=>`; ${item.text}`).join('');
 assert.deepEqual(suggestVisualContinuity([scene],facts,1).map(item=>item.text),['Mira: detail 10','Mira: detail 11']);
});
test('a partial word match is not mistaken for an existing complete fact',()=>{
 const facts=[{category:'injury',subject:'Mira',content:'scar',start_chapter:1,end_chapter:null}];
 assert.deepEqual(suggestVisualContinuity([{characters:['Mira'],visual_prompt:'Almira: scarlet cloak'}],facts,1),[{index:0,text:'Mira: scar'}]);
 assert.deepEqual(suggestVisualContinuity([{characters:['Mira'],visual_prompt:'continuity: Mira: scar.'}],facts,1),[]);
});

test('chapter-known aliases resolve visual facts without exposing future or ambiguous identities',()=>{
 const scenes=[{characters:['Wanderer'],visual_prompt:'Fantasy'}];
 const facts=[{category:'appearance',subject:'Mira',content:'silver cloak',start_chapter:1,end_chapter:null}];
 const alias={name:'Mira',alias:'Wanderer',known_from:2,entity_known_from:1};
 assert.deepEqual(suggestVisualContinuity(scenes,facts,1,[alias]),[]);
 assert.deepEqual(suggestVisualContinuity(scenes,facts,2,[alias]),[{index:0,text:'Mira: silver cloak'}]);
 assert.deepEqual(suggestVisualContinuity(scenes,facts,2,[{...alias,entity_known_from:3}]),[]);
 assert.deepEqual(suggestVisualContinuity(scenes,facts,2,[alias,{...alias,name:'Rowan'}]),[]);
 assert.deepEqual(suggestVisualContinuity([{characters:['Mira'],visual_prompt:'Fantasy'}],[{...facts[0],subject:'Wanderer'}],2,[alias]),[{index:0,text:'Wanderer: silver cloak'}]);
 const guide={...alias,alias:'Guide'};
 assert.deepEqual(suggestVisualContinuity([{characters:['Guide'],visual_prompt:'Fantasy'}],[{...facts[0],subject:'Wanderer'}],2,[alias,guide]),[{index:0,text:'Wanderer: silver cloak'}]);
 assert.deepEqual(suggestVisualContinuity([{characters:['Guide'],visual_prompt:'Fantasy'}],[{...facts[0],subject:'Wanderer'}],2,[{...alias,known_from:3},guide]),[]);
});
