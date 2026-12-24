import {test} from 'node:test';
import assert from 'node:assert/strict';
import {existingVoiceClip} from '../src/findSavedVoiceClip.ts';
test('finds only a matching existing voice in an available scene',()=>{
 const timing={scenes:[{index:2,start:10,duration:5,speech:[{speaker:'Mira',voice_provider:'elevenlabs',voice_id:'en-sc',start:11,end:12}]}]};
 assert.deepEqual(existingVoiceClip(timing,[{index:2,available:true}],'Mira','en-sc'),{index:2,start:1,end:2});
 assert.equal(existingVoiceClip(timing,[{index:2,available:false}],'Mira','en-sc'),null);
 assert.equal(existingVoiceClip(timing,[{index:2,available:true}],'Mira','en-us'),null);
 assert.equal(existingVoiceClip(timing,[{index:2,available:true}],'Mira','en-sc','runpod_voice'),null);
 const runpod={scenes:[{...timing.scenes[0],speech:[{...timing.scenes[0].speech[0],voice_provider:'runpod_voice'}]}]};
 assert.deepEqual(existingVoiceClip(runpod,[{index:2,available:true}],'Mira','en-sc','runpod_voice'),{index:2,start:1,end:2});
 assert.equal(existingVoiceClip({scenes:[{...timing.scenes[0],speech:[{...timing.scenes[0].speech[0],end:20}]}]},[{index:2,available:true}],'Mira','en-sc'),null);
});
