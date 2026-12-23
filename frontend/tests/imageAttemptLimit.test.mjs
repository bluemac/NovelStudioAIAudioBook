import {test} from 'node:test';
import assert from 'node:assert/strict';
import {validImageAttemptLimit} from '../src/numericInput.ts';

test('image attempt approval requires an explicit bounded whole number',()=>{
 for(const invalid of ['', ' ', '-1','1001','1.5','1e999','abc'])assert.equal(validImageAttemptLimit(invalid),false,invalid);
 for(const valid of ['0','1','20','1000'])assert.equal(validImageAttemptLimit(valid),true,valid);
});
