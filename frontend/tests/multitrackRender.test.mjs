import {test} from 'node:test';
import assert from 'node:assert/strict';
import {createRequire} from 'node:module';
import {rmSync} from 'node:fs';
import {fileURLToPath} from 'node:url';
import {build} from 'esbuild';
import React from 'react';
import {renderToStaticMarkup} from 'react-dom/server';

test('reference editing fields have labels tied to the specific card',async()=>{
 const target=fileURLToPath(new URL('./.reference-card-test.cjs',import.meta.url));
 try {
  await build({entryPoints:[fileURLToPath(new URL('../src/ReferenceGallery.tsx',import.meta.url))],outfile:target,bundle:true,platform:'node',format:'cjs',external:['react'],logLevel:'silent'});
  const Card=createRequire(import.meta.url)(target).ReferenceCard;
  const item={id:12,character_id:1,revision:0,image_asset_id:4,label:'Mira',angle:'front',expression:'calm',pose:'standing',approved:false,start_chapter:1,end_chapter:null};
  const html=renderToStaticMarkup(React.createElement(Card,{item,characterId:1,reload:async()=>{}}));
  for(const field of ['label','angle','expression','pose','start','end']){
   assert.match(html,new RegExp(`for="reference-12-${field}"`));
   assert.match(html,new RegExp(`id="reference-12-${field}"`));
  }
 } finally {rmSync(target,{force:true})}
});

const require=createRequire(import.meta.url);
const output=fileURLToPath(new URL('./.multitrack-test.cjs',import.meta.url));
const input=fileURLToPath(new URL('../src/MultiTrackEditor.tsx',import.meta.url));
test('renders accessible controls and validation feedback without a browser or server',async()=>{
  try {
    await build({entryPoints:[input],outfile:output,bundle:true,platform:'node',format:'cjs',external:['react'],logLevel:'silent'});
    const Editor=require(output).default;
    const plan={scenes:[{timeline_id:'scene',description:'A tower',target_duration:2,segments:[{text:'Go',speaker:'Mira'}],visual_cuts:[{id:'cut',image_asset_id:1,offset:2,camera:'static'}],music_clips:[{id:'music',asset_id:2,offset:0,duration:1,volume:.3,fade_in:0,fade_out:0}]}]};
    const html=renderToStaticMarkup(React.createElement(Editor,{value:JSON.stringify(plan),onChange:()=>{},images:[{id:1,name:'Tower'}],sounds:[{id:2,name:'Score'}]}));
    assert.match(html,/role="alert"/);
    assert.match(html,/visual cut starts outside/);
    assert.match(html,/for="cut-image-0-0"/);
    assert.match(html,/for="music-duration-0-0"/);
    assert.match(html,/Remove music clip 1/);
    assert.match(html,/Preview scene illustrations/);
    assert.match(html,/image-only preview/);
    assert.match(html,/for="parallax-mask-0"/);
    assert.match(html,/manual two-layer effect may show ghosting/);

    // Exercise event handlers in memory; no browser, server, or provider is started.
    let current=JSON.stringify({scenes:[{timeline_id:'scene',description:'Tower',segments:[{text:'Go',speaker:'Mira'}]}]});
    const props=()=>({value:current,onChange:next=>{current=next},images:[{id:1,name:'Tower'}],sounds:[{id:2,name:'Score'}]});
    function elements(node) {
      if (Array.isArray(node)) return node.flatMap(elements);
      if (!node || typeof node!=='object' || !node.props) return [];
      return [node,...elements(node.props.children)];
    }
    function button(label) {return elements(Editor(props())).find(node=>node.type==='button' && node.props.children===label)}
    button('Add visual cut').props.onClick();
    button('Add music clip').props.onClick();
    let edited=JSON.parse(current);
    assert.equal(edited.scenes[0].visual_cuts[0].image_asset_id,1);
    assert.equal(edited.scenes[0].music_clips[0].asset_id,2);
    let start=elements(Editor(props())).find(node=>node.props.id==='cut-start-0-0');
    start.props.onCommit(0.5);
    assert.equal(JSON.parse(current).scenes[0].visual_cuts[0].offset,.5);
    const remove=elements(Editor(props())).find(node=>node.type==='button' && Array.isArray(node.props.children) && node.props.children.join('')==='Remove visual cut 1');
    remove.props.onClick();
    assert.equal(JSON.parse(current).scenes[0].visual_cuts.length,0);
    assert.equal(JSON.parse(current).scenes[0].music_clips.length,1);
    edited=JSON.parse(current);edited.scenes[0].image_asset_id=1;current=JSON.stringify(edited);
    const mask=elements(Editor(props())).find(node=>node.props.id==='parallax-mask-0');
    mask.props.onChange({target:{value:'1'}});
    assert.equal(JSON.parse(current).scenes[0].parallax_mask_asset_id,1);
    assert.equal(button('Add visual cut').props.disabled,true);
  } finally {rmSync(output,{force:true});}
});

