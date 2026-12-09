import { afterEach, beforeEach, expect, test, vi } from 'vitest';
let listener:(event:{data:unknown})=>void;
const sent:unknown[]=[];
beforeEach(()=>{
 vi.resetModules();sent.length=0;
 vi.stubGlobal('window',{addEventListener:(_name:string,fn:typeof listener)=>{listener=fn;}});
 vi.stubGlobal('acquireVsCodeApi',()=>({postMessage:(message:unknown)=>sent.push(message)}));
});
afterEach(()=>{vi.useRealTimers();vi.unstubAllGlobals();});
test('management requests correlate out-of-order replies and expose backend rejection',async()=>{
 const {request}=await import('./client');
 const first=request('overview'),second=request('source-build',{sourceId:'kb'});
 expect(sent).toEqual([{id:1,action:'overview',body:{}},{id:2,action:'source-build',body:{sourceId:'kb'}}]);
 listener({data:{id:2,value:{state:'ready'}}});
 expect(await second).toEqual({state:'ready'});
 const rejected=expect(first).rejects.toThrow('POLICY_REJECTED');
 listener({data:{id:1,error:'POLICY_REJECTED'}});await rejected;
 listener({data:{id:2,value:{state:'stale'}}}); // Duplicate/unknown replies cannot alter a settled request.
});
test('native Review transport accepts only native message replies and sends no credential',async()=>{
 let reply:typeof listener;
 vi.stubGlobal('chrome',{webview:{postMessage:(message:unknown)=>sent.push(message),addEventListener:(_name:string,fn:typeof listener)=>{reply=fn;}}});
 vi.stubGlobal('acquireVsCodeApi',undefined);
 const {codexReview,request,viewState}=await import('./client');
 expect(codexReview).toBe(true);
 expect(viewState.read()).toBeUndefined();
 const first=request('review-preview',{runId:'synthetic'});
 expect(sent).toEqual([{id:1,action:'review-preview',body:{runId:'synthetic'}}]);
 reply!({data:{id:1,value:{payload:'synthetic payload'}}});
 expect(await first).toEqual({payload:'synthetic payload'});
});
test('an unanswered Review queue poll expires without expiring a human decision',async()=>{
 vi.useFakeTimers();
 let reply:typeof listener;
 vi.stubGlobal('chrome',{webview:{postMessage:(message:unknown)=>sent.push(message),addEventListener:(_name:string,fn:typeof listener)=>{reply=fn;}}});
 const {request}=await import('./client');
 const timedOut=expect(request('review-queue')).rejects.toThrow('FRAG_REVIEW_QUEUE_TIMEOUT');
 const decision=request('review-decision',{runId:'synthetic',approve:false});
 await vi.advanceTimersByTimeAsync(5000);
 await timedOut;
 const retry=request('review-queue');
 reply!({data:{id:1,value:{pending:['stale'],revision:0}}});
 reply!({data:{id:3,value:{pending:[],revision:1}}});
 reply!({data:{id:2,value:{recorded:true}}});
 expect(await retry).toEqual({pending:[],revision:1});
 expect(await decision).toEqual({recorded:true});
 expect(vi.getTimerCount()).toBe(0);
});
