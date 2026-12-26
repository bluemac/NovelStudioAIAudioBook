"""Terminal job states close progress streams without a live server."""
from backend.database.db import Session
from backend.models import Job


def test_archived_job_progress_stream_closes(client):
    novel=client.post('/api/novels',json={'title':'Archived progress'}).json()
    chapter=client.post(f"/api/novels/{novel['id']}/chapters",json={'number':1,'title':'One','text':'The lantern glowed.'}).json()
    with Session() as db:
        job=Job(chapter_id=chapter['id'],status='archived',stage='Output removed')
        db.add(job);db.commit();job_id=job.id
    with client.websocket_connect(f'/api/ws/jobs/{job_id}') as socket:
        assert socket.receive_json()['status']=='archived'
        assert socket.receive()['type']=='websocket.close'


def test_progress_socket_excludes_job_snapshots_and_private_configuration(client):
    novel=client.post('/api/novels',json={'title':'Progress privacy'}).json()
    chapter=client.post(f"/api/novels/{novel['id']}/chapters",json={'number':1,'title':'One','text':'A light shone.'}).json()
    with Session() as db:
        job=Job(chapter_id=chapter['id'],status='completed',stage='Complete',progress=100,
                plan_snapshot='fiction that should not be sent on progress sockets',image_config='private fixture')
        db.add(job);db.commit();job_id=job.id
    with client.websocket_connect(f'/api/ws/jobs/{job_id}') as socket:
        state=socket.receive_json()
        assert set(state)=={'id','chapter_id','status','stage','progress','error','scheduled_at'}
        assert state['id']==job_id and state['chapter_id']==chapter['id'] and state['progress']==100
        assert socket.receive()['type']=='websocket.close'
