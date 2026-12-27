import {isUncertainMutation,UncertainMutationError} from './actionResult';
import {withOptionalCreationLock} from './creationLock';

/** Only operation IDs and scopes are stored; chapter and project text stay out of browser storage. */
export type PendingCreation={token:string;scope:string};
export type StorageLike={getItem:(key:string)=>string|null;setItem:(key:string,value:string)=>void};
export const PENDING_CREATION_KEY='novelstudio.pending-creations.v1';
const STORAGE_KEY=PENDING_CREATION_KEY;
const UUID=/^[0-9a-f]{8}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{12}$/i;

export function newCreationToken():string {
 try {return globalThis.crypto.randomUUID()} catch {throw new Error('The browser cannot generate a creation recovery key. No request was sent.')}
}

export function readPendingCreations(storage:StorageLike):Record<string,PendingCreation> {
 const raw=storage.getItem(STORAGE_KEY);
 if(raw===null)return {};
 let value:unknown;
 try {value=JSON.parse(raw)} catch {throw new Error('Saved creation recovery data is invalid')}
 if(!value||typeof value!=='object'||Array.isArray(value))throw new Error('Saved creation recovery data is invalid');
 const entries=Object.entries(value);
 if(entries.length>100)throw new Error('Saved creation recovery data is invalid');
 const result:Record<string,PendingCreation>={};
 for(const [label,entry] of entries){
  const retry=/^reference-retry:([1-9][0-9]*):([1-9][0-9]*)$/.exec(label);
  if(label.length>64||(!/^(novel|chapter:[1-9][0-9]*|reference:[1-9][0-9]*|recurring:[1-9][0-9]*|episode-retry:[1-9][0-9]*|episode-job:[1-9][0-9]*)$/.test(label)&&!retry)||!entry||typeof entry!=='object'||Array.isArray(entry))throw new Error('Saved creation recovery data is invalid');
  if(label!=='novel'&&!retry&&!Number.isSafeInteger(Number(label.split(':')[1])))throw new Error('Saved creation recovery data is invalid');
  const item=entry as Record<string,unknown>;
  if(typeof item.token!=='string'||!UUID.test(item.token)||typeof item.scope!=='string'||
     !(label==='novel'?item.scope==='novel':retry?Number.isSafeInteger(Number(retry[1]))&&Number.isSafeInteger(Number(retry[2]))&&item.scope===`reference-retry:${retry[2]}`:label.startsWith('reference:')?item.scope===label.replace('reference:','reference-job:'):item.scope===label||item.scope===label.replace('chapter:','chapter-batch:')))
   throw new Error('Saved creation recovery data is invalid');
  result[label]={token:item.token,scope:item.scope};
 }
 return result;
}

export function beginPendingCreation(storage:StorageLike,label:string,scope:string,token:string) {
 const pending=readPendingCreations(storage);
 if(pending[label])throw new Error('A previous creation needs recovery before retrying');
 const next={...pending,[label]:{token,scope}};
 // Validate before writing; the write must succeed before the request starts.
 const raw=JSON.stringify(next);
 readPendingCreations({getItem:()=>raw,setItem:()=>{}});
 storage.setItem(STORAGE_KEY,raw);
 notifyPendingCreations();
}

export function clearPendingCreation(storage:StorageLike,label:string,token:string) {
 const pending=readPendingCreations(storage);
 if(!pending[label]||pending[label].token!==token)throw new Error('The saved creation operation changed; refresh before continuing');
 delete pending[label];
 storage.setItem(STORAGE_KEY,JSON.stringify(pending));
 notifyPendingCreations();
}

/** Native storage events reach other tabs; notify this tab separately. */
function notifyPendingCreations() {
 try {if(typeof window!=='undefined')window.dispatchEvent(new Event('novelstudio-pending-creations'))} catch {}
}

export function watchPendingCreations(target:Window,refresh:()=>void):()=>void {
 const onStorage=(event:StorageEvent)=>{if(event.key===STORAGE_KEY||event.key===null)refresh()};
 target.addEventListener('storage',onStorage);
 target.addEventListener('novelstudio-pending-creations',refresh);
 return ()=>{target.removeEventListener('storage',onStorage);target.removeEventListener('novelstudio-pending-creations',refresh)};
}

