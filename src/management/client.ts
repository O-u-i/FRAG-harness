declare const acquireVsCodeApi: undefined | (()=>{postMessage(message:unknown):void;getState():unknown;setState(state:unknown):void});
const native = (globalThis as typeof globalThis & {chrome?:{webview?:{
  postMessage(message:unknown):void; addEventListener(name:string,handler:(event:MessageEvent)=>void):void;
}}}).chrome?.webview;
export const codexReview = !!native;
const api = typeof acquireVsCodeApi==='function' ? acquireVsCodeApi() : undefined;
// Persist presentation only, never source data, credentials, Runs or drafts.
export const viewState = {read:()=>api?.getState(),write:(preferences:unknown)=>api?.setState({preferences})};
let serial = 0;
const pending = new Map<number,{resolve:(value:any)=>void;reject:(error:Error)=>void;timer?:ReturnType<typeof setTimeout>}>();
function receive({data}:MessageEvent) {
  if(!data || typeof data.id!=='number') return;
  const waiter = pending.get(data.id);
  if (waiter) {
    pending.delete(data.id);clearTimeout(waiter.timer);
    data.error ? waiter.reject(new Error(data.error)) : waiter.resolve(data.value);
  }
}
if(native) native.addEventListener('message', receive);
else if(typeof window!=='undefined') window.addEventListener('message', receive);
export function request(action:string, body:unknown = {}):Promise<any> {
  if(!native&&!api) return Promise.reject(new Error('FRAG_NATIVE_HOST_REQUIRED'));
  const id = ++serial;
  return new Promise((resolve,reject) => {
    // Only time out the retryable status poll, not a human decision or management action.
    const timer = native && action === 'review-queue' ? setTimeout(()=>{
      pending.delete(id);
      reject(new Error('FRAG_REVIEW_QUEUE_TIMEOUT'));
    },5000) : undefined;
    pending.set(id,{resolve,reject,timer});
    try { (native||api)!.postMessage({id,action,body}); }
    catch {pending.delete(id);clearTimeout(timer);reject(new Error('FRAG_NATIVE_HOST_UNAVAILABLE'));}
  });
}
