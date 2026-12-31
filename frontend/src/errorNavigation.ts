/** Map known errors to existing controls; unknown errors use their own form or section. */
export type ErrorTarget = {kind:'animation'|'cost'|'settings'|'plan'|'scene'|'local'; label:string};
export function errorTarget(message:string):ErrorTarget {
  const text=message.toLowerCase();
  // Uncertain paid requests must be reviewed where they occurred, never retried automatically.
  if (/uncertain|may be billable|may have (completed|started)|provider history|recovery/.test(text))
    return {kind:'local',label:'Review this request'};
  if (/animation allocation|animation.*allocat|allocat.*animation/.test(text))
    return {kind:'animation',label:'Go to animation allocation'};
  if (/provider|credential|api key|endpoint|backend configuration|model configuration|model.*settings/.test(text))
    return {kind:'settings',label:'Review provider settings'};
  if (/monthly.*(budget|limit|reservation)|budget.*(limit|exceed)|cost estimate|estimate.*(cost|budget|approv)|spending.*limit/.test(text))
    return {kind:'cost',label:'Review the cost and budget'};
  if (/save.*plan|plan.*(changed|revision|save)|unsaved.*plan|discard.*plan/.test(text))
    return {kind:'plan',label:'Review the saved plan'};
  if (/scene|illustration|visual prompt|animation direction|sound cue|speech segment/.test(text))
    return {kind:'scene',label:'Review the scene inspector'};
  return {kind:'local',label:'Review this section'};
}

