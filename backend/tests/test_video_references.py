"""Frame import tests simulate FFmpeg; no real video or audio is processed."""
from pathlib import Path
from PIL import Image


def test_video_frame_import_saves_illustrations_without_audio(client,monkeypatch):
    from backend.services.references import video_frames
    calls=[]
    def run(args,**kwargs):
        calls.append(args)
        if '-vf' not in args:
            from types import SimpleNamespace
            return SimpleNamespace(stderr=b'Duration: 00:04:00.00')
        output=Path(args[-1].replace('%04d','0001'))
        Image.new('RGB',(32,24),'blue').save(output,format='PNG')
        output=Path(args[-1].replace('%04d','0002'))
        Image.new('RGB',(32,24),'green').save(output,format='PNG')
    monkeypatch.setattr(video_frames,'ffmpeg_binary',lambda:'synthetic-ffmpeg')
    monkeypatch.setattr(video_frames.subprocess,'run',run)
    novel=client.post('/api/novels',json={'title':'Video references'}).json()
    url=f"/api/novels/{novel['id']}/video-reference-frames"
    video={'file':('episode.mp4',b'\0\0\0\x18ftypisomsynthetic','video/mp4')}
    assert client.post(url,data={'authorized':'false'},files=video).status_code==400
    assert not calls
    response=client.post(url,data={'authorized':'true','max_frames':'2'},files=video)
    assert response.status_code==201,response.text
    result=response.json();assert len(result['images'])==2 and result['limit_reached']
    assert len(calls)==2
    assert all(flag in calls[1] for flag in ('-an','-sn','-dn','-protocol_whitelist'))
    assert calls[1][calls[1].index('-map')+1]=='0:v:0'
    assert 'fps=0.0083333333' in calls[1][calls[1].index('-vf')+1]
    library=client.get(f"/api/novels/{novel['id']}/images").json()
    assert {image['id'] for image in result['images']} <= {image['id'] for image in library}
    assert client.get(f"/api/images/{result['images'][0]['id']}/file").headers['content-type']=='image/png'


def test_video_import_rejects_invalid_format_and_unknown_project(client,monkeypatch):
    from backend.services.references import video_frames
    monkeypatch.setattr(video_frames.subprocess,'run',lambda *args,**kwargs: (_ for _ in ()).throw(AssertionError('must not run')))
    bad={'file':('bad.mp4',b'not a video','video/mp4')}
    assert client.post('/api/novels/999999/video-reference-frames',data={'authorized':'true'},files=bad).status_code==404
    novel=client.post('/api/novels',json={'title':'Invalid video'}).json()
    assert client.post(f"/api/novels/{novel['id']}/video-reference-frames",data={'authorized':'true'},files=bad).status_code==400
