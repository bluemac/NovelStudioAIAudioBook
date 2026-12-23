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
