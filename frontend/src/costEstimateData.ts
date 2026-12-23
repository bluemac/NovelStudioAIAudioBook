export type Category={estimated_micros:number|null;status:string;quantity:number|null};
export type Estimate={plan_revision:number;monthly_reserved_micros:number;category_estimates:Record<string,Category>;total_estimate_complete:boolean;partial_planning_total_micros:number;note:string};
const names=['language_model','voice','image','video','sound'];
const object=(value:unknown):value is Record<string,unknown>=>!!value&&typeof value==='object'&&!Array.isArray(value);
const amount=(value:unknown):value is number=>typeof value==='number'&&Number.isSafeInteger(value)&&value>=0;
/** Reject incomplete or internally inconsistent cost information before displaying it. */
export function validCostEstimate(value:unknown,revision:number):value is Estimate {
 if(!object(value)||value.plan_revision!==revision||!amount(value.monthly_reserved_micros)||!amount(value.partial_planning_total_micros)||typeof value.total_estimate_complete!=='boolean'||typeof value.note!=='string'||!object(value.category_estimates))return false;
 const categories=value.category_estimates;
 if(Object.keys(categories).length!==names.length||!names.every(name=>Object.prototype.hasOwnProperty.call(categories,name)))return false;
 let sum=0,known=0;
 for(const name of names){
  const item=categories[name];if(!object(item)||typeof item.status!=='string'||!item.status||!(item.quantity===null||(typeof item.quantity==='number'&&Number.isFinite(item.quantity)&&item.quantity>=0)))return false;
  if(item.estimated_micros!==null){if(!amount(item.estimated_micros))return false;sum+=item.estimated_micros;known++}
 }
 return Number.isSafeInteger(sum)&&sum===value.partial_planning_total_micros&&(known===names.length)===value.total_estimate_complete;
}
