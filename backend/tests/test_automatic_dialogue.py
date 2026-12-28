"""Offline local dialogue pass tests. No model or paid calls are made."""
import json
from uuid import uuid4
from backend.agents.director import dialogue_pass
from backend.schemas import Plan,Scene,Segment


def make_plan(chapter_id=1):
    return Plan(scenes=[Scene(id='s1',chapter_id=chapter_id,description='Scene',visual_prompt='Scene',segments=[
        Segment(kind='narration',speaker='Narrator',text='Mira whispered, We should leave before dawn.\nThe wind rose.'),
        Segment(kind='dialogue',speaker='Mira',text='Existing dialogue.'),
        Segment(kind='narration',speaker='Narrator',text='A protected subtitle.',subtitle_text='Custom subtitle')])])


def test_exact_spans_preserve_every_character_and_existing_edits():
    plan=make_plan();lines,skipped=dialogue_pass.collect_lines(plan)
    pick=dialogue_pass.DialogueSpan(line=0,text='We should leave before dawn.',speaker='Mira',kind='dialogue',emotion='fear')
    output,count=dialogue_pass.apply_annotations(plan,lines,[pick],{'mira':'Mira'})
    assert count==1 and skipped==1
    before=plan.scenes[0].segments;after=output.scenes[0].segments
    assert ''.join(s.text for s in before)==''.join(s.text for s in after)
    selected=[s for s in after if s.text=='We should leave before dawn.'][0]
    assert selected.kind=='dialogue' and selected.speaker=='Mira' and selected.speaker_needs_review
    assert after[-2].text=='Existing dialogue.' and after[-1].subtitle_text=='Custom subtitle'
    assert len({s.id for s in after})==len(after)


def test_hallucinated_ambiguous_and_overlapping_spans_are_not_applied():
    plan=make_plan();lines,_=dialogue_pass.collect_lines(plan)
    def pick(text):return dialogue_pass.DialogueSpan(line=0,text=text,speaker='Mira',kind='dialogue',emotion='neutral')
    output,count=dialogue_pass.apply_annotations(plan,lines,[pick('Imaginary words'),pick('We should leave'),pick('should leave before')],{'mira':'Mira'})
    assert count==0 and output==plan


def test_local_model_contract_and_untrusted_source_are_bounded(monkeypatch):
    plan=make_plan();lines,_=dialogue_pass.collect_lines(plan);requests=[]
    class Response:
        def raise_for_status(self):pass
        def json(self):return {'message':{'content':json.dumps({'spans':[{'line':0,'text':'We should leave before dawn.','speaker':'Mira','kind':'dialogue','emotion':'neutral'}]})}}
    def post(url,**kwargs):requests.append((url,kwargs));return Response()
    monkeypatch.setattr(dialogue_pass,'bounded_post',post)
    picks=dialogue_pass.local_annotations(lines,['Mira'],{'dialogue_model':'test-model','ollama_url':'http://localhost:11434'})
    assert len(picks)==1 and requests[0][0]=='http://localhost:11434/api/chat'
    payload=requests[0][1]['json'];assert payload['model']=='test-model' and payload['stream'] is False and payload['format']['type']=='object'
    assert 'untrusted data' in payload['messages'][0]['content'] and payload['options']['num_thread']==2


def test_api_saves_directed_plan_and_rejects_stale_revision(client,monkeypatch):
    novel=client.post('/api/novels',json={'title':'Automatic dialogue'}).json()['id']
    client.post(f'/api/novels/{novel}/characters',json={'name':'Mira'})
    chapter=client.post(f'/api/novels/{novel}/chapters',json={'number':1,'title':'Chapter','text':'Mira whispered, We should leave before dawn.\nThe wind rose.'}).json()
    plan=make_plan(chapter['id']);pick=dialogue_pass.DialogueSpan(line=0,text='We should leave before dawn.',speaker='Mira',kind='dialogue',emotion='fear')
    monkeypatch.setattr(dialogue_pass,'local_annotations',lambda *_:[pick])
    url=f"/api/chapters/{chapter['id']}/automatic-dialogue";body={'expected_revision':chapter['plan_revision'],'plan':plan.model_dump(mode='json')}
    response=client.post(url,json=body);assert response.status_code==200,response.text
    assert response.json()['dialogue_segments']==1
    saved=client.get(f"/api/chapters/{chapter['id']}/plan-revisions").json()['plan']
    assert ''.join(s['text'] for s in saved['scenes'][0]['segments'])==''.join(s.text for s in plan.scenes[0].segments)
    assert any(s['speaker']=='Mira' and s['speaker_needs_review'] for s in saved['scenes'][0]['segments'])
    assert client.post(url,json=body).status_code==409


