/** Keep an existing recovery request until it has been reviewed. */
export function recoveryTokenFromEvent(key:string,event:{key:string|null;newValue:string|null},storage:Pick<Storage,'getItem'>):string|null {
 if(event.key!==key||!event.newValue||!/^[0-9a-f-]{36}$/.test(event.newValue))return null;
 try{return storage.getItem(key)===event.newValue?event.newValue:null}catch{return null}
}

/** Never intentionally remove a different tab's recovery record. */
export function removeOwnedRecovery(storage:Pick<Storage,'getItem'|'removeItem'>,key:string,token:string):void {
 const current=storage.getItem(key);
 if(current!==null&&current!==token)throw new Error('Another recovery record exists in this browser. Reload and review it before dismissing.');
 if(current===token)storage.removeItem(key);
 if(storage.getItem(key)!==null)throw new Error('Could not clear the recovery record in browser storage.');
}

/** Notify other controls in this tab; native storage events reach only other tabs. */
export function announceRecovery(key:string):void {
 try{window.dispatchEvent(new CustomEvent('novelstudio-recovery',{detail:key}))}catch{}
}
