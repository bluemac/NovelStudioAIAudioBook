/** Reject simultaneous submissions instead of queueing a potentially duplicate request. */
export async function withOptionalCreationLock<T>(name:string,action:()=>Promise<T>):Promise<T>{
 const locks=typeof navigator!=='undefined'?navigator.locks:undefined;
 if(!locks)return action();
 return locks.request(name,{ifAvailable:true},async lock=>{
  if(!lock)throw new Error('Another tab is creating an item. Wait for it to finish and refresh before trying again.');
  return action();
 });
}
