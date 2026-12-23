import {test} from 'node:test';
import assert from 'node:assert/strict';
import {validRecurringSeries} from '../src/recurringData.ts';

test('recurring schedule responses must contain displayable series and occurrences',()=>{
 const series={id:1,revision:1,template_job_id:2,interval_hours:24,max_occurrences:3,status:'active',occurrences:[{number:1,job_id:2,status:'scheduled'}]};
 assert.equal(validRecurringSeries([series]),true);
 assert.equal(validRecurringSeries([]),true);
 assert.equal(validRecurringSeries({}),false);
 assert.equal(validRecurringSeries([{...series,occurrences:null}]),false);
 assert.equal(validRecurringSeries([{...series,id:Number.MAX_SAFE_INTEGER+1}]),false);
 assert.equal(validRecurringSeries([{...series,occurrences:[{number:1,job_id:2}]}]),false);
});
