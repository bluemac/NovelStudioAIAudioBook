/** Find a word boundary near the middle, retaining every source character. */
export function segmentSplitIndex(text:string):number|null {
 const midpoint=text.length/2, first=text.search(/\S/u), last=text.trimEnd().length;
 if(first<0)return null;
 let best:number|null=null, distance=Infinity;
 for(const match of text.matchAll(/\s+/gu)) {
  const end=match.index!+match[0].length;
  if(match.index!<=first||end>=last)continue;
  const candidateDistance=Math.abs(end-midpoint);
  if(candidateDistance<distance){best=end;distance=candidateDistance}
 }
 return best;
}

export function splitSegment<T extends {id?:string;text:string;subtitle_text?:string|null;pause_after?:number;start_offset?:number|null}>(segment:T,newId:string):[T,T]|null {
 if(segment.subtitle_text)return null;
 const index=segmentSplitIndex(segment.text);
 if(index===null)return null;
 return [
  {...segment,text:segment.text.slice(0,index),pause_after:0},
  {...segment,id:newId,text:segment.text.slice(index),start_offset:null},
 ];
}
