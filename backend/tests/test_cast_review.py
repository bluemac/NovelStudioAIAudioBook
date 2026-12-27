"""Offline cast review pipeline; mocked transcription and no real video."""
import wave
from pathlib import Path


def test_cast_review_upload_group_assign_clip_and_delete(client,monkeypatch):
    from backend.database.db import ROOT,Session
    from backend.models import VideoTranscription
    from backend.services import transcription,cast_grouping
    novel=client.post('/api/novels',json={'title':'Cast project'}).json()['id']
    character=client.post(f'/api/novels/{novel}/characters',json={'name':'Ari'}).json()
    chapter=client.post(f'/api/novels/{novel}/chapters',json={'number':1,'title':'A chapter','text':'A line of dialogue is spoken here.'}).json()['id']
    other=client.post('/api/novels',json={'title':'Other'}).json()['id']
    outsider=client.post(f'/api/novels/{other}/characters',json={'name':'Bea'}).json()
    video={'file':('video.mp4',b'\0\0\0\x18ftypisomsynthetic','video/mp4')}
    url=f'/api/novels/{novel}/video-transcriptions'
    assert client.post(url,data={'authorized':'false','cast_review':'true'},files=video).status_code==400
    job=client.post(url,data={'authorized':'true','cast_review':'true'},files=video).json()
    assert job['purpose']=='cast' and job['status']=='queued'
    import json
    from backend.models import Chapter
    with Session() as db:
        db.get(Chapter,chapter).plan=json.dumps({'scenes':[{'id':'s','chapter_id':chapter,'description':'Test','visual_prompt':'Test','segments':[{'kind':'dialogue','speaker':'Ari','text':'A line of dialogue is spoken here.'}]}]});db.commit()
    def fake_transcription(source,output,*,timings):
        with wave.open(str(output),'wb') as wav:
            wav.setnchannels(1);wav.setsampwidth(2);wav.setframerate(16000);wav.writeframes(b'\0\0'*16000*3)
        timings.extend([{'start':0.,'end':2.,'text':'A line of dialogue is spoken here.'}]);return 'A line of dialogue is spoken here.'
    monkeypatch.setattr(transcription,'audio_to_text',fake_transcription)
    monkeypatch.setattr(cast_grouping,'group_speech',lambda audio,timings:{'groups':[{'id':1,'segments':timings}],'ungrouped':[],'truncated':False})
    assert transcription.claim_transcription()==job['id'];transcription.execute_transcription(job['id'])
    review_url=f"/api/video-transcriptions/{job['id']}/cast-review"
    review=client.get(review_url).json();assert review['status']=='completed' and review['result']['groups'][0]['id']==1 and review['suggestions']=={'1':character['id']} and review['assignments']=={}
    with Session() as db:
        saved=db.get(VideoTranscription,job['id']);assert saved.source_path is None;audio=ROOT/saved.cast_audio_path
    assert audio.is_file()
    assign=review_url+'/groups/1'
    assert client.put(assign,json={'character_id':outsider['id']}).status_code==400
    assert client.put(assign,json={'character_id':character['id']}).json()['character_id']==character['id']
    assert client.get(review_url).json()['assignments']=={'1':character['id']}
    with Session() as db:
        c=db.get(Chapter,chapter);plan=json.loads(c.plan);plan['scenes'][0]['segments'][0].update(kind='narration',speaker='Narrator');c.plan=json.dumps(plan);db.commit()
    assert client.get(review_url).json()['suggestions']=={'1':'narrator'}
    assert client.get(review_url).json()['assignments']=={'1':character['id']}  # Existing matches remain untouched.
    assert client.put(assign,json={'character_id':'narrator'}).json()['character_id']=='narrator'
    assert client.get(review_url).json()['assignments']=={'1':'narrator'}
    assert client.put(assign,json={'character_id':None}).status_code==200
    assert client.get(review_url).json()['assignments']=={}
    assert client.put(assign,json={'character_id':0}).status_code==400
    clip=client.get(assign+'/clips/0');assert clip.status_code==200 and clip.content.startswith(b'RIFF')
    assert client.get(assign+'/clips/10').status_code==404
    assert client.delete(f"/api/video-transcriptions/{job['id']}").status_code==204 and not audio.exists()


def test_grouping_makes_provisional_groups_and_leaves_weak_audio_unassigned(tmp_path,monkeypatch):
    from backend.services import cast_grouping
    path=tmp_path/'source.wav'
    with wave.open(str(path),'wb') as wav:
        wav.setnchannels(1);wav.setsampwidth(2);wav.setframerate(16000);wav.writeframes(b'\0\0'*16000*8)
    values=iter([(4.8,7.),(4.82,7.02),(5.6,8.0)])
    monkeypatch.setattr(cast_grouping,'sample_features',lambda *_:next(values))
    rows=[{'start':0.,'end':2.,'text':'first'},{'start':2.,'end':4.,'text':'second'},{'start':4.,'end':6.,'text':'third'},{'start':6.,'end':6.5,'text':'short'}]
    result=cast_grouping.group_speech(path,rows)
    assert [len(g['segments']) for g in result['groups']]==[2,1]
    assert len(result['ungrouped'])==1
