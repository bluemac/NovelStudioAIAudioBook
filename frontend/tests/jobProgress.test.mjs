import {test} from 'node:test';
import assert from 'node:assert/strict';
import {validJobProgress,mergeActiveJobProgress} from '../src/jobProgress.ts';
test('socket updates must match the job and carry bounded actual progress',()=>{
 const valid={id:4,chapter_id:2,status:'running',stage:'Rendering',progress:30,error:null};
 assert.equal(validJobProgress(valid,4,2),true);
 for(const item of [{...valid,id:5},{...valid,chapter_id:3},{...valid,status:'unknown'},{...valid,progress:101},{...valid,progress:NaN},{...valid,stage:null},{...valid,error:{}},{error:'Job not found'}])assert.equal(validJobProgress(item,4,2),false);
 assert.equal(validJobProgress({...valid,status:'completed',progress:100},4,2),true);
});

test('late socket updates cannot revert a terminal job',()=>{
 const current={id:4,chapter_id:2,status:'completed',stage:'Complete',progress:100,error:null};
 const stale={...current,status:'running',stage:'Rendering',progress:40};
 assert.deepEqual(mergeActiveJobProgress([current],stale),[current]);
 assert.deepEqual(mergeActiveJobProgress([stale],current),[current]);
});
