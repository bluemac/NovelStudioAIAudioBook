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

test('presence results reject inconsistent and malformed records',async()=>{
 const {validStoragePresence}=await import('../src/storageSummary.ts');
 const value={checked:2,unavailable:1,issues:[{kind:'image',id:1,label:'Missing'}],truncated:false,issues_truncated:false,note:'Presence only'};
 assert.equal(validStoragePresence(value),true);
 assert.equal(validStoragePresence({...value,unavailable:3}),false);
 assert.equal(validStoragePresence({...value,issues_truncated:true}),false);
 assert.equal(validStoragePresence({...value,issues:[{kind:'other',id:1,label:'Missing'}]}),false);
 assert.equal(validStoragePresence({...value,issues:[{kind:'image',id:0,label:'Missing'}]}),false);
 assert.equal(validStoragePresence({...value,issues:[{kind:'image',id:1,label:'x'.repeat(201)}]}),false);
 assert.equal(validStoragePresence({...value,checked:5001}),false);
});
