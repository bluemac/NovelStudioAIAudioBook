import {test} from 'node:test';
import assert from 'node:assert/strict';
import {existsSync} from 'node:fs';
import {execFileSync} from 'node:child_process';
import {fileURLToPath} from 'node:url';
import {join} from 'node:path';
import {compareSourceText} from '../src/sourceFidelity.ts';

test('offline Director sample passes source review and an omission is flagged',()=>{
 const root=fileURLToPath(new URL('../..',import.meta.url));
 const localPython=join(root,'.venv312','bin','python');
 const python=process.env.NOVELSTUDIO_TEST_PYTHON||(existsSync(localPython)?localPython:'python');
 const script="from pathlib import Path; from backend.agents.director.director import analyze; import json; t=Path('sample/the-lantern-at-worlds-end.txt').read_text(encoding='utf-8'); print(json.dumps({'source':t,'plan':analyze(1,t,'fantasy').model_dump(mode='json')}))";
 const result=JSON.parse(execFileSync(python,['-c',script],{cwd:root,encoding:'utf8',timeout:15000}));
 assert.equal(compareSourceText(result.source,JSON.stringify(result.plan)),'matching');
 result.plan.scenes[0].segments[0].text='omitted';
 assert.equal(compareSourceText(result.source,JSON.stringify(result.plan)),'different');
});