test('graphical timeline renders keyboard buttons and labels estimated timing',async()=>{
  const target=fileURLToPath(new URL('./.timeline-graph-test.cjs',import.meta.url));
  try {
    await build({entryPoints:[fileURLToPath(new URL('../src/TimelineGraph.tsx',import.meta.url))],outfile:target,bundle:true,platform:'node',format:'cjs',external:['react'],logLevel:'silent'});
    const Graph=require(target).default;
    const plan={scenes:[{timeline_id:'scene-1',description:'Castle',estimated_duration:4,segments:[{id:'speech-1',kind:'narration',start_offset:null}],sound_cues:[{id:'sound-1',offset:1}],visual_cuts:[],music_clips:[]}]};
    const html=renderToStaticMarkup(React.createElement(Graph,{value:JSON.stringify(plan),onChange:()=>{}}));
    assert.match(html,/Graphical scene timeline/);
    assert.match(html,/includes Director estimate/);
    assert.match(html,/aria-label="Speech item 1, automatic start"/);
    assert.match(html,/aria-label="Effects item 1, start 1 seconds"/);
    assert.match(html,/<button type="button"/);
    assert.match(html,/draggable="true"/);
    assert.match(html,/keyboard-accessible field/);
  } finally {rmSync(target,{force:true})}
});

test('proposal review renders source evidence and an explicit entity search',async()=>{
  const target=fileURLToPath(new URL('./.continuity-test.cjs',import.meta.url));
  try {
    await build({entryPoints:[fileURLToPath(new URL('../src/ContinuityReview.tsx',import.meta.url))],outfile:target,bundle:true,platform:'node',format:'cjs',external:['react'],logLevel:'silent'});
    const Card=require(target).ProposalCard;
    const proposal={id:5,revision:0,status:'pending',accepted_fact_id:null,data:{category:'event',subject:'Mira',content:'The lantern glows',start_chapter:2,end_chapter:null,excerpt:'The lantern glows.',source_start:0,source_end:18}};
    const html=renderToStaticMarkup(React.createElement(Card,{proposal,novelId:1,onDone:async()=>{}}));
    assert.match(html,/The lantern glows\./);
    assert.match(html,/Find chapter-valid story entities/);
    assert.match(html,/Accept fact/);
  } finally {rmSync(target,{force:true})}
});

test('spending status remains explicitly disabled before capability data loads',async()=>{
  const target=fileURLToPath(new URL('./.usage-ledger-test.cjs',import.meta.url));
  try {
    await build({entryPoints:[fileURLToPath(new URL('../src/UsageLedger.tsx',import.meta.url))],outfile:target,bundle:true,platform:'node',format:'cjs',external:['react'],logLevel:'silent'});
    const Usage=require(target).default;
    const html=renderToStaticMarkup(React.createElement(Usage));
    assert.match(html,/Paid generation is disabled/);
    assert.match(html,/Estimates and reservations are not confirmed charges/);
    assert.match(html,/Review does not confirm the charge/);
  } finally {rmSync(target,{force:true})}
});

test('draft scene preview describes its limits and shows selected illustration',async()=>{
 const target=fileURLToPath(new URL('./.draft-preview-test.cjs',import.meta.url));
 try {
  await build({entryPoints:[fileURLToPath(new URL('../src/DraftScenePreview.tsx',import.meta.url))],outfile:target,bundle:true,platform:'node',format:'cjs',external:['react'],logLevel:'silent'});
  const Preview=require(target).default;
  const plan={scenes:[{description:'Castle',image_asset_id:42,segments:[{text:'Hello',speaker:'Mira'}]}]};
  const html=renderToStaticMarkup(React.createElement(Preview,{value:JSON.stringify(plan)}));
  assert.match(html,/Approximate preview/);
  assert.match(html,/No production job or AI generation/);
  assert.match(html,/\/api\/images\/42\/file/);
  assert.match(html,/for="draft-scene"/);
  assert.match(html,/alt="Selected illustration for Castle"/);
  assert.match(html,/type="button"[^>]*>Play draft scene/);
  assert.match(html,/type="button"[^>]*>Stop/);
  assert.match(html,/role="status"/);
  assert.match(html,/Browser audio may be blocked/);
  const blocked=renderToStaticMarkup(React.createElement(Preview,{value:JSON.stringify(plan),blocked:true}));
  assert.match(blocked,/<button[^>]*disabled=""[^>]*>Play draft scene/);
  const empty=renderToStaticMarkup(React.createElement(Preview,{value:JSON.stringify({scenes:[{description:'Castle',segments:[]}]})}));
  assert.match(empty,/No uploaded illustration selected/);
  assert.equal(renderToStaticMarkup(React.createElement(Preview,{value:'{' })), '');
 } finally {rmSync(target,{force:true})}
});

