import {test} from 'node:test';
import assert from 'node:assert/strict';
import {compareSourceText} from '../src/sourceFidelity.ts';

const plan=(segments,mode='preserve')=>JSON.stringify({production_mode:mode,scenes:[{segments:segments.map(text=>({text}))}]});
test('source comparison flags omissions, additions, punctuation and order',()=>{
 const source='Mira said, “Run!”\n\nThe gate opened.';
 assert.equal(compareSourceText(source,plan(['Mira said,','Run!','The gate opened.'])),'matching');
 assert.equal(compareSourceText(source,plan(['Mira said,','Run!'])),'different');
 assert.equal(compareSourceText(source,plan(['Run!','Mira said,','The gate opened.'])),'different');
 assert.equal(compareSourceText(source,plan(['Mira said,','Run?','The gate opened.'])),'different');
 assert.equal(compareSourceText(source,plan(['Mira said,','Run!','The gate opened.','Extra'])),'different');
 assert.equal(compareSourceText(source,plan(['Run!'],'abridged')),'abridged');
});
test('source comparison is explicit about invalid plans and ignores only stated formatting',()=>{
 assert.equal(compareSourceText('hello world',plan(['helloworld'])),'different');
 assert.equal(compareSourceText('hello   world',plan(['hello world'])),'matching');
 assert.equal(compareSourceText('hello-world',plan(['hello world'])),'different');
 assert.equal(compareSourceText('Text','{'),'unavailable');
 assert.equal(compareSourceText('Text',JSON.stringify({scenes:[{segments:[{}]}]})),'unavailable');
 assert.equal(compareSourceText('Text',JSON.stringify({production_mode:'unknown',scenes:[]})),'unavailable');
});
