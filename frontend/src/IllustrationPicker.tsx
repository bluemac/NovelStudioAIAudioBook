import {useState} from 'react';

type ImageAsset={id:number;name:string};
const PAGE_SIZE=12;

/** Browse existing images visually; adding a reference is a separate action. */
export default function IllustrationPicker({pickerId,images,value,onChange,disabled=false}:{pickerId:number;images:ImageAsset[];value:string;onChange:(value:string)=>void;disabled?:boolean}){
 const [query,setQuery]=useState(''),[page,setPage]=useState(0);
 const filtered=images.filter(image=>image.name.toLocaleLowerCase().includes(query.trim().toLocaleLowerCase()));
 const pages=Math.max(1,Math.ceil(filtered.length/PAGE_SIZE)),current=Math.min(page,pages-1);
 const selected=images.find(image=>String(image.id)===value),searchId=`illustration-search-${pickerId}`;
 return <div className="illustration-picker">
  <label htmlFor={searchId}>FIND AN ILLUSTRATION</label>
  <input id={searchId} type="search" placeholder="Filter by name (optional)" value={query} disabled={disabled} onChange={event=>{setQuery(event.target.value);setPage(0)}}/>
  {!filtered.length?<p>{images.length?'No illustrations match your search.':'No illustrations are available. Upload or extract images in Novel workspace.'}</p>:<>
   <p>Tap an image to select it. Showing {current*PAGE_SIZE+1}–{Math.min((current+1)*PAGE_SIZE,filtered.length)} of {filtered.length}.</p>
   <div className="illustration-grid" aria-label="Available illustrations">{filtered.slice(current*PAGE_SIZE,(current+1)*PAGE_SIZE).map(image=><button key={image.id} type="button" className={'illustration-tile'+(value===String(image.id)?' selected':'')} aria-label={`Select ${image.name}`} aria-pressed={value===String(image.id)} disabled={disabled} onClick={()=>onChange(String(image.id))}><img src={`/api/images/${image.id}/file`} alt="" loading="lazy"/><span>{image.name}</span></button>)}</div>
   {pages>1&&<div className="illustration-pages"><button type="button" className="secondary" disabled={disabled||current===0} onClick={()=>setPage(current-1)}>Previous</button><span>Page {current+1} of {pages}</span><button type="button" className="secondary" disabled={disabled||current===pages-1} onClick={()=>setPage(current+1)}>Next</button></div>}
  </>}
  {selected&&<div className="illustration-selection"><p>Selected: {selected.name}</p><img src={`/api/images/${selected.id}/file`} alt={`Selected illustration: ${selected.name}`}/></div>}
 </div>;
}
