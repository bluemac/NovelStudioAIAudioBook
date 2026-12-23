import {test} from 'node:test';
import assert from 'node:assert/strict';
import {narratorDialogueCount} from '../src/dialogueReview.ts';

test('counts only dialogue using the narrator voice without interpreting the story',()=>{
 const value=JSON.stringify({scenes:[{segments:[{kind:'dialogue',speaker:' Narrator '},{kind:'narration',speaker:'Narrator'},{kind:'dialogue',speaker:'Mira'},null]},{segments:[{kind:'dialogue',speaker:'narrator'}]}]});
 assert.equal(narratorDialogueCount(value),2);
 assert.equal(narratorDialogueCount('{'),0);
 assert.equal(narratorDialogueCount(JSON.stringify({scenes:[{segments:null}]})),0);
});
