import {test} from 'node:test';
import assert from 'node:assert/strict';
import {validPaidImageEstimate,validPaidEpisodeEstimate} from '../src/paidEstimate.ts';

test('paid estimate must match provider, saved revision and stated arithmetic',()=>{
 const value={provider:'runpod',plan_revision:3,image_count:2,image_unit_micros:50000,estimated_max_micros:100000,monthly_limit_micros:5000000,monthly_reserved_micros:0,estimate_token:'a'.repeat(64)};
 assert.equal(validPaidImageEstimate(value,'runpod',3),true);
 assert.equal(validPaidImageEstimate(value,'openai',3),false);
 assert.equal(validPaidImageEstimate(value,'runpod',4),false);
 assert.equal(validPaidImageEstimate({...value,estimated_max_micros:1},'runpod',3),false);
 assert.equal(validPaidImageEstimate({...value,estimate_token:'bad'},'runpod',3),false);
 assert.equal(validPaidImageEstimate({...value,monthly_limit_micros:null},'runpod',3),false);
});

test('episode approval requires internally consistent paid voice and image totals',()=>{
 const value={provider:'mock',plan_revision:3,image_count:2,image_unit_micros:0,estimated_max_micros:0,voice_segment_count:2,voice_estimated_micros:300,video_estimated_micros:200,estimated_paid_total_micros:500,paid_required:true,monthly_limit_micros:5000000,monthly_reserved_micros:0,estimate_token:'b'.repeat(64)};
 assert.equal(validPaidEpisodeEstimate(value,'mock',3),true);
 assert.equal(validPaidEpisodeEstimate({...value,estimated_paid_total_micros:0},'mock',3),false);
 assert.equal(validPaidEpisodeEstimate({...value,monthly_limit_micros:null},'mock',3),false);
 assert.equal(validPaidEpisodeEstimate({...value,paid_required:false,monthly_limit_micros:null,voice_segment_count:0,voice_estimated_micros:0,video_estimated_micros:0,estimated_paid_total_micros:0},'mock',3),true);
});
