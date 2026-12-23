export type PaidImageEstimate={provider:string;plan_revision:number;image_count:number;image_unit_micros:number;estimated_max_micros:number;monthly_limit_micros:number;monthly_reserved_micros:number;estimate_token:string};

/** Only display an internally consistent estimate for the saved chapter revision. */
export function validPaidImageEstimate(value:unknown,provider:string,revision:number):value is PaidImageEstimate {
 if(!value||typeof value!=='object'||Array.isArray(value))return false;
 const x=value as Record<string,unknown>;
 const count=(v:unknown):v is number=>typeof v==='number'&&Number.isSafeInteger(v)&&v>=0;
 if(x.provider!==provider||x.plan_revision!==revision||!count(x.image_count)||!count(x.image_unit_micros)||!count(x.estimated_max_micros)||!count(x.monthly_limit_micros)||!count(x.monthly_reserved_micros)||typeof x.estimate_token!=='string'||!/^[0-9a-f]{64}$/.test(x.estimate_token))return false;
 return Number.isSafeInteger(x.image_count*x.image_unit_micros)&&x.estimated_max_micros===x.image_count*x.image_unit_micros&&x.monthly_limit_micros>0;
}

export type PaidEpisodeEstimate=Omit<PaidImageEstimate,'monthly_limit_micros'> & {monthly_limit_micros:number|null;paid_required:boolean;voice_estimated_micros:number;voice_segment_count:number;video_estimated_micros:number;estimated_paid_total_micros:number};
export function validPaidEpisodeEstimate(value:unknown,provider:string,revision:number):value is PaidEpisodeEstimate {
 if(!value||typeof value!=='object'||Array.isArray(value))return false;
 const x=value as Record<string,unknown>;
 const count=(v:unknown):v is number=>typeof v==='number'&&Number.isSafeInteger(v)&&v>=0;
 if(x.provider!==provider||x.plan_revision!==revision||!count(x.image_count)||!count(x.image_unit_micros)||!count(x.estimated_max_micros)||!count(x.voice_estimated_micros)||!count(x.voice_segment_count)||!count(x.video_estimated_micros)||!count(x.estimated_paid_total_micros)||!count(x.monthly_reserved_micros)||typeof x.paid_required!=='boolean'||typeof x.estimate_token!=='string'||!/^[0-9a-f]{64}$/.test(x.estimate_token))return false;
 if(x.paid_required ? !count(x.monthly_limit_micros)||x.monthly_limit_micros===0 : x.monthly_limit_micros!==null)return false;
 if((x.voice_segment_count===0)!==(x.voice_estimated_micros===0))return false;
 if(!x.paid_required&&(x.estimated_paid_total_micros!==0||['runpod','openai'].includes(provider)))return false;
 const total=x.estimated_max_micros+x.voice_estimated_micros+x.video_estimated_micros;
 return Number.isSafeInteger(x.image_count*x.image_unit_micros)&&x.estimated_max_micros===x.image_count*x.image_unit_micros&&Number.isSafeInteger(total)&&x.estimated_paid_total_micros===total;
}
