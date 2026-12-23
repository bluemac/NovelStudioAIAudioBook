import {test} from 'node:test';
import assert from 'node:assert/strict';
import {validPaidImageEstimate} from '../src/paidEstimate.ts';

test('paid estimate must match provider, saved revision and stated arithmetic',()=>{
 const value={provider:'runpod',plan_revision:3,image_count:2,image_unit_micros:50000,estimated_max_micros:100000,monthly_limit_micros:5000000,monthly_reserved_micros:0,estimate_token:'a'.repeat(64)};
 assert.equal(validPaidImageEstimate(value,'runpod',3),true);
 assert.equal(validPaidImageEstimate(value,'openai',3),false);
 assert.equal(validPaidImageEstimate(value,'runpod',4),false);
 assert.equal(validPaidImageEstimate({...value,estimated_max_micros:1},'runpod',3),false);
 assert.equal(validPaidImageEstimate({...value,estimate_token:'bad'},'runpod',3),false);
 assert.equal(validPaidImageEstimate({...value,monthly_limit_micros:null},'runpod',3),false);
});
