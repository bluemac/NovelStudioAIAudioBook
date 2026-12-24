import {test} from 'node:test';
import assert from 'node:assert/strict';
import {suggestSceneReferences} from '../src/referenceSuggestions.ts';
test('suggests only an unambiguous reference for a single named character',()=>{
 const ref=[{id:1,character_name:'Mira'},{id:2,character_name:'Kora'}];
 const scene=(characters,extra={})=>({characters,segments:[],...extra});
 const scenes=[scene(['Mira']),scene(['Mira','Kora']),scene(['Mira'],{image_asset_id:3}),scene(['Mira'],{reference_item_id:2}),scene([],{segments:[{kind:'dialogue',speaker:'Mira'}]}),scene(['Kora'])];
 assert.deepEqual(suggestSceneReferences(scenes,ref),[{index:0,referenceId:1},{index:4,referenceId:1},{index:5,referenceId:2}]);
 assert.deepEqual(suggestSceneReferences([scene(['Mira'])],[...ref,{id:3,character_name:'Mira'}]),[]);
});
