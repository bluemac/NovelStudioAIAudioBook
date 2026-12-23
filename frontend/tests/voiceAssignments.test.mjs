import {test} from 'node:test';
import assert from 'node:assert/strict';
import {sharedVoiceNames,sharesNarratorVoice} from '../src/voiceAssignments.ts';

test('shared voice warnings compare saved voice and effective provider',()=>{
 const mira={id:1,name:'Mira',voice_id:'en-us',voice_provider:null};
 const cast=[mira,{id:2,name:'Kora',voice_id:'en-us',voice_provider:'system'},
  {id:3,name:'Ash',voice_id:'en-us',voice_provider:'piper'},
  {id:4,name:'Vale',voice_id:'en-sc',voice_provider:'system'}];
 assert.deepEqual(sharedVoiceNames(mira,cast,'system'),['Kora']);
 assert.deepEqual(sharedVoiceNames(mira,cast,undefined),[]);
 assert.deepEqual(sharedVoiceNames(cast[2],cast,'system'),[]);
 assert.equal(sharesNarratorVoice(mira,'system'),true);
 assert.equal(sharesNarratorVoice(cast[2],'system'),false);
 assert.equal(sharesNarratorVoice(mira,undefined),false);
});