export async function inspectPendingCreation(
 storage:StorageLike,label:string,
 load:(token:string)=>Promise<{status:number;data:unknown}>
):Promise<{pending:PendingCreation;resourceIds:number[]|null;unverifiable?:boolean}|null> {
 const pending=readPendingCreations(storage)[label];
 if(!pending)return null;
 const response=await load(pending.token);
 if(response.status===404){
  if(!response.data||typeof response.data!=='object'||(response.data as Record<string,unknown>).code!=='receipt_not_found')
   throw new Error('The creation receipt response was invalid; keep the operation pending');
  return {pending,resourceIds:null};
 }
 if(response.status===410){
  if(!response.data||typeof response.data!=='object'||(response.data as Record<string,unknown>).code!=='receipt_unverifiable')
   throw new Error('The creation receipt response was invalid; keep the operation pending');
  return {pending,resourceIds:null,unverifiable:true};
 }
 if(response.status!==200||!response.data||typeof response.data!=='object')throw new Error('Could not check the creation receipt');
 const receipt=response.data as Record<string,unknown>;
 if(receipt.status==='abandoned'&&receipt.scope===pending.scope&&Array.isArray(receipt.resource_ids)&&receipt.resource_ids.length===0)
  return {pending,resourceIds:[]};
 if(receipt.status!=='committed'||receipt.scope!==pending.scope||!Array.isArray(receipt.resource_ids)||
    receipt.resource_ids.length<1||receipt.resource_ids.length>20||
    !receipt.resource_ids.every(id=>Number.isSafeInteger(id)&&id>0)||
    new Set(receipt.resource_ids).size!==receipt.resource_ids.length||
    ((pending.scope==='novel'||pending.scope.startsWith('reference-job:')||pending.scope.startsWith('reference-retry:')||pending.scope.startsWith('recurring:')||pending.scope.startsWith('episode-retry:')||pending.scope.startsWith('episode-job:'))&&receipt.resource_ids.length!==1))
  throw new Error('The creation receipt was invalid; keep the operation pending');
 return {pending,resourceIds:receipt.resource_ids as number[]};
}

/** Reserve the key on the backend before allowing a new attempt. */
export async function cancelPendingCreation(storage:StorageLike,label:string,abandon:(token:string,scope:string)=>Promise<unknown>,expectedToken?:string) {
 const pending=readPendingCreations(storage)[label];
 if(!pending)throw new Error('The pending operation changed; refresh the page');
 if(expectedToken!==undefined&&pending.token!==expectedToken)throw new Error('The pending operation changed; check it again before cancelling');
 const result=await abandon(pending.token,pending.scope);
 if(!result||typeof result!=='object')throw new Error('Could not confirm cancellation; keep the operation pending');
 const receipt=result as Record<string,unknown>;
 if(receipt.status!=='abandoned'||receipt.scope!==pending.scope||!Array.isArray(receipt.resource_ids)||receipt.resource_ids.length!==0)
  throw new Error('Could not confirm cancellation; keep the operation pending');
 clearPendingCreation(storage,label,pending.token);
}

/** Called only after the user has manually reviewed an unverifiable operation. */
export async function resolveUnverifiedCreation(storage:StorageLike,label:string,resolve:(token:string,scope:string)=>Promise<unknown>,expectedToken?:string) {
 const pending=readPendingCreations(storage)[label];
 if(!pending)throw new Error('The pending operation changed; refresh the page');
 if(expectedToken!==undefined&&pending.token!==expectedToken)throw new Error('The pending operation changed; check it again before releasing');
 const result=await resolve(pending.token,pending.scope);
 if(!result||typeof result!=='object')throw new Error('Could not confirm resolution; keep the operation pending');
 const receipt=result as Record<string,unknown>;
 if(receipt.status!=='abandoned'||receipt.scope!==pending.scope||!Array.isArray(receipt.resource_ids)||receipt.resource_ids.length!==0)
  throw new Error('Could not confirm resolution; keep the operation pending');
 clearPendingCreation(storage,label,pending.token);
}

/** Persist the operation key before dispatch and keep it whenever the result is uncertain. */
export async function submitPersistedCreation<T>(
 storage:StorageLike, label:string, scope:string, token:string,
 submit:(token:string)=>Promise<T>, onUncertain:()=>void
):Promise<T> {
 // One lock protects the shared recovery map across tabs.
 return withOptionalCreationLock('novelstudio.creation-recovery.v1',()=>
  submitWithRecovery(storage,label,scope,token,submit,onUncertain));
}

async function submitWithRecovery<T>(
 storage:StorageLike, label:string, scope:string, token:string,
 submit:(token:string)=>Promise<T>, onUncertain:()=>void
):Promise<T> {
 try {beginPendingCreation(storage,label,scope,token)}
 catch {throw new Error('Could not save the creation recovery key. No request was sent; reload the page or check browser storage.')}
 try {
  const result=await submit(token);
  try {clearPendingCreation(storage,label,token)}
  catch {throw new UncertainMutationError('Creation completed, but its recovery key could not be cleared. Refresh and check before continuing.')}
  return result;
 } catch(error) {
  if(isUncertainMutation(error)){onUncertain();throw error}
  try {clearPendingCreation(storage,label,token)}
  catch {onUncertain();throw new UncertainMutationError('The creation was rejected, but its recovery key could not be cleared. Refresh and check before continuing.')}
  throw error;
 }
}
