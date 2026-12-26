import {test} from 'node:test';
import assert from 'node:assert/strict';
import {build} from 'esbuild';
import {createRequire} from 'node:module';
import {fileURLToPath} from 'node:url';
import {rmSync} from 'node:fs';

test('AI speaker review is visible and confirmation edits the plan', async()=>{
 const target=fileURLToPath(new URL('./.speaker-review.cjs',import.meta.url));
 try {
  await build({entryPoints:[fileURLToPath(new URL('../src/SceneEditor.tsx',import.meta.url))],outfile:target,bundle:true,platform:'node',format:'cjs',logLevel:'silent',plugins:[{name:'fake-react',setup(build){
   build.onResolve({filter:/^react$/},()=>({path:'react',namespace:'fake'}));
   build.onResolve({filter:/^react\/jsx-runtime$/},()=>({path:'jsx',namespace:'fake'}));
   build.onLoad({filter:/^react$/,namespace:'fake'},()=>({contents:'export default {}; export const useState=(initial)=>[initial,()=>{}]; export const useEffect=()=>{}; export const useRef=()=>{};',loader:'js'}));
   build.onLoad({filter:/^jsx$/,namespace:'fake'},()=>({contents:'export const jsx=(type,props)=>({type,props});export const jsxs=jsx;export const Fragment="fragment";',loader:'js'}));
  }}]});
  const Editor=createRequire(import.meta.url)(target).default;
  const plan={scenes:[{id:'one',description:'Scene',visual_prompt:'Sky',camera:'pan',segments:[{kind:'dialogue',speaker:'Rowan',speaker_needs_review:true,text:'Run.',emotion:'neutral'}]}]};
  let changed;
  const tree=Editor({value:JSON.stringify(plan),onChange:value=>{changed=JSON.parse(value)},regenerate:[],onRegenerate:()=>{},regenerateSpeech:[],onRegenerateSpeech:()=>{},regenerateSounds:[],onRegenerateSounds:()=>{},sounds:[],images:[],references:[],imageProvider:'mock'});
  const walk=node=>Array.isArray(node)?node.flatMap(walk):node&&typeof node==='object'&&node.props?[node,...walk(node.props.children)]:[];
  const invalid={scenes:[{...plan.scenes[0],characters:'not an array'}]};
  assert.equal(Editor({value:JSON.stringify(invalid),onChange:()=>{},regenerate:[],onRegenerate:()=>{},regenerateSpeech:[],onRegenerateSpeech:()=>{},regenerateSounds:[],onRegenerateSounds:()=>{},sounds:[],images:[],references:[],imageProvider:'mock'}),null);
  const nodes=walk(tree);
  assert.ok(nodes.some(node=>node.props.role==='status'&&JSON.stringify(node.props.children).includes('AI-assigned')));
  nodes.find(node=>node.type==='button'&&node.props.children==='Confirm segment reviewed').props.onClick();
  assert.equal(changed.scenes[0].segments[0].speaker,'Rowan');
  assert.equal(changed.scenes[0].segments[0].speaker_needs_review,false);
  plan.scenes[0].segments[0].director_needs_review=true;
  const omittedTree=Editor({value:JSON.stringify(plan),onChange:value=>{changed=JSON.parse(value)},regenerate:[],onRegenerate:()=>{},regenerateSpeech:[],onRegenerateSpeech:()=>{},regenerateSounds:[],onRegenerateSounds:()=>{},sounds:[],images:[],references:[],imageProvider:'mock'});
  const omittedNodes=walk(omittedTree);assert.ok(omittedNodes.some(node=>node.props.role==='status'&&JSON.stringify(node.props.children).includes('omitted')));
  omittedNodes.find(node=>node.type==='button'&&node.props.children==='Confirm omitted segment reviewed').props.onClick();
  assert.equal(changed.scenes[0].segments[0].director_needs_review,false);assert.equal(changed.scenes[0].segments[0].text,'Run.');
  nodes.find(node=>node.props.id==='segment-subtitle-0-0').props.onChange({target:{value:'Run quickly.'}});
  assert.equal(changed.scenes[0].segments[0].subtitle_text,'Run quickly.');
  assert.equal(changed.scenes[0].segments[0].text,'Run.');
  nodes.find(node=>node.props.id==='scene-characters-0').props.onChange({target:{value:'Rowan\nMira'}});
  assert.deepEqual(changed.scenes[0].characters,['Rowan','Mira']);
  nodes.find(node=>node.props.id==='scene-location-0').props.onChange({target:{value:'North gate'}});
  assert.equal(changed.scenes[0].location,'North gate');
  nodes.find(node=>node.props.id==='scene-continuity-0').props.onChange({target:{value:'Mira carries the silver lantern'}});
  assert.equal(changed.scenes[0].continuity,'Mira carries the silver lantern');
  const referenceTree=Editor({value:JSON.stringify(plan),onChange:value=>{changed=JSON.parse(value)},regenerate:[],onRegenerate:()=>{},regenerateSpeech:[],onRegenerateSpeech:()=>{},regenerateSounds:[],onRegenerateSounds:()=>{},sounds:[],images:[],references:[{id:7,character_name:'Rowan',label:'Front'}],imageProvider:'runpod'});
  const apply=walk(referenceTree).find(node=>node.type==='button'&&JSON.stringify(node.props.children).includes('unambiguous references'));
  assert.equal(apply.props.disabled,false);apply.props.onClick();assert.equal(changed.scenes[0].reference_item_id,7);
  plan.scenes[0].characters=['Rowan'];
  const visualTree=Editor({value:JSON.stringify(plan),onChange:value=>{changed=JSON.parse(value)},regenerate:[],onRegenerate:()=>{},regenerateSpeech:[],onRegenerateSpeech:()=>{},regenerateSounds:[],onRegenerateSounds:()=>{},sounds:[],images:[],references:[],imageProvider:'mock',chapterNumber:2,facts:[{category:'appearance',subject:'Rowan',content:'silver hair',start_chapter:1,end_chapter:null},{category:'injury',subject:'Rowan',content:'future scar',start_chapter:3,end_chapter:null}]});
  const addFacts=walk(visualTree).find(node=>node.type==='button'&&node.props.children==='Add these facts to visual prompts');
  assert.equal(addFacts.props.disabled,false);addFacts.props.onClick();
  assert.ok(changed.scenes[0].visual_prompt.includes('Rowan: silver hair'));
  assert.ok(!changed.scenes[0].visual_prompt.includes('future scar'));
  plan.scenes[0].characters=['Wanderer'];
  const aliasTree=Editor({value:JSON.stringify(plan),onChange:value=>{changed=JSON.parse(value)},regenerate:[],onRegenerate:()=>{},regenerateSpeech:[],onRegenerateSpeech:()=>{},regenerateSounds:[],onRegenerateSounds:()=>{},sounds:[],images:[],references:[],imageProvider:'mock',chapterNumber:2,chapterAliases:[{name:'Rowan',alias:'Wanderer',known_from:2,entity_known_from:1}],facts:[{category:'appearance',subject:'Rowan',content:'silver hair',start_chapter:1,end_chapter:null}]});
  const addAliasFacts=walk(aliasTree).find(node=>node.type==='button'&&node.props.children==='Add these facts to visual prompts');
  assert.equal(addAliasFacts.props.disabled,false);addAliasFacts.props.onClick();assert.ok(changed.scenes[0].visual_prompt.includes('Rowan: silver hair'));
 } finally {rmSync(target,{force:true})}
});
