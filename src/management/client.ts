declare const acquireVsCodeApi: undefined | (()=>{postMessage(message:unknown):void;getState():unknown;setState(state:unknown):void});
const native = (globalThis as typeof globalThis & {chrome?:{webview?:{
  postMessage(message:unknown):void; addEventListener(name:string,handler:(event:MessageEvent)=>void):void;
}}}).chrome?.webview;
export const codexReview = !!native;
const api = typeof acquireVsCodeApi==='function' ? acquireVsCodeApi() : undefined;
// Persist presentation only, never source data, credentials, Runs or drafts.
export const viewState = {read:()=>api?.getState(),write:(preferences:unknown)=>api?.setState({preferences})};
let serial = 0;
const pending = new Map<number,{resolve:(value:any)=>void;reject:(error:Error)=>void}>();
function receive({data}:MessageEvent) {
  if(!data || typeof data.id!=='number') return;
  const waiter = pending.get(data.id);
  if (waiter) { pending.delete(data.id); data.error ? waiter.reject(new Error(data.error)) : waiter.resolve(data.value); }
}
if(native) native.addEventListener('message', receive);
else if(typeof window!=='undefined') window.addEventListener('message', receive);
export function request(action:string, body:unknown = {}):Promise<any> {
  if(!native&&!api) return Promise.reject(new Error('FRAG_NATIVE_HOST_REQUIRED'));
  const id = ++serial;
  return new Promise((resolve,reject) => {
    pending.set(id,{resolve,reject});
    try { (native||api)!.postMessage({id,action,body}); }
    catch {pending.delete(id);reject(new Error('FRAG_NATIVE_HOST_UNAVAILABLE'));}
  });
}
