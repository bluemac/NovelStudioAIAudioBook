import json
from backend.services.dialogue_clip_matching import find_dialogue_clips


def test_finds_only_unambiguous_exact_dialogue_and_uses_timestamps():
    timings=[{'start':2.,'end':5.,'text':'The stars are bright tonight'}, {'start':5.,'end':9.,'text':'and we should go home now.'}]
    dialogue=[{'character_id':1,'text':'The stars are bright tonight and we should go home now.'}]
    match=find_dialogue_clips(timings,dialogue)
    assert match[1]['start']==2 and match[1]['end']==9
    assert not find_dialogue_clips(timings,dialogue+[{'character_id':2,'text':dialogue[0]['text']}])
    assert not find_dialogue_clips(timings,dialogue+[{'character_id':2,'text':'and we should go home now'}])
    repeated=timings+[{'start':20.,'end':23.,'text':timings[0]['text']},{'start':23.,'end':27.,'text':timings[1]['text']}]
    assert not find_dialogue_clips(repeated,dialogue)


def test_suggestion_requires_explicit_character_dialogue_and_timed_transcript(client):
    from backend.database.db import Session
    from backend.models import Chapter,VideoTranscription
    novel=client.post('/api/novels',json={'title':'Dialogue matching'}).json()['id']
    ari=client.post(f'/api/novels/{novel}/characters',json={'name':'Ari'}).json()['id']
    bea=client.post(f'/api/novels/{novel}/characters',json={'name':'Bea'}).json()['id']
    chapter=client.post(f'/api/novels/{novel}/chapters',json={'number':1,'title':'Test','text':'The stars are bright tonight and we should go home now.'}).json()['id']
    timings=[{'start':2.,'end':5.,'text':'The stars are bright tonight'},{'start':5.,'end':9.,'text':'and we should go home now.'}]
    plan={'scenes':[{'id':'s1','chapter_id':chapter,'description':'Test','visual_prompt':'Test','segments':[{'kind':'dialogue','speaker':'Ari','text':'The stars are bright tonight and we should go home now.'}]}]}
    with Session() as db:
        row=VideoTranscription(novel_id=novel,filename='test.mp4',status='completed',transcript='test',timings_json=json.dumps(timings));db.add(row);db.get(Chapter,chapter).plan=json.dumps(plan);db.commit();job=row.id
    url=f'/api/characters/{ari}/transcription-voice-suggestion?transcription_id={job}&chapter_id={chapter}'
    response=client.get(url)
    assert response.status_code==200 and response.json()['suggestion']['start']==2
    assert client.get(f'/api/characters/{bea}/transcription-voice-suggestion?transcription_id={job}&chapter_id={chapter}').json()['suggestion'] is None
    with Session() as db:
        c=db.get(Chapter,chapter);plan['scenes'][0]['segments'][0]['speaker_needs_review']=True;c.plan=json.dumps(plan);db.commit()
    assert client.get(url).json()['suggestion'] is None
    with Session() as db:
        job_row=db.get(VideoTranscription,job);job_row.timings_json=None;db.commit()
    assert client.get(url).status_code==409
