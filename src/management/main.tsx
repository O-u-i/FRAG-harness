import { useEffect, useRef, useState } from 'react';
import { createRoot } from 'react-dom/client';
import './styles.css';
import { MemoryPanel, type Memory } from './memory';
import { FinanceCoreFields, draftFcSource, validateFcSelection, type FcCatalog, type FcSelection } from './finance-core';
import { RunCard, formatLocalTime, type Run } from './runs';
import { WorkflowReceipts, type WorkflowReceipt } from './workflows';
import { codexReview, request, viewState } from './client';
import { Help } from './help';
import { Icon } from './icons';
import { defaultPreferences, normalizePreferences, type Preferences } from './preferences';
import { LocationsPanel } from './locations';
import { OperationResult } from './operation-result';
import { ReviewPanel } from './review';
import { BrandMark } from './brand-mark';

type Source = {id:string;kind:'local'|'fc';root:string|null;excludedPaths:string[];includedPaths?:string[]|null;enabled:boolean;approved:true;revision:number;selectedMemory:{memoryId:string;version:number}[];confirmedPlans?:{relativePath:string;revision:string}[];fcSelection?:FcSelection|null};
type Overview = {version:string;sources:Source[];runs:Run[];memory:Memory[];fcState:string;workflowReceipts:WorkflowReceipt[]};
type Page = 'settings'|'runs'|'memory';
const blank:Source = {id:'kb',kind:'local',root:'',excludedPaths:[],enabled:true,approved:true,revision:0,selectedMemory:[]};
const blankFC:Source = {...blank,id:'finance-core',kind:'fc',root:null};
const initialCatalog = (window as Window & {FRAG_INITIAL_FC?:FcCatalog|null}).FRAG_INITIAL_FC ?? undefined;
function savedPreferences() {try {return normalizePreferences((viewState.read() as {preferences?:unknown})?.preferences);} catch {return defaultPreferences;}}
function App() {
  const [preferences,setPreferences] = useState<Preferences>(savedPreferences);
  const [page,setPage] = useState<Page>((window as Window & {FRAG_INITIAL_PAGE?:Page}).FRAG_INITIAL_PAGE || 'settings');
  const [appearance,setAppearance] = useState(false);
  const [data,setData] = useState<Overview>();
  const pendingFC = useRef<{catalog?:FcCatalog}|undefined>(
    (window as Window & {FRAG_INITIAL_SOURCE_ID?:string}).FRAG_INITIAL_SOURCE_ID==='finance-core' ? {catalog:initialCatalog} : undefined);
  const [source,setSource] = useState<Source>(pendingFC.current ? blankFC : blank);
  const [fcCatalog,setFcCatalog] = useState<FcCatalog>();
  const [approved,setApproved] = useState(false);
  const [result,setResult] = useState<unknown>();
  const [operationResult,setOperationResult] = useState<{action:string;value:any;label?:string}>();
  const [error,setError] = useState('');
  const [notice,setNotice] = useState('');
  const [busy,setBusy] = useState(false);
  const [refreshedAt,setRefreshedAt] = useState('');
  const [runQuery,setRunQuery] = useState('');
  const [runSearch,setRunSearch] = useState(false);
  const [runStatus,setRunStatus] = useState('all');
  const refreshSequence = useRef(0);
  const pageRevision = useRef(0);
  const runSearchButton = useRef<HTMLButtonElement>(null);
  const preferenceRevision = useRef(0);
  const preferenceWrites = useRef<Promise<unknown>>(Promise.resolve());
  function openConnection(catalog?:FcCatalog) {
    // The prior catalog must not remain usable while the new overview is pending or fails.
    pendingFC.current={catalog};
    setFcCatalog(undefined);setApproved(false);
  }
  async function refresh() {
    const sequence = ++refreshSequence.current;
    try {
      const value:Overview = await request('overview');
      if (sequence!==refreshSequence.current) return;
      setData(value);setRefreshedAt(new Date().toISOString());
      const catalog=pendingFC.current ? pendingFC.current.catalog : fcCatalog;
      const staleApproval=value.fcState==='connected_selection_required' && catalog?.approvalCurrent;
      if (value.fcState==='connection_required'||value.fcState==='not_installed_or_disabled'||staleApproval) {
        pendingFC.current=undefined;setFcCatalog(undefined);
        if (staleApproval) {
          setApproved(false);setNotice('Connection changed. Check the saved connection before selecting records.');
        }
      } else if(pendingFC.current) {
        setFcCatalog(catalog);
        chooseFC(value,catalog,'connection');
        if(catalog) setNotice(catalog.approvalCurrent ? 'Connection verified. Review the current grant before changing your selection.' : 'Connection verified. Select and save your FRAG scope.');
      }
    } catch (e) {if(sequence===refreshSequence.current) {pendingFC.current=undefined;throw e;}}
  }
  function showPage(value:Page) {
    pageRevision.current++;
    setPage(value);setResult(undefined);setOperationResult(undefined);setApproved(false);
    void refresh().catch(e=>setError(e.message));
  }
  async function perform(action:string,body:unknown) {
    const revision=pageRevision.current;
    setBusy(true);setError('');setNotice('');setResult(undefined);setOperationResult(undefined);
    try {
      const value=action==='overview'?undefined:await request(action,body);
      if(revision===pageRevision.current) setResult(value);
      // Index state and read-only Memory results are not part of overview.
      if(['source-status','source-build','memory-recommend','memory-versions'].includes(action)) {
        if(revision===pageRevision.current) setOperationResult({action,value,label:(body as {sourceId?:string}).sourceId});
        return value;
      }
      if(action==='source-save') {
        setSource(value);setNotice('Authorization saved.');
        if(value.kind==='fc') {
          // Keep the saved revision and its approval together even if the next overview fails.
          setData(current=>current && {...current,sources:[...current.sources.filter(item=>item.kind!=='fc'),value]});
          setFcCatalog(current=>current && current===fcCatalog ? {...current,approvalCurrent:value.enabled} : current);
        }
      }
      if(action.startsWith('fc-connection-')) {
        if(value.cancelled) return value;
        openConnection(value);
      }
      await refresh();
      if(action==='plan-confirm') setNotice('Plan revision confirmed. Search again, then Read with requireCompletePlan: true.');
      return value;
    } catch(e) {
      if(action==='fc-connection-check') {setFcCatalog(undefined);setApproved(false);}
      setError(e instanceof Error?e.message:'LOCAL_OPERATION_FAILED');
    }
    finally {setBusy(false);}
  }
  useEffect(()=>{document.documentElement.dataset.theme=preferences.theme;document.documentElement.dataset.density=preferences.density;
    document.documentElement.dataset.motion=preferences.motion?'on':'off';viewState.write(preferences);},[preferences]);
  useEffect(()=>{const revision=preferenceRevision.current;void request('ui-preferences-read').then(value=>{if(revision===preferenceRevision.current)setPreferences(normalizePreferences(value));}).catch(()=>{});void refresh().catch(e=>setError(e.message));
    return ()=>{refreshSequence.current++;};
  },[]);
  // VS Code can invalidate Runs after connection import. Its refresh must
  // check the current approval, not the empty catalog captured at mount.
  useEffect(()=>{
    if(codexReview) return;
    const listener=({data:message}:MessageEvent)=>{
      if(!message) return;
      if(['settings','runs','memory'].includes(message.page)) {
        if(message.sourceId==='finance-core') openConnection(message.fcCatalog);
        showPage(message.page);
      }
      else if(message.type==='runsChanged') void refresh().catch(e=>setError(e.message));
    };
    window.addEventListener('message',listener);return ()=>window.removeEventListener('message',listener);
  },[fcCatalog]);
  function chooseSource(value:Source) {pendingFC.current=undefined;setSource(value);setApproved(false);}
  function chooseFC(overview:Overview|undefined,catalog:FcCatalog|undefined,entry:'connection'|'sidebar') {
    const current = overview?.sources.find(item=>item.id==='finance-core') || blankFC;
    chooseSource(catalog?draftFcSource(current,catalog,entry):current);
  }
  function savePreferences(value:Preferences) {preferenceRevision.current++;setPreferences(value);preferenceWrites.current=preferenceWrites.current.catch(()=>{}).then(()=>request('ui-preferences-save',value)).catch(e=>setError(e.message));}
  function changePreference<K extends keyof Preferences>(key:K,value:Preferences[K]) {savePreferences({...preferences,[key]:value});}
  const fcValidation=source.kind==='fc'&&source.enabled?(!fcCatalog?.connectionRevision?'Check the connection before saving financial authorization.':validateFcSelection(source.fcSelection,fcCatalog)):undefined;
  const canSave=approved&&!busy&&source.selectedMemory.length<=3&&!fcValidation;
  const sourceDirty=JSON.stringify(source)!==JSON.stringify(data?.sources.find(value=>value.id===source.id));
  const needle=runQuery.toLowerCase();
  const filteredRuns=page==='runs'&&data ? data.runs.filter(run=>(runStatus==='all'||run.status===runStatus) &&
    (!needle||[run.id,run.tool,run.sourceId??''].some(text=>text.toLowerCase().includes(needle)))) : [];
  return <main className="app-shell">
    <header className="app-header"><div className="brand"><BrandMark/><div><h1>FRAG <span>1.17.0</span></h1><p className="muted">Local evidence, on your terms</p></div></div>
      <div className="toolbar header-actions">
        <button className="icon-button" title="Toggle dark / light theme" aria-label="Toggle dark / light theme" onClick={()=>changePreference('theme',(preferences.theme==='living'||preferences.theme==='system'&&matchMedia('(prefers-color-scheme:light)').matches)?'dracula':'living')}><Icon name={preferences.theme==='living'?'moon':'sun'}/></button>
        <button className="icon-button" aria-label="Appearance and preferences" title="Appearance and preferences" aria-expanded={appearance} aria-controls="appearance-panel" onClick={()=>setAppearance(!appearance)}><Icon name="sliders"/></button>
        <button className="icon-button" disabled={busy} title="Refresh" aria-label="Refresh" onClick={()=>void perform('overview',{})}><Icon name="refresh"/></button>
      </div>
    </header>
    <div className="navigation-bar"><nav aria-label="Management pages">{(['settings','runs','memory'] as Page[]).map(item=><button key={item} aria-current={page===item?'page':undefined} onClick={()=>showPage(item)}><Icon name={item}/>{item[0].toUpperCase()+item.slice(1)}{item==='runs'&&data&&<span className="nav-count">{data.runs.length}</span>}</button>)}</nav><span className="boundary-label">Read only<Help label="Native Agent ownership" text={`FRAG returns authorized evidence. ${codexReview?'Codex':'The native VS Code Local Agent'} owns chat, model requests and final answers. FRAG does not filter native chat.`}/></span></div>
    {codexReview&&<ReviewPanel onRunsChanged={()=>{void refresh().catch(e=>setError(e.message));}}/>}
    {appearance&&<section id="appearance-panel" className="panel preferences-panel" aria-label="Appearance and preferences"><div className="section-heading"><h2>Make it yours</h2><button className="text-button" onClick={()=>savePreferences(defaultPreferences)}>Reset appearance</button></div><div className="field-grid">
      <label>Theme<select value={preferences.theme} onChange={e=>changePreference('theme',e.target.value as Preferences['theme'])}><option value="system">Follow system</option><option value="dracula">Dracula dark</option><option value="living">Living light</option></select></label>
      <label>Density<select value={preferences.density} onChange={e=>changePreference('density',e.target.value as Preferences['density'])}><option value="compact">Compact</option><option value="comfortable">Comfortable</option></select></label>
      <label>Visible Runs<select value={preferences.runLimit} onChange={e=>changePreference('runLimit',Number(e.target.value) as Preferences['runLimit'])}>{[25,50,100,200].map(n=><option key={n} value={n}>{n}</option>)}</select></label>
    </div><div className="toolbar"><label className="check"><input type="checkbox" checked={preferences.motion} onChange={e=>changePreference('motion',e.target.checked)}/>Interface motion</label><label className="check"><input type="checkbox" checked={preferences.advanced} onChange={e=>changePreference('advanced',e.target.checked)}/>Show developer JSON</label></div><p className="muted">Presentation only. Permissions, evidence limits and financial rules never change here.</p></section>}
    {error&&<div role="alert" className="error feedback"><strong>{error}</strong><p>Review authorization or stale evidence. Failed calls are not retried.</p></div>}
    {notice&&<p role="status" className="success feedback"><Icon name="check"/>{notice}</p>}
    {busy&&<p role="status" className="busy-indicator">Working locally…</p>}
    {page==='settings'&&<>
      <div className="section-heading page-heading"><div><h2>Sources</h2><p className="muted">Choose what the Agent may read.</p></div></div>
      <LocationsPanel/>
      <div className="settings-grid"><aside className="source-sidebar" aria-label="Configured sources">
        <button className="add-source" disabled={busy} onClick={()=>chooseSource({...blank,id:'',selectedMemory:[]})}>+ Local source</button>
        {(!codexReview || data?.fcState!=='not_installed_or_disabled')&&<button className={'source-button '+(source.kind==='fc'?'selected':'')} disabled={busy} onClick={()=>chooseFC(data,fcCatalog,'sidebar')}><span>Finance Core</span><small>{data?.fcState||'Optional connection'}</small></button>}
        {data?.sources.filter(value=>value.kind==='local').map(value=><button className={'source-button '+(source.id===value.id?'selected':'')} key={value.id} disabled={busy} onClick={()=>chooseSource(value)}><span>{value.id}<i className={'state-dot '+(value.enabled?'enabled':'')} aria-label={value.enabled?'enabled':'disabled'}/></span><small>Revision {value.revision}</small></button>)}
        {!data?.sources.some(value=>value.kind==='local')&&<p className="muted sidebar-hint">Add a folder, approve it, then build an index.</p>}
      </aside><section className="panel source-editor" aria-label="Source authorization"><div className="section-heading"><h3>{source.kind==='fc'?'Finance Core':source.id||'New local source'}</h3><span className="pill">{source.revision?'r'+source.revision:'Not saved'}</span></div>
        <p className="source-disclosure">Save the source scope here, then review each exact payload before model handoff. No automatic indexing or scope expansion.</p>
        <form onSubmit={e=>{e.preventDefault();if(!canSave)return;
          void perform('source-save',source.kind==='fc'&&source.enabled?{...source,connectionRevision:fcCatalog?.connectionRevision}:source);setApproved(false);}}>
          {source.kind==='local'?<><div className="field-grid"><label>Source ID<input required pattern="[a-z][a-z0-9-]{0,62}" value={source.id} disabled={source.revision>0||busy} onChange={e=>chooseSource({...source,id:e.target.value})}/></label><label className="check source-enabled"><input type="checkbox" disabled={busy} checked={source.enabled} onChange={e=>chooseSource({...source,enabled:e.target.checked})}/>Enabled</label></div>
            <label>Approved folder<input required placeholder="Absolute local folder path" disabled={busy} value={source.root||''} onChange={e=>chooseSource({...source,root:e.target.value,confirmedPlans:[]})}/></label>
            <label>File scope<select disabled={busy} value={source.includedPaths == null?'folder':'exact'} onChange={e=>chooseSource({...source,includedPaths:e.target.value==='exact'?['']:null})}>
              <option value="folder">Supported files under the folder</option><option value="exact">Only exact files listed below</option>
            </select></label>
            {source.includedPaths != null&&<label>Exact relative files (one per line, no wildcards)<textarea required disabled={busy} value={source.includedPaths.join('\n')} onChange={e=>chooseSource({...source,includedPaths:e.target.value.split('\n')})}/></label>}
            <details className="disclosure"><summary>Excluded paths <span className="muted">{source.excludedPaths.length||'None'}</span></summary><label>Relative paths, one per line<textarea value={source.excludedPaths.join('\n')} disabled={busy} onChange={e=>chooseSource({...source,excludedPaths:e.target.value.split('\n').filter(Boolean)})}/></label></details>
          </>:<><FinanceCoreFields key={fcCatalog?.connectionRevision} catalog={fcCatalog} selection={source.fcSelection} busy={busy} perform={perform} onChange={value=>chooseSource({...source,fcSelection:value})}/><label className="check"><input type="checkbox" disabled={busy} checked={source.enabled} onChange={e=>chooseSource({...source,enabled:e.target.checked,...(!e.target.checked?{fcSelection:null}:{})})}/>Enable this source</label></>}
          {source.kind==='local'&&<details className="disclosure"><summary>Confirmed plans <span className="pill">{source.confirmedPlans?.length||0}</span><Help label="Complete plan confirmation" text="Review the entire Markdown/text file, then confirm it from a completed Search in Runs. Confirmation pins its revision. Changed files require human reconfirmation; refresh alone is not confirmation. Required evidence is never truncated."/></summary>
            {source.confirmedPlans?.length?<ul className="plan-list">{source.confirmedPlans.map(plan=><li key={plan.relativePath}><strong>{plan.relativePath}</strong><code>{plan.revision}</code></li>)}</ul>:<p className="muted">Review a Search result in Runs to confirm its whole document.</p>}
            <button type="button" disabled={busy||!source.confirmedPlans?.length} onClick={()=>chooseSource({...source,confirmedPlans:[]})}>Clear confirmed plans</button>
          </details>}
          <details className="disclosure"><summary>Selected Memory <span className="pill">{source.selectedMemory.length} / 3</span><Help label="Memory selection" text="Exact reviewed background versions only. Inapplicable, stale or conflicted selections block delivery instead of silently disappearing. Memory is not financial evidence or permission."/></summary>
            {data?.memory.filter(m=>m.status==='active'&&!m.conflicts.length&&!m.legacyReadOnly).map(m=><label className="check" key={m.id}><input type="checkbox" disabled={busy||(!source.selectedMemory.some(s=>s.memoryId===m.id)&&source.selectedMemory.length>=3)} checked={source.selectedMemory.some(s=>s.memoryId===m.id&&s.version===m.version)} onChange={e=>chooseSource({...source,selectedMemory:e.target.checked?[...source.selectedMemory.filter(s=>s.memoryId!==m.id),{memoryId:m.id,version:m.version}]:source.selectedMemory.filter(s=>s.memoryId!==m.id)})}/><span>{m.text.slice(0,110)}<small className="muted"> v{m.contentVersion} / r{m.version} · {m.general?'General':'Source-scoped'}</small></span></label>)}
            {source.selectedMemory.filter(s=>{const current=data?.memory.find(m=>m.id===s.memoryId);return !current||current.version!==s.version||current.status!=='active'||!!current.conflicts.length||current.legacyReadOnly;}).map(s=><p className="notice" key={s.memoryId}>Selected Memory <code>{s.memoryId}</code> r{s.version} is unavailable, stale, conflicted or read-only. Delivery remains blocked.<button type="button" disabled={busy} onClick={()=>chooseSource({...source,selectedMemory:source.selectedMemory.filter(item=>item.memoryId!==s.memoryId)})}>Remove selection</button></p>)}
            {!data?.memory.some(m=>m.status==='active'&&!m.conflicts.length&&!m.legacyReadOnly)&&<p className="muted">No applicable reviewed Memory. Create and review it on the Memory page.</p>}<button type="button" disabled={busy||!source.selectedMemory.length} onClick={()=>chooseSource({...source,selectedMemory:[]})}>Clear selections</button>
          </details>
          <div className="authorization-footer">{fcValidation&&<p role="status" className="notice">{fcValidation}</p>}<label className="check"><input type="checkbox" disabled={busy} checked={approved} onChange={e=>setApproved(e.target.checked)}/>I approve this exact source, plan and Memory selection.</label><div className="toolbar"><button className="primary" disabled={!canSave}>Save authorization</button>{sourceDirty&&source.revision>0&&<span className="unsaved">Unsaved changes</span>}</div></div>
        </form>
        {source.kind==='local'&&source.revision>0&&<div className="toolbar index-actions"><button disabled={busy||sourceDirty} onClick={()=>void perform('source-status',{sourceId:source.id})}>Check index</button><button disabled={busy||sourceDirty} onClick={()=>void perform('source-build',{sourceId:source.id})}>Build / Refresh index</button></div>}
      </section></div>
    </>}
    {page==='runs'&&<><section className="panel"><div className="section-heading"><div><h2>Tool Runs<Help label="What Runs capture" text="FRAG tool inputs, finalized results, revisions and errors only. No native chat history, final answer or citation acceptance is captured."/></h2><p className="muted" role="status">{data?data.runs.length+' recorded; updated '+formatLocalTime(refreshedAt):'Loading Runs…'}</p></div><div className="toolbar"><select aria-label="Filter Run status" value={runStatus} onChange={e=>setRunStatus(e.target.value)}>{['all','completed','failed','cancelled','interrupted','prepared'].map(status=><option key={status} value={status}>{status==='all'?'All statuses':status}</option>)}</select><button ref={runSearchButton} className="icon-button" aria-label="Search Runs" aria-expanded={runSearch} onClick={()=>{setRunSearch(!runSearch);setRunQuery('');}}><Icon name="search"/></button></div></div>
      {runSearch&&<label className="compact-search">Find by Run, tool or source<input type="search" autoFocus value={runQuery} onChange={e=>setRunQuery(e.target.value)} onKeyDown={e=>{if(e.key==='Escape'){setRunSearch(false);setRunQuery('');runSearchButton.current?.focus();}}}/></label>}
      {!filteredRuns.length&&<div className="empty-state"><Icon name="runs"/><h3>{data?.runs.length?'No matching Runs':'Your evidence trail starts here'}</h3><p>Invoke an enabled FRAG tool in native Chat, then inspect its returned evidence here.</p></div>}
      {filteredRuns.slice(0,preferences.runLimit).map(run=><RunCard key={run.id} run={run} runs={data!.runs} busy={busy}
        onConfirmPlan={data!.sources.some(profile=>profile.id===run.sourceId&&profile.kind==='local'&&profile.enabled&&profile.revision===run.sourceRevision)?evidenceId=>void perform('plan-confirm',{runId:run.id,evidenceId,confirmed:true}):undefined}/>)}
      {filteredRuns.length>preferences.runLimit&&<p className="muted">Showing {preferences.runLimit} of {filteredRuns.length}. Change Visible Runs in preferences.</p>}</section>{!!data?.workflowReceipts.length&&<details className="panel workflow-disclosure"><summary>Historical workflow receipts <span className="pill">{data.workflowReceipts.length}</span></summary><WorkflowReceipts receipts={data.workflowReceipts}/></details>}</>}
    {page==='memory'&&<section className="panel memory-page"><MemoryPanel runs={data?.runs??[]} records={data?.memory??[]} busy={busy} perform={perform}/></section>}
    <OperationResult result={operationResult}/>
    {preferences.advanced&&result!==undefined&&<details className="advanced"><summary>Developer · last local operation JSON</summary><pre>{JSON.stringify(result,null,2)}</pre></details>}
    <footer className="app-footer"><span>Evidence tools only</span><span>Production advice off</span></footer>
  </main>;
}
createRoot(document.getElementById('root')!).render(<App/>);
