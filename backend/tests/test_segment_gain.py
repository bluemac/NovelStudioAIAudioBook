import shutil
import wave
import pytest
from backend.database.db import Session
from backend.models import Job
from backend.jobs import worker


def test_segment_gain_affects_only_selected_speech(client):
    if not (shutil.which(worker.FFMPEG) and shutil.which(worker.FFPROBE) and (shutil.which('espeak-ng') or shutil.which('say'))):
        pytest.skip('FFmpeg, FFprobe, and a local speech engine are required')
    novel=client.post('/api/novels',json={'title':'Segment gain'}).json()
    chapter=client.post(f"/api/novels/{novel['id']}/chapters",json={'title':'One','number':1,'text':'“Run,” Mira said.'}).json()
    plan=client.post(f"/api/chapters/{chapter['id']}/analyze").json()
    assert len(plan['scenes'][0]['segments'])>=2
    plan['scenes'][0]['segments'][0]['volume']=0
    path=f"/api/chapters/{chapter['id']}/plan"
    assert client.put(path,json=plan).status_code==200
    invalid=plan.copy()
    import copy
    invalid=copy.deepcopy(plan);invalid['scenes'][0]['segments'][0]['volume']=2.1
    assert client.put(path,json=invalid).status_code==422
    job=client.post(f"/api/chapters/{chapter['id']}/jobs",json={'resolution':'preview'}).json()
    with Session() as db:
        record=db.get(Job,job['id']);record.status='running';db.commit()
    worker.execute(job['id'])
    result=client.get(f"/api/jobs/{job['id']}").json()
    assert result['status']=='completed',result['error']
    timeline=client.get(f"/api/jobs/{job['id']}/timeline").json()['scenes'][0]['speech']
    assert timeline[0]['id'] == plan['scenes'][0]['segments'][0]['id']
    with wave.open(str(worker.ROOT/'episodes'/str(job['id'])/'scene-0000.wav'),'rb') as audio:
        rate=audio.getframerate()
        def read(item):
            audio.setpos(round(item['start']*rate))
            return audio.readframes(max(1,round((item['end']-item['start'])*rate)-4))
        assert not any(read(timeline[0]))
        assert any(read(timeline[1]))
