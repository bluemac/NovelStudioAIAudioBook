import React,{useState} from 'react';
type Image={id:number;name:string};
export default function VideoReferenceImport({novelId,disabled,onChanged}:{novelId:number;disabled:boolean;onChanged:()=>Promise<void>}){
 const [file,setFile]=useState<File|null>(null),[authorized,setAuthorized]=useState(false),[busy,setBusy]=useState(false),[error,setError]=useState(''),[images,setImages]=useState<Image[]>([]),[limit,setLimit]=useState(false);
 async function extract(){
  if(!file||!authorized||busy||disabled)return;
  setBusy(true);setError('');setImages([]);
  try{
   const body=new FormData();body.append('file',file);body.append('authorized','true');body.append('max_frames','120');
   const response=await fetch(`/api/novels/${novelId}/video-reference-frames`,{method:'POST',body});
   const result:unknown=await response.json().catch(()=>null);
   if(!response.ok){const detail=result&&typeof result==='object'&&'detail' in result?(result as {detail?:unknown}).detail:null;throw new Error(typeof detail==='string'?detail:'Frame extraction failed. Refresh the image library before trying again.')}
   if(!result||typeof result!=='object'||!('images' in result)||!Array.isArray(result.images)||!result.images.every((item:Image)=>Number.isSafeInteger(item.id)&&item.id>0&&typeof item.name==='string')||typeof (result as {limit_reached?:unknown}).limit_reached!=='boolean')throw new Error('Frames may have been imported. Refresh the image library before trying again.');
   setImages(result.images as Image[]);setLimit(Boolean((result as {limit_reached?:unknown}).limit_reached));setFile(null);setAuthorized(false);
   try{await onChanged()}catch{setError('Frames were saved, but the library did not refresh. Reload the workspace.')}
  }catch(e){setError(e instanceof TypeError?'The upload may still have completed. Check the image library before trying again.':e instanceof Error?e.message:'Could not extract frames.')}
  finally{setBusy(false)}
 }
 return <details className="panel"><summary>Extract character references from a video</summary>
  <p>Upload an authorized MP4, MOV, MKV, or WebM file, up to 2 GB. The studio samples up to 120 visual frames across the video into this novel's image library. If the video has no readable duration, it samples scene changes and intervals instead. Processing can take several minutes. The upload is temporary, and no audio is extracted or sent to a provider. Local-network HTTP uploads are unencrypted.</p>
  <p>These are candidate frames, not automatically identified characters. Review them, then open Character Studio and add suitable images to each character's reference library for approval. Not every character or appearance is guaranteed to be captured.</p>
  <label htmlFor={`reference-video-${novelId}`}>VIDEO FILE</label><input id={`reference-video-${novelId}`} type="file" accept=".mp4,.mov,.m4v,.mkv,.webm,video/mp4,video/quicktime,video/webm" disabled={busy||disabled} onChange={event=>{setFile(event.currentTarget.files?.[0]||null);setImages([]);setError('')}}/>
  <label className="effect-toggle"><input type="checkbox" checked={authorized} disabled={busy||disabled} onChange={event=>setAuthorized(event.target.checked)}/> I am authorized to use this video and its images.</label>
  <button type="button" disabled={busy||disabled||!authorized||!file||file.size>2*1024*1024*1024} onClick={extract}>{busy?'Extracting frames…':'Extract reference frames'}</button>
  {file&&file.size>2*1024*1024*1024&&<p role="alert">Choose a video no larger than 2 GB.</p>}
  {images.length>0&&<><p role="status">Saved {images.length} frames to the image library.{limit?' The 120-frame limit was reached; some appearances may be missed.':''}</p><div className="grid">{images.map(image=><figure key={image.id}><img src={`/api/images/${image.id}/file`} alt={image.name} loading="lazy" style={{width:'100%',maxWidth:240}}/><figcaption>{image.name}</figcaption></figure>)}</div></>}
  {error&&<p className="error" role="alert">{error}</p>}</details>;
}
