import {test} from 'node:test';
import assert from 'node:assert/strict';
import {validCostEstimate} from '../src/costEstimateData.ts';

test('planning estimate validates categories, revision and subtotal before display',()=>{
 const categories=Object.fromEntries(['language_model','voice','image','video','sound'].map(name=>[name,{estimated_micros:null,status:'not estimated',quantity:null}]));
 const value={plan_revision:3,monthly_reserved_micros:0,category_estimates:categories,total_estimate_complete:false,partial_planning_total_micros:0,note:'Planning only'};
 assert.equal(validCostEstimate(value,3),true);
 assert.equal(validCostEstimate(value,4),false);
 assert.equal(validCostEstimate({...value,total_estimate_complete:true},3),false);
 assert.equal(validCostEstimate({...value,partial_planning_total_micros:1},3),false);
 assert.equal(validCostEstimate({...value,category_estimates:{...categories,image:{estimated_micros:Infinity,status:'estimated',quantity:1}}},3),false);
 const {sound,...missing}=categories;assert.equal(validCostEstimate({...value,category_estimates:missing},3),false);
 const priced=Object.fromEntries(Object.keys(categories).map(name=>[name,{estimated_micros:2,status:'estimated',quantity:1}]));
 assert.equal(validCostEstimate({...value,category_estimates:priced,total_estimate_complete:true,partial_planning_total_micros:10},3),true);
});
