import {test} from 'node:test';
import assert from 'node:assert/strict';
import {suggestSceneSounds} from '../src/soundSuggestions.ts';

test('only unique exact sound names are suggested and existing cues are preserved',()=>{
 const scenes=[{sound_effects:['  RAIN  ','wind','thunder','rain'],sound_cues:[{asset_id:2}]},{sound_effects:['rain']}];
 const sounds=[{id:1,name:'Rain'},{id:2,name:'Wind'},{id:3,name:'Thunder'},{id:4,name:'thunder'}];
 assert.deepEqual(suggestSceneSounds(scenes,sounds),[{index:0,assetId:1},{index:1,assetId:1}]);
});
test('suggestions respect the eight-cue limit and do not infer similar names',()=>{
 const scenes=[{sound_effects:['rain','rainstorm','wind'],sound_cues:Array.from({length:7},(_,i)=>({asset_id:i+10}))}];
 assert.deepEqual(suggestSceneSounds(scenes,[{id:1,name:'Rain'},{id:2,name:'Wind'}]),[{index:0,assetId:1}]);
});
