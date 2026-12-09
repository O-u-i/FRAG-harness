import {useEffect,useRef,useState} from 'react';
import {request} from './client';

type Entry={runId:string;tool:string};
type Preview=Entry&{digest:string;bytes:number;payload:string};

export function ReviewPanel({onRunsChanged}:{onRunsChanged:()=>void}) {
 const [queue,setQueue]=useState<Entry[]>(), [preview,setPreview]=useState<Preview>();
 const [confirmed,setConfirmed]=useState(false), [error,setError]=useState(''), [notice,setNotice]=useState('');
 const [queueError,setQueueError]=useState('');
 const [busy,setBusy]=useState(false);
 const revision=useRef<number|undefined>(undefined), refreshRuns=useRef(onRunsChanged);
 refreshRuns.current=onRunsChanged;
 useEffect(()=>{
   let live=true, timer:ReturnType<typeof setTimeout>;
   async function poll(){
     try {
       const data=await request('review-queue');
       if(!live)return;
       setQueue(data.pending);
       setQueueError('');
       setPreview(current=>current&&data.pending.some((item:Entry)=>item.runId===current.runId)?current:undefined);
       if(revision.current!==undefined&&revision.current!==data.revision)refreshRuns.current();
       revision.current=data.revision;
     } catch(e) {if(live){setQueue(undefined);setPreview(undefined);setQueueError((e as Error).message);}}
     if(live)timer=setTimeout(()=>void poll(),900);
   }
   void poll();
   return ()=>{live=false;clearTimeout(timer);};
 },[]);
 async function pick(entry:Entry){
   setBusy(true);setConfirmed(false);setPreview(undefined);setError('');setNotice('');
   try{setPreview(await request('review-preview',{runId:entry.runId}));}
   catch(e){setError((e as Error).message);}
   finally{setBusy(false);}
 }
 async function decide(approve:boolean){
   if(!preview || (approve&&!confirmed))return;
   setBusy(true);setError('');setNotice('');
   try{
     await request('review-decision',{runId:preview.runId,digest:preview.digest,approve});
     setNotice(approve?'Approval recorded. FRAG will recheck this request before returning evidence.':'Review cancelled.');
   }catch(e){setError((e as Error).message);}
   finally{setPreview(undefined);setConfirmed(false);setBusy(false);}
 }
 return <section className="panel review-panel" aria-labelledby="review-heading">
   <div className="section-heading"><h2 id="review-heading">Evidence review</h2>{queue&&<span className="pill">{queue.length} pending</span>}</div>
   {(queueError||error)&&<p role="alert" className="error">{queueError||error}</p>}
   {notice&&<p role="status">{notice}</p>}
   {!queue&&<p className="muted" role="status">{queueError?'Review queue unavailable. Retrying…':'Connecting to the local FRAG Host…'}</p>}
   {queue?.length===0&&!preview&&<p className="muted" role="status">Ready for FRAG calls. Keep this window open while using FRAG in Codex.</p>}
   {!!queue?.length&&<ul className="review-list">{queue.map(entry=><li key={entry.runId}><button type="button" disabled={busy} onClick={()=>void pick(entry)}>{entry.tool} · {entry.runId.slice(0,8)}</button></li>)}</ul>}
   {preview&&<div className="review-payload">
     <p>Review the exact redacted JSON returned to the original tool call. Requests expire within five minutes. FRAG does not identify the selected model or verify receipt.</p>
     <p className="muted">{preview.bytes} / 16384 UTF-8 bytes · SHA-256 <code>{preview.digest}</code></p>
     <pre aria-label="Exact evidence payload" tabIndex={0} dir="ltr">{preview.payload}</pre>
     <label className="check"><input type="checkbox" disabled={busy} checked={confirmed} onChange={event=>setConfirmed(event.target.checked)}/>I checked the selected Codex model and approve this exact evidence for this call.</label>
     <div className="toolbar"><button type="button" className="primary" disabled={!confirmed||busy} onClick={()=>void decide(true)}>Approve exact handoff</button><button type="button" disabled={busy} onClick={()=>void decide(false)}>Cancel request</button></div>
   </div>}
 </section>;
}