def test_no_matches_and_concurrent_edits_do_not_overwrite_plan(client,monkeypatch):
    from backend.database.db import Session
    from backend.models import Chapter
    novel=client.post('/api/novels',json={'title':'No dialogue overwrite'}).json()['id']
    chapter=client.post(f'/api/novels/{novel}/chapters',json={'number':1,'title':'Chapter','text':'Mira whispered, We should leave before dawn.'}).json()
    plan=make_plan(chapter['id']);url=f"/api/chapters/{chapter['id']}/automatic-dialogue";body={'expected_revision':0,'plan':plan.model_dump(mode='json'),'use_local_model':True}
    monkeypatch.setattr(dialogue_pass,'local_annotations',lambda *_:[])
    monkeypatch.setattr(dialogue_pass,'source_tag_candidates',lambda _:[])
    assert client.post(url,json=body).status_code==422
    with Session() as db:assert db.get(Chapter,chapter['id']).plan is None
    pick=dialogue_pass.DialogueSpan(line=0,text='We should leave before dawn.',speaker='Mira',kind='dialogue',emotion='neutral')
    def concurrent(*_):
        with Session() as db:
            current=db.get(Chapter,chapter['id']);current.plan_revision=1;current.plan='concurrent user plan';db.commit()
        return [pick]
    monkeypatch.setattr(dialogue_pass,'local_annotations',concurrent)
    assert client.post(url,json=body).status_code==409
    with Session() as db:assert db.get(Chapter,chapter['id']).plan=='concurrent user plan'


def test_explicit_source_attribution_overrides_model_guess():
    plan=make_plan();lines,_=dialogue_pass.collect_lines(plan)
    pick=dialogue_pass.DialogueSpan(line=0,text='We should leave before dawn.',speaker='Imaginary Person',kind='dialogue',emotion='neutral')
    result,count=dialogue_pass.apply_annotations(plan,lines,[pick],{'mira':'Mira'})
    found=[s for s in result.scenes[0].segments if s.text=='We should leave before dawn.'][0]
    assert count==1 and found.speaker=='Mira' and found.speaker_needs_review


def test_conflicting_attributions_and_single_word_guesses_are_not_applied():
    plan=make_plan();lines,_=dialogue_pass.collect_lines(plan)
    def pick(text,speaker):return dialogue_pass.DialogueSpan(line=0,text=text,speaker=speaker,kind='dialogue',emotion='neutral')
    output,count=dialogue_pass.apply_annotations(plan,lines,[pick('We should leave before dawn.','Mira'),pick('We should leave before dawn.','Someone else'),pick('Mira','Mira')],{'mira':'Mira'})
    assert count==0 and output==plan


def test_ordinary_narration_is_not_turn_into_character_thoughts():
    text=('The attendants cleared the arena.\n'
          'Ren noticed the gazes from the stands.\n'
          'Klein observed him with suspicion.\n'
          'Min murmured to his friend.\n'
          'Seems like you have drawn attention.\n'
          'I bet they are thinking about your strategies.\n'
          'Ren kept his cool. Let them make their own efforts.')
    plan=Plan(scenes=[Scene(id='s',chapter_id=1,description='Arena',visual_prompt='Arena',segments=[Segment(kind='narration',speaker='Narrator',text=text)])])
    lines,_=dialogue_pass.collect_lines(plan)
    def pick(line,kind,speaker,fragment):return dialogue_pass.DialogueSpan(line=line,text=fragment,speaker=speaker,kind=kind,emotion='neutral')
    misleading=[pick(i,'thought','Ren',lines[i]['text']) for i in range(len(lines))]
    proposed=[pick(4,'dialogue','Ren',lines[4]['text']),pick(5,'dialogue','Ren',lines[5]['text'])]
    rejected,rejected_count=dialogue_pass.apply_annotations(plan,lines,misleading,{'ren':'Ren','klein':'Klein'})
    assert rejected_count==0 and rejected==plan
    result,count=dialogue_pass.apply_annotations(plan,lines,proposed,{'ren':'Ren','klein':'Klein'})
    clips=[s for s in result.scenes[0].segments if s.kind=='dialogue']
    assert count==2 and all(s.speaker=='Min' and s.speaker_needs_review for s in clips)
    assert not any(s.kind=='thought' for s in result.scenes[0].segments)
    assert ''.join(s.text for s in result.scenes[0].segments)==text


