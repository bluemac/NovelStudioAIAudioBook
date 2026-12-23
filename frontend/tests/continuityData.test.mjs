import {test} from 'node:test';
import assert from 'node:assert/strict';
import {validProposals,validEntitySuggestions,validLinkedStoryEntities} from '../src/continuityData.ts';

test('continuity proposal responses must contain valid source spans and review fields',()=>{
 const proposal={id:1,revision:0,status:'pending',accepted_fact_id:null,data:{category:'event',subject:'Tower',content:'Fell',start_chapter:1,end_chapter:null,excerpt:'A tower fell.',source_start:0,source_end:13}};
 assert.equal(validProposals([proposal]),true);
 assert.equal(validProposals([]),true);
 assert.equal(validProposals(null),false);
 assert.equal(validProposals([{...proposal,data:{...proposal.data,source_end:0}}]),false);
 assert.equal(validProposals([{...proposal,data:null}]),false);
 assert.equal(validProposals([{...proposal,accepted_fact_id:'1'}]),false);
 assert.equal(validProposals([{...proposal,revision:undefined}]),false);
});

test('entity suggestions reject malformed IDs, scores and chronology',()=>{
 const entity={id:1,name:'Mira',category:'character',known_from:1,matched:'Mira',match_type:'name',score:.9,ambiguous:false};
 assert.equal(validEntitySuggestions([entity]),true);
 assert.equal(validEntitySuggestions([{...entity,score:NaN}]),false);
 assert.equal(validEntitySuggestions([{...entity,known_from:0}]),false);
 assert.equal(validEntitySuggestions({}),false);
});


test('linked entities require an identity for safe unlinking',()=>{
 const entity={id:1,name:'Mira',category:'character',known_from:1};
 assert.equal(validLinkedStoryEntities([{...entity,link_id:2}]),true);
 assert.equal(validLinkedStoryEntities([entity]),false);
 assert.equal(validLinkedStoryEntities([{...entity,link_id:0}]),false);
});
