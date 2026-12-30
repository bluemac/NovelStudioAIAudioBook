from backend.agents.director.director import analyze
from backend.providers.director import preserves_full_source


def test_long_transcript_gets_multiple_scenes_without_losing_words():
    source='\n'.join(f'Original scene line {i}: the lantern glowed in the quiet valley.' for i in range(60))
    plan=analyze(1,source,'fantasy')
    assert len(plan.scenes)>1
    assert preserves_full_source(source,plan)
    assert all(scene.segments for scene in plan.scenes)


def test_short_transcript_remains_one_scene():
    assert len(analyze(1,'A lantern glowed.\nMira smiled.','fantasy').scenes)==1


def test_indexed_director_suggests_known_unquoted_speakers_and_preserves_source():
    from backend.providers.director import OllamaDirector, IndexedAnnotations
    lines=['Mira and Rowan watched the dark valley as the rain began to fall.' for _ in range(25)]
    lines[4]='The bridge is falling. We must leave now.'
    lines[9]='I will cover the trail behind us.'
    lines[14]='A stranger spoke from the mist.'
    source='\n'.join(lines)
    class FixtureDirector(OllamaDirector):
        def annotate(self, inputs, style, context):
            scenes=[]
            for scene in inputs:
                segments=[]
                for segment in scene['segments']:
                    line=segment['text']
                    speaker=('Mira' if line==lines[4] else 'Rowan' if line==lines[9]
                             else 'Invented' if line==lines[14] else 'Narrator')
                    segments.append({'index':segment['index'],'speaker':speaker,
                                     'kind':'dialogue' if speaker!='Narrator' else 'narration'})
                scenes.append({'index':scene['index'],'description':'The valley',
                               'visual_prompt':'A rainy valley','segments':segments})
            return IndexedAnnotations.model_validate({'scenes':scenes})
    director=FixtureDirector('http://localhost:11434','fixture',mode='indexed')
    context=[{'category':'character','subject':'Mira','known_cast_canonical':'Mira'},
             {'category':'character','subject':'Rowan','known_cast_canonical':'Rowan'}]
    plan=director.analyze(1,source,'fantasy',context)
    segments=[item for scene in plan.scenes for item in scene.segments]
    assert preserves_full_source(source,plan)
    assert [(s.speaker,s.speaker_needs_review) for s in segments if s.kind=='dialogue']==[('Mira',True),('Rowan',True)]
    assert all(s.speaker!='Invented' for s in segments)
