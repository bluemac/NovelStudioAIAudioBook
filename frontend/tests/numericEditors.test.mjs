import {test} from 'node:test';
import assert from 'node:assert/strict';
import {build} from 'esbuild';
import {createRequire} from 'node:module';
import {fileURLToPath} from 'node:url';
import {rmSync} from 'node:fs';

test('timeline form editors preserve values for incomplete or non-finite numeric input',async()=>{
 const target=fileURLToPath(new URL('./.numeric-editors-test.cjs',import.meta.url));
 try {
  await build({stdin:{contents:"export {default as SceneEditor} from './SceneEditor.tsx';export {default as TrackEditor} from './TrackEditor.tsx';export {default as MultiTrackEditor} from './MultiTrackEditor.tsx';",resolveDir:fileURLToPath(new URL('../src',import.meta.url)),loader:'js'},outfile:target,bundle:true,platform:'node',format:'cjs',logLevel:'silent',plugins:[{name:'fake-react',setup(build){
   build.onResolve({filter:/^react$/},()=>({path:'react',namespace:'fake-react'}));
   build.onResolve({filter:/^react\/jsx-runtime$/},()=>({path:'jsx',namespace:'fake-jsx'}));
   build.onLoad({filter:/.*/,namespace:'fake-jsx'},()=>({contents:"export const jsx=(type,props)=>({type,props});export const jsxs=jsx;export const Fragment='fragment';",loader:'js'}));
   build.onLoad({filter:/.*/,namespace:'fake-react'},()=>({contents:"export const Fragment='fragment';export function useState(value){return [value,()=>{}]}export function useRef(value){return {current:value}}export function useEffect(){}export default {Fragment};",loader:'js'}));
  }}]});
  const {SceneEditor,TrackEditor,MultiTrackEditor}=createRequire(import.meta.url)(target);
  const scene={id:'one',timeline_id:'scene',description:'Scene',visual_prompt:'Sky',camera:'static',target_duration:3,
   segments:[{id:'speech',kind:'narration',speaker:'Narrator',text:'Text',emotion:'neutral',start_offset:2,volume:1}],
   sound_cues:[{id:'cue',asset_id:1,offset:1,volume:.5}],visual_cuts:[{id:'cut',image_asset_id:1,offset:1,camera:'static'}],
   music_clips:[{id:'music',asset_id:1,offset:0,duration:1,volume:.3,fade_in:0,fade_out:0}]};
  const value=JSON.stringify({scenes:[scene]}),updates=[];
  const common={value,onChange:value=>updates.push(JSON.parse(value)),images:[{id:1,name:'Image'}],sounds:[{id:1,name:'Sound',source_type:'upload'}]};
  const noop=()=>{};
  const walk=node=>Array.isArray(node)?node.flatMap(walk):node&&typeof node==='object'&&node.props?[node,...walk(node.props.children)]:[];
  const editors=[
   [SceneEditor,{...common,regenerate:[],onRegenerate:noop,regenerateSpeech:[],onRegenerateSpeech:noop,regenerateSounds:[],onRegenerateSounds:noop,references:[],imageProvider:'mock'},['scene-duration-0','segment-offset-0-0']],
   [TrackEditor,common,['track-start-0-0','track-cue-volume-0-0']],
   [MultiTrackEditor,common,['cut-start-0-0','music-duration-0-0']]
  ];
  for(const [Editor,props,ids] of editors){
   const tree=walk(Editor(props));
   for(const id of ids){
    const input=tree.find(node=>node.props.id===id);assert.ok(input,`missing ${id}`);
    if(input.type==='input'){
     input.props.onChange({target:{value:'',validity:{badInput:true}}});
     input.props.onChange({target:{value:'1e999',validity:{badInput:false}}});
    }else assert.equal(typeof input.props.onCommit,'function');
   }
  }
  assert.equal(updates.length,0);
  const sceneTree=walk(SceneEditor(editors[0][1]));
  sceneTree.find(node=>node.props.id==='segment-offset-0-0').props.onCommit(null);
  assert.equal(updates.length,1);assert.equal(updates[0].scenes[0].segments[0].start_offset,null);
  // A previous speaker is only suggested; the plan changes after an explicit click.
  const dialogueScene={...scene,segments:[{id:'first',kind:'dialogue',speaker:'Rowan',text:'You came anyway,',emotion:'neutral'},{id:'narration',kind:'narration',speaker:'Narrator',text:'said Rowan. He stood by the lantern.',emotion:'neutral'},{id:'second',kind:'dialogue',speaker:'Narrator',text:'I thought the mountains would turn you back.',emotion:'neutral'}]};
  const reviewProps={...editors[0][1],value:JSON.stringify({scenes:[dialogueScene]})};
  const reviewTree=walk(SceneEditor(reviewProps));
  assert.ok(reviewTree.some(node=>node.props.role==='status'&&JSON.stringify(node.props.children).includes('dialogue')));
  const suggest=reviewTree.find(node=>node.type==='button'&&JSON.stringify(node.props.children).includes('Use most recent named speaker'));
  assert.ok(suggest);assert.equal(updates.length,1);suggest.props.onClick();
  assert.equal(updates.length,2);assert.equal(updates[1].scenes[0].segments[2].speaker,'Rowan');
  assert.equal(updates[1].scenes[0].segments[2].text,'I thought the mountains would turn you back.');
  // Structural edits are unavailable while any required numeric draft is incomplete.
  const lockedScene=walk(SceneEditor({...reviewProps,hasInvalidDrafts:true}));
  assert.equal(lockedScene.find(node=>node.type==='button'&&node.props.children==='Add segment').props.disabled,true);
  assert.equal(lockedScene.find(node=>node.type==='button'&&node.props.children==='Remove segment').props.disabled,true);
  const lockedTracks=walk(TrackEditor({...common,value:reviewProps.value,hasInvalidDrafts:true}));
  assert.equal(lockedTracks.find(node=>node.props.id==='track-scene-0-0').props.disabled,true);
  const lockedMulti=walk(MultiTrackEditor({...common,hasInvalidDrafts:true}));
  assert.equal(lockedMulti.find(node=>node.type==='button'&&JSON.stringify(node.props.children).includes('Remove visual cut')).props.disabled,true);
 } finally {rmSync(target,{force:true})}
});
