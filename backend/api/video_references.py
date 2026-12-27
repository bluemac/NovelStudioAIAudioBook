"""Import local video frames as reviewable novel illustrations."""
import asyncio
import hashlib
import tempfile
from pathlib import Path
from fastapi import APIRouter, File, Form, HTTPException, UploadFile
from ..database.db import Session
from ..models import ImageAsset, Novel
from ..services.images import store_image
from ..services.references.video_frames import MAX_VIDEO_BYTES, extract_frames, validate_video_header

router=APIRouter()

@router.post('/api/novels/{novel_id}/video-reference-frames',status_code=201)
async def video_reference_frames(novel_id:int,file:UploadFile=File(...),authorized:bool=Form(...),max_frames:int=Form(default=120,ge=1,le=300)):
    if not authorized:raise HTTPException(400,'Confirm you are authorized to use the video and images.')
    with Session() as db:
        if not db.get(Novel,novel_id):raise HTTPException(404,'Novel not found')
    with tempfile.TemporaryDirectory(prefix='novelstudio-reference-video-') as directory:
        folder=Path(directory);source=folder/'source-video';total=0;header=b''
        with source.open('wb') as out:
            while chunk:=await file.read(1024*1024):
                total+=len(chunk)
                if total>MAX_VIDEO_BYTES:raise HTTPException(413,'Video exceeds the 2 GB upload limit.')
                if len(header)<16:header=(header+chunk)[:16]
                out.write(chunk)
        if not total:raise HTTPException(400,'Video file is empty.')
        container=validate_video_header(file.filename,header)
        frames=await asyncio.to_thread(extract_frames,source,folder,container,max_frames)
        label=Path(file.filename or 'Video').stem.strip()[:150] or 'Video'
        assets=[];seen=set()
        for number,path in enumerate(frames,1):
            digest=hashlib.sha256(path.read_bytes()).digest()
            if digest in seen:continue
            seen.add(digest)
            with path.open('rb') as frame:
                image=UploadFile(file=frame,filename=f'frame-{number}.png')
                image_path=await store_image(novel_id,image)
            assets.append({'name':f'{label} · frame {number:03d}','path':image_path})
        with Session() as db:
            if not db.get(Novel,novel_id):raise HTTPException(404,'Novel not found')
            created=[ImageAsset(novel_id=novel_id,**asset) for asset in assets]
            db.add_all(created);db.commit()
            return {'images':[{'id':item.id,'name':item.name} for item in created],
                    'limit_reached':len(frames)>=max_frames}
