import {test} from 'node:test';
import assert from 'node:assert/strict';
import {validChapterRange} from '../src/numericInput.ts';

test('chapter ranges require a valid start and optional non-earlier end',()=>{
 for(const [start,end] of [['',''],['0',''],['1.2',''],['2147483648',''],['5','4'],['1','1e999']])assert.equal(validChapterRange(start,end),false,`${start}/${end}`);
 for(const [start,end] of [['1',''],['1','1'],['4','12'],['2147483647','2147483647']])assert.equal(validChapterRange(start,end),true,`${start}/${end}`);
});
