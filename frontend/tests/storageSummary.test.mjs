import {test} from 'node:test';
import assert from 'node:assert/strict';
import {validStorageSummary} from '../src/storageSummary.ts';

test('storage measurement requires coherent bounded numeric records',()=>{
 const value={categories:{episodes:{bytes:42,files:2,unreadable:0},cache:{bytes:8,files:1,unreadable:1}},total_bytes:50,note:'Only listed directories'};
 assert.equal(validStorageSummary(value),true);
 assert.equal(validStorageSummary({...value,total_bytes:49}),false);
 assert.equal(validStorageSummary({...value,categories:{episodes:{bytes:-1,files:1,unreadable:0}}}),false);
 assert.equal(validStorageSummary({...value,categories:{episodes:{bytes:NaN,files:1,unreadable:0}}}),false);
 assert.equal(validStorageSummary({...value,categories:{episodes:{bytes:50,files:1}}}),false);
 assert.equal(validStorageSummary({...value,categories:[]}),false);
 assert.equal(validStorageSummary({...value,categories:{}}),false);
 assert.equal(validStorageSummary({...value,note:{}}),false);
});
