/** Preserve the plan when a number field contains an incomplete or non-finite edit. */
export function numericInputAllowed(input:{value:string;validity?:{badInput:boolean}}, optional=false):boolean {
 if(input.validity?.badInput)return false;
 if(input.value==='')return optional;
 return Number.isFinite(Number(input.value));
}

/** An image-attempt limit is required; a blank is not an approval of zero. */
export function validImageAttemptLimit(value:string):boolean {
 if(value.trim()==='')return false;
 const amount=Number(value);
 return Number.isSafeInteger(amount)&&amount>=0&&amount<=1000;
}

/** Facts need a positive starting chapter and an optional non-earlier end. */
export function validChapterRange(start:string,end:string):boolean {
 const number=(text:string)=>text.trim()!==''&&Number.isSafeInteger(Number(text))&&Number(text)>=1&&Number(text)<=2147483647;
 return number(start)&&(end===''||(number(end)&&Number(end)>=Number(start)));
}
