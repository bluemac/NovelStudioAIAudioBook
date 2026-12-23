import {test} from 'node:test';
import assert from 'node:assert/strict';
import {narratorSpeechCount} from '../src/dialogueReview.ts';

test('counts dialogue and thoughts using the narrator voice without interpreting the story',()=>{
 const value=JSON.stringify({scenes:[{segments:[{kind:'dialogue',speaker:' Narrator '},{kind:'narration',speaker:'Narrator'},{kind:'dialogue',speaker:'Mira'},{kind:'thought',speaker:'Narrator'},null]},{segments:[{kind:'dialogue',speaker:'narrator'}]}]});
 assert.equal(narratorSpeechCount(value),3);
 assert.equal(narratorSpeechCount('{'),0);
 assert.equal(narratorSpeechCount(JSON.stringify({scenes:[{segments:null}]})),0);
});
