export type PaidAnimationApproval={mode:'cinematic'|'full';seconds:number;budgetMicros:number};
export function isPaidVideoProvider(provider:string|undefined):boolean {
 return provider==='runpod_hailuo'||provider==='runway_kling';
}
export function addPaidAnimationEstimate(params:URLSearchParams,provider:string|undefined,approval:PaidAnimationApproval|null):void {
 if(!approval||!isPaidVideoProvider(provider))return;
 params.set('animation_mode',approval.mode);
 params.set('max_animated_seconds',String(approval.seconds));
 params.set('max_animation_cost_micros',String(approval.budgetMicros));
}
