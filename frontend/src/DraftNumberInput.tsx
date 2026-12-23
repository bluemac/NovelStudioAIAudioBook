import React,{useEffect,useRef,useState} from 'react';

type Common={id?:string;label?:string;draftKey:string;min:number;max:number;step:number;onDraftValidity?:(key:string,invalid:boolean)=>void};
type Props=Common&({optional:true;value:number|null;onCommit:(value:number|null)=>void}|{optional?:false;value:number;onCommit:(value:number)=>void});

/** Keep incomplete numbers local and synchronously report that saves must stop. */
export default function DraftNumberInput(props:Props){
 const {id,label,draftKey,value,min,max,step,onDraftValidity}=props;
 const display=(number:number|null)=>number===null?'':String(number);
 const [text,setText]=useState(display(value)),invalid=useRef(false),focused=useRef(false);
 const notify=useRef(onDraftValidity);notify.current=onDraftValidity;
 useEffect(()=>{if(!focused.current&&!invalid.current)setText(display(value))},[value]);
 useEffect(()=>()=>{if(invalid.current)notify.current?.(draftKey,false)},[draftKey]);
 function change(input:HTMLInputElement){
  const raw=input.value;
  const bad=Boolean(input.validity?.badInput)||(raw===''?!props.optional:!Number.isFinite(Number(raw)));
  setText(raw);invalid.current=bad;notify.current?.(draftKey,bad);
  if(!bad){if(raw===''&&props.optional)props.onCommit(null);else props.onCommit(Number(raw))}
 }
 return <input id={id} aria-label={label} aria-invalid={invalid.current||undefined} title={invalid.current?'Enter a finite number before saving.':undefined} type="number" min={min} max={max} step={step} value={text} onFocus={()=>{focused.current=true}} onBlur={()=>{focused.current=false}} onChange={e=>change(e.currentTarget)}/>;
}