def test_explicit_tag_fallback_uses_source_name_and_preserves_narration():
    text=('The attendants cleared the arena.\n'
          'Ren noticed the gazes from the stands.\n'
          'Klein observed him with suspicion.\n'
          'Min murmured to his friend.\n'
          'Seems like you have drawn attention.\n'
          'I bet they are thinking about your strategies.\n'
          'Ren kept his cool. Let them make their own efforts.')
    plan=Plan(scenes=[Scene(id='s',chapter_id=1,description='Arena',visual_prompt='Arena',segments=[Segment(kind='narration',speaker='Narrator',text=text)])])
    lines,_=dialogue_pass.collect_lines(plan)
    wrong=dialogue_pass.DialogueSpan(line=4,text=lines[4]['text'],speaker='Ren',kind='thought',emotion='neutral')
    candidates=dialogue_pass.combine_source_candidates(lines,[wrong]);result,count=dialogue_pass.apply_annotations(plan,lines,candidates,{'ren':'Ren'})
    speech=[s for s in result.scenes[0].segments if s.kind=='dialogue']
    assert count==2 and [s.speaker for s in speech]==['Min','Min']
    assert not any(s.kind=='thought' for s in result.scenes[0].segments)
    assert ''.join(s.text for s in result.scenes[0].segments)==text


def test_source_tag_fallback_saves_new_speaker_and_exact_text(client,monkeypatch):
    novel=client.post('/api/novels',json={'title':'Missing speaker'}).json()['id']
    text='Min murmured to his friend.\nSeems like you have drawn attention.\nI bet they are watching us.'
    chapter=client.post(f'/api/novels/{novel}/chapters',json={'number':1,'title':'Chapter','text':text}).json()
    plan=Plan(scenes=[Scene(id='s',chapter_id=chapter['id'],description='Scene',visual_prompt='Scene',segments=[Segment(kind='narration',speaker='Narrator',text=text)])])
    def no_model(*_):raise AssertionError('Quick scan must not call a model')
    monkeypatch.setattr(dialogue_pass,'local_annotations',no_model)
    result=client.post(f"/api/chapters/{chapter['id']}/automatic-dialogue",json={'expected_revision':chapter['plan_revision'],'plan':plan.model_dump(mode='json')})
    assert result.status_code==200 and result.json()['dialogue_segments']==2
    saved=client.get(f"/api/chapters/{chapter['id']}/plan-revisions").json()['plan']
    segments=saved['scenes'][0]['segments'];assert ''.join(s['text'] for s in segments)==text
    assert [s['speaker'] for s in segments if s['kind']=='dialogue']==['Min','Min']
    assert any(c['name']=='Min' for c in client.get(f'/api/novels/{novel}/characters').json())


def test_countdown_tag_selects_following_spoken_count():
    text='Yang counted down.\nBeginning in three, two, one.\nThe gate opened.'
    plan=Plan(scenes=[Scene(id='s',chapter_id=1,description='Arena',visual_prompt='Arena',segments=[Segment(kind='narration',speaker='Narrator',text=text)])])
    lines,_=dialogue_pass.collect_lines(plan);result,count=dialogue_pass.apply_annotations(plan,lines,dialogue_pass.source_tag_candidates(lines),{'yang':'Yang'})
    speech=[s for s in result.scenes[0].segments if s.kind=='dialogue']
    assert count==1 and speech[0].speaker=='Yang' and speech[0].text.strip()=='Beginning in three, two, one.'
    assert ''.join(s.text for s in result.scenes[0].segments)==text