test('recurring production and audio rights controls explain their limits',async()=>{
 const seriesTarget=fileURLToPath(new URL('./.series-test.cjs',import.meta.url));
 const metadataTarget=fileURLToPath(new URL('./.sound-meta-test.cjs',import.meta.url));
 try {
  await build({entryPoints:[fileURLToPath(new URL('../src/RecurringSchedules.tsx',import.meta.url))],outfile:seriesTarget,bundle:true,platform:'node',format:'cjs',external:['react'],logLevel:'silent'});
  const Series=require(seriesTarget).default;
  const html=renderToStaticMarkup(React.createElement(Series,{jobs:[{id:3,chapter_id:1,status:'scheduled',scheduled_at:'2030-01-01T00:00:00Z'}],onChanged:()=>{}}));
  assert.match(html,/Local, zero-budget providers only/);
  assert.match(html,/for="recurring-template"/);
  assert.match(html,/Maximum occurrences/);
  assert.match(html,/Job #3/);
  assert.match(html,/Loading recurring schedules/);
  assert.doesNotMatch(html,/No recurring series/);
  await build({entryPoints:[fileURLToPath(new URL('../src/SoundMetadataEditor.tsx',import.meta.url))],outfile:metadataTarget,bundle:true,platform:'node',format:'cjs',external:['react'],logLevel:'silent'});
  const Metadata=require(metadataTarget).SoundMetadataEditor;
  const notes=renderToStaticMarkup(React.createElement(Metadata,{novelId:1,soundId:2,metadata:{creator:'',source_description:'',license_description:'',attribution:''},onSaved:()=>{}}));
  assert.match(notes,/do not verify permission or licensing/);
  assert.match(notes,/Required attribution/);
 } finally {rmSync(seriesTarget,{force:true});rmSync(metadataTarget,{force:true})}
});

test('cost review explains missing prices and requires a saved plan',async()=>{
 const target=fileURLToPath(new URL('./.cost-estimate-test.cjs',import.meta.url));
 try {
  await build({entryPoints:[fileURLToPath(new URL('../src/CostEstimate.tsx',import.meta.url))],outfile:target,bundle:true,platform:'node',format:'cjs',external:['react'],logLevel:'silent'});
  const Cost=require(target).default;
  const html=renderToStaticMarkup(React.createElement(Cost,{chapterId:1,dirty:true}));
  assert.match(html,/Blank quantities or prices remain unknown/);
  assert.match(html,/Save your plan before estimating/);
  assert.match(html,/disabled=""[^>]*>Estimate saved plan/);
 } finally {rmSync(target,{force:true})}
});

test('provider selection keeps credentials in backend configuration',async()=>{
 const target=fileURLToPath(new URL('./.provider-preferences-test.cjs',import.meta.url));
 try {
  await build({entryPoints:[fileURLToPath(new URL('../src/ProviderPreferences.tsx',import.meta.url))],outfile:target,bundle:true,platform:'node',format:'cjs',external:['react'],logLevel:'silent'});
  const Preferences=require(target).default;
  const html=renderToStaticMarkup(React.createElement(Preferences,{onSaved:()=>{}}));
  assert.match(html,/credentials and paid-provider configuration remain in backend/i);
  assert.match(html,/Changes do not alter queued jobs/);
  assert.doesNotMatch(html,/type="password"/);
 } finally {rmSync(target,{force:true})}
});

test('planning rates are labeled non-binding before loading',async()=>{
 const target=fileURLToPath(new URL('./.planning-rates-test.cjs',import.meta.url));
 try {
  await build({entryPoints:[fileURLToPath(new URL('../src/PlanningRates.tsx',import.meta.url))],outfile:target,bundle:true,platform:'node',format:'cjs',external:['react'],logLevel:'silent'});
  const Rates=require(target).default;
  const html=renderToStaticMarkup(React.createElement(Rates));
  assert.match(html,/estimates only/);
  assert.match(html,/do not verify provider prices, set a spending cap/);
  assert.match(html,/Leave unknown rates blank/);
 } finally {rmSync(target,{force:true})}
});
