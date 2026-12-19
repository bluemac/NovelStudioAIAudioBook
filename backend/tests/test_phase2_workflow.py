"""Offline smoke coverage for the implemented Phase 2 foundations."""
import io
import json
import shutil
import subprocess
import pytest
from PIL import Image
from backend.database.db import Session
from backend.jobs import worker
from backend.models import Job


def test_two_chapter_review_edit_and_render_workflow(client):
    if not (shutil.which(worker.FFMPEG) and shutil.which(worker.FFPROBE) and (shutil.which('espeak-ng') or shutil.which('say'))):
        pytest.skip('FFmpeg, FFprobe, and a local speech engine are required')
    novel=client.post('/api/novels',json={'title':'Two-chapter lantern'}).json()
    base=f"/api/novels/{novel['id']}"
    chapters=[]
    for number,text in [(1,'“Wait,” Mira said.'),(2,'Mira raised a blue lantern.')]:
        chapters.append(client.post(base+'/chapters',json={'number':number,'title':f'Chapter {number}','text':text}).json())
    assert client.post(f"/api/chapters/{chapters[0]['id']}/analyze").status_code==200
    character=client.get(base+'/characters').json()[0]
    assert client.post(f"/api/characters/{character['id']}/aliases",json={'name':'The Wanderer'}).status_code==201
    image=io.BytesIO();Image.new('RGB',(64,64),'#664488').save(image,format='PNG')
    asset=client.post(base+'/images',data={'name':'Lantern portrait'},files={'file':('portrait.png',image.getvalue(),'image/png')}).json()
    reference=client.post(f"/api/characters/{character['id']}/references",json={'image_asset_id':asset['id'],'approved':True,'start_chapter':2}).json()
    assert reference['start_chapter']==2 and reference['approved']
    proposal=client.post(f"/api/chapters/{chapters[1]['id']}/continuity-proposals").json()[0]
    accepted={'category':'object','subject':'Mira','content':'Blue lantern','start_chapter':2,'end_chapter':None}
    assert client.post(f"/api/continuity-proposals/{proposal['id']}/accept",json=accepted).status_code==200
    assert client.get(f"/api/chapters/{chapters[0]['id']}/story-context").json()==[]
    assert any(f['content']=='Blue lantern' for f in client.get(f"/api/chapters/{chapters[1]['id']}/story-context").json())
    assert client.post(f"/api/chapters/{chapters[1]['id']}/analyze").status_code==200
    jobs=[]
    for chapter in chapters:
        path=f"/api/chapters/{chapter['id']}/plan-revisions"
        saved=client.get(path).json();plan=saved['plan']
        plan['scenes'][0]['image_asset_id']=asset['id']
        assert client.put(path,json={'expected_revision':saved['current_revision'],'plan':plan}).status_code==200
        options={'resolution':'preview','max_images':0,'embed_subtitles':True}
        if jobs: options['regenerate_speech']=[{'scene':0,'segment':0}]
        job=client.post(f"/api/chapters/{chapter['id']}/jobs",json=options).json();jobs.append(job)
        with Session() as db:
            record=db.get(Job,job['id']);record.status='running';db.commit()
        worker.execute(job['id'])
        result=client.get(f"/api/jobs/{job['id']}").json()
        assert result['status']=='completed', result['error']
        assert client.get(f"/api/jobs/{job['id']}/files/mp3").status_code==200
        assert client.get(f"/api/jobs/{job['id']}/files/srt").text.strip()
        media=worker.ROOT/'episodes'/str(job['id'])/'episode.mp4'
        probe=subprocess.run([worker.FFPROBE,'-v','error','-show_entries','stream=codec_type','-of','json',str(media)],capture_output=True,text=True,check=True)
        assert {'audio','video','subtitle'} <= {stream['codec_type'] for stream in json.loads(probe.stdout)['streams']}
        subprocess.run([worker.FFMPEG,'-v','error','-i',str(media),'-map','0:v:0','-map','0:a:0','-f','null','-'],capture_output=True,check=True)