/** Add keyboard-accessible navigation to displayed errors without changing React-owned content. */
export function installErrorNavigation(root:HTMLElement):()=>void {
  const selector='.error,[role="alert"]';
  let timer:number|undefined;
  const original=new WeakMap<HTMLElement,{tabindex:string|null;role:string|null;label:string|null;live:string|null}>();
  function scan(){
    root.querySelectorAll<HTMLElement>(selector).forEach(element=>{
      if(element.closest('[data-error-navigation-ignore]')||element.matches('input,select,textarea,button,a'))return;
      const text=element.textContent?.trim()||'';if(!text)return;
      let target=errorTarget(text);
      const required:Partial<Record<ErrorTarget['kind'],string>>={animation:'#animation-planner',cost:'#episode-cost-review',settings:'#provider-preferences',plan:'#episode-plan-save',scene:'.production-inspector'};
      const canOpenSettings=target.kind==='settings'&&Array.from(document.querySelectorAll<HTMLButtonElement>('button.nav')).some(button=>button.textContent?.includes('Settings'));
      if(target.kind!=='local'&&!document.querySelector(required[target.kind]||'')&&!canOpenSettings)target={kind:'local',label:'Review this section'};
      if(!original.has(element))original.set(element,{tabindex:element.getAttribute('tabindex'),role:element.getAttribute('role'),label:element.getAttribute('aria-label'),live:element.getAttribute('aria-live')});
      element.dataset.errorGuide=target.label;
      element.dataset.errorTarget=target.kind;
      element.tabIndex=0;
      const existingRole=original.get(element)?.role;
      if(!existingRole)element.setAttribute('role','link');
      element.setAttribute('aria-label',`${text} ${target.label}. Press Enter to open.`);
    });
  }
  function openDetails(element:HTMLElement){
    let parent:HTMLElement|null=element;
    while(parent){if(parent instanceof HTMLDetailsElement)parent.open=true;parent=parent.parentElement}
  }
  function destination(element:HTMLElement,kind:ErrorTarget['kind']):HTMLElement|null {
    const fixed:Partial<Record<ErrorTarget['kind'],string>>={animation:'#animation-planner',cost:'#episode-cost-review',settings:'#provider-preferences',plan:'#episode-plan-save',scene:'.production-inspector'};
    if(kind!=='local')return document.querySelector<HTMLElement>(fixed[kind]||'');
    const region=element.closest<HTMLElement>('form,section,.panel,.production-inspector,.production-studio');
    if(!region)return element.parentElement;
    return region.querySelector<HTMLElement>('[aria-invalid="true"],input:invalid,select:invalid,textarea:invalid') ||
      region.querySelector<HTMLElement>('input:not([disabled]),select:not([disabled]),textarea:not([disabled])') || region;
  }
  function navigate(element:HTMLElement){
    const kind=element.dataset.errorTarget as ErrorTarget['kind'];
    if(kind==='settings'&&!document.querySelector('#provider-preferences')){
      const navigation=Array.from(document.querySelectorAll<HTMLButtonElement>('button.nav')).find(button=>button.textContent?.includes('Settings'));
      navigation?.click();
      // Existing navigation guards may prevent leaving unsaved work.
      window.requestAnimationFrame(()=>window.requestAnimationFrame(()=>go(element,kind)));
    }else go(element,kind);
  }
  function go(element:HTMLElement,kind:ErrorTarget['kind']){
    const target=destination(element,kind);if(!target)return;
    if(kind==='settings' && target.closest('[hidden]')){
      document.dispatchEvent(new CustomEvent('novelstudio:settings-tab',{detail:'providers'}));
      window.requestAnimationFrame(()=>window.requestAnimationFrame(()=>{
        const revealed=destination(element,kind);if(!revealed||revealed.closest('[hidden]'))return;
        openDetails(revealed);revealed.scrollIntoView({behavior:'smooth',block:'center'});
        revealed.querySelector<HTMLElement>('input:not([disabled]),select:not([disabled]),button:not([disabled])')?.focus({preventScroll:true});
      }));return;
    }
    if(target.closest('[hidden]') && ['animation','cost','plan','scene'].includes(kind)){
      const tab=kind==='animation'||kind==='cost'?'render':'edit';
      document.dispatchEvent(new CustomEvent('novelstudio:studio-tab',{detail:tab}));
      window.requestAnimationFrame(()=>window.requestAnimationFrame(()=>{
        const revealed=destination(element,kind);if(!revealed||revealed.closest('[hidden]'))return;
        openDetails(revealed);revealed.scrollIntoView({behavior:'smooth',block:'center'});
        const focus=revealed.matches('input,select,textarea,button,a,summary')?revealed:revealed.querySelector<HTMLElement>('summary,input:not([disabled]),select:not([disabled]),textarea:not([disabled]),button:not([disabled])');
        (focus||revealed).focus({preventScroll:true});
      }));return;
    }
    openDetails(target);
    target.scrollIntoView({behavior:'smooth',block:'center'});
    const focus=target.matches('input,select,textarea,button,a,summary')?target:target.querySelector<HTMLElement>('summary,input:not([disabled]),select:not([disabled]),textarea:not([disabled]),button:not([disabled])');
    if(focus)focus.focus({preventScroll:true});else {if(!target.hasAttribute('tabindex'))target.setAttribute('tabindex','-1');target.focus({preventScroll:true})}
  }
  const click=(event:MouseEvent)=>{
    const source=event.target as Element|null;if(!source||source.closest('button,a,input,select,textarea'))return;
    const element=source.closest<HTMLElement>(selector);if(element?.dataset.errorGuide)navigate(element);
  };
  const key=(event:KeyboardEvent)=>{
    if(event.key!=='Enter'&&event.key!==' ')return;
    const element=event.target as HTMLElement;if(!element.matches(selector)||!element.dataset.errorGuide)return;
    event.preventDefault();navigate(element);
  };
  root.addEventListener('click',click);root.addEventListener('keydown',key);
  const observer=new MutationObserver(()=>{window.clearTimeout(timer);timer=window.setTimeout(scan,0)});
  observer.observe(root,{subtree:true,childList:true,characterData:true});scan();
  return()=>{observer.disconnect();window.clearTimeout(timer);root.removeEventListener('click',click);root.removeEventListener('keydown',key);
    root.querySelectorAll<HTMLElement>('[data-error-guide]').forEach(element=>{const prev=original.get(element);delete element.dataset.errorGuide;delete element.dataset.errorTarget;if(!prev)return;for(const [name,value] of Object.entries({'tabindex':prev.tabindex,'role':prev.role,'aria-label':prev.label,'aria-live':prev.live}))value===null?element.removeAttribute(name):element.setAttribute(name,value)});
  };
}
