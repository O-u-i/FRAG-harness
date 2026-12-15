import { useEffect, useId, useRef, useState } from 'react';
import { Help } from './help';
import { codexReview } from './client';

export type FcSelection = {workspaceId:string;recordIds:string[]};
export type FcCatalog = {schemaVersion:1;workspace:{id:string;label:string;kind:'personal'|'sandbox'};
  readGrant:{mode:'all'|'living'|'investment'|'selected';itemIds:string[]};
  items:{id:string;label:string;kind:string;segment:'living'|'investment'|null}[];selectedRecordIds:string[];approvalCurrent?:boolean;connectionRevision?:string};
const ranges = {all:'All financial data in this Vault, including future items',living:'Living, including future items',
  investment:'Investment, including future items',selected:'Specific accounts or data items'};
const kindLabels:Record<string,string> = {account:'Accounts',plan:'Plans',report:'Reports',arrangement:'Arrangements','portfolio-review':'Portfolio Reviews'};
const segmentLabels = {living:'Living',investment:'Investment',vault:'Whole Vault'};
const isOrdinary = (item:FcCatalog['items'][number]) => !['report','portfolio-review'].includes(item.kind);
const publishedBalance = 'published-living-balance:';
const selectedGrantIds = (grant?:FcCatalog['readGrant']) =>
  grant?.mode==='selected' ? new Set(grant.itemIds) : undefined;
const exactBalanceGrant = (item:FcCatalog['items'][number], granted?:Set<string>) =>
  item.kind==='account' && item.segment==='living' && granted?.has(item.id);
export const recordCatalogId = (record:string) => {
  if(record.startsWith('finance-item:')) return record.slice('finance-item:'.length);
  if(record.startsWith(publishedBalance)) return record.slice(publishedBalance.length,record.lastIndexOf(':'));
  return 'report:'+record.split(':')[0];
};
export function draftFcSelection(catalog:FcCatalog, selection?:FcSelection|null):FcSelection {
  if(!catalog.approvalCurrent || selection?.workspaceId!==catalog.workspace.id) {
    return {workspaceId:catalog.workspace.id,recordIds:[]};
  }
  const ids = new Set(catalog.items.map(item=>item.id));
  const recordIds=selection.recordIds.filter(record=>ids.has(recordCatalogId(record)));
  return recordIds.length===selection.recordIds.length ? selection : {...selection,recordIds};
}

// A saved profile can outlive a connection, even when the Vault ID is unchanged.
export function draftFcSource<T extends {enabled:boolean;fcSelection?:FcSelection|null}>(
  saved:T, catalog:FcCatalog, entry:'connection'|'sidebar',
) {
  const enabled=entry==='connection'||saved.enabled;
  return {...saved,enabled,fcSelection:enabled?draftFcSelection(catalog,saved.fcSelection):null};
}

/** Validate the complete draft, including report fields hidden by UI filters. Backend policy remains authoritative. */
export function validateFcSelection(selection?:FcSelection|null,catalog?:FcCatalog,today=new Date().toLocaleDateString('sv-SE',{timeZone:'Asia/Shanghai'})):string|undefined {
  if(!selection || !/^[A-Za-z0-9][A-Za-z0-9._-]{0,127}$/.test(selection.workspaceId)) return 'Check the connection and select its Vault.';
  if(catalog && selection.workspaceId!==catalog.workspace.id) return 'The selection belongs to another Vault. Select items for this Vault.';
  if(!selection.recordIds.length) return 'Select at least one financial item.';
  if(selection.recordIds.length>500 || new Set(selection.recordIds).size!==selection.recordIds.length) return 'Select up to 500 distinct financial items.';
  const day=(value:string)=>/^\d{4}-\d{2}-\d{2}$/.test(value) && !value.startsWith('0000') && Number.isFinite(Date.parse(value+'T00:00:00Z')) && new Date(value+'T00:00:00Z').toISOString().slice(0,10)===value;
  const balanceAccounts = new Set<string>();
  const items = catalog && new Map(catalog.items.map(item=>[item.id,item]));
  const granted = selectedGrantIds(catalog?.readGrant);
  for(const record of selection.recordIds) {
    const [kind,first,second,...extra]=record.split(':');
    const catalogId=recordCatalogId(record);
    const item=items?.get(catalogId);
    if(catalog && !item) return 'A selected item is outside this connection grant. Review the full selection.';
    if(kind==='monthly-review') {
      if(second!==undefined || extra.length || !/^\d{4}-(0[1-9]|1[0-2])$/.test(first ?? '') || first<'0001-03' || first>=today.slice(0,7)) return 'Choose a valid final completed month for every selected monthly review.';
    } else if(kind==='month-to-date') {
      if(second!==undefined || extra.length || !day(first ?? '') || first>today) return 'Choose a valid nonfuture cutoff date for every selected month-to-date report.';
    } else if(kind==='economic-evidence') {
      if(extra.length || !day(first ?? '') || !day(second ?? '')) return 'Complete valid Balances as of and Obligations through dates for every selected economic report.';
      const days=(Date.parse(second+'T00:00:00Z')-Date.parse(first+'T00:00:00Z'))/86400000;
      if(days<=0 || days>366) return 'Obligations through must be 1–366 days after Balances as of.';
    } else if(record.startsWith(publishedBalance)) {
      if(first!=='account' || !/^[a-f0-9]{32}$/.test(second ?? '') || extra.length!==1 || !day(extra[0]) || extra[0]>today)
        return 'Choose one valid nonfuture date for the published Living balance.';
      if(item && !exactBalanceGrant(item,granted)) return 'Published Living balances require an explicitly selected Living account in FC.';
      if(balanceAccounts.has(catalogId)) return 'Select one published Living balance date per account.';
      balanceAccounts.add(catalogId);
    } else if(!/^finance-item:(?:(?:account|asset|plan|arrangement|transfer):[a-f0-9]{32}|portfolio-review:[a-f0-9]{64})$/.test(record)) return 'A selected financial item is invalid. Review the full selection.';
  }
}

export function FinanceCoreFields({catalog,selection,busy,perform,onChange}:{catalog?:FcCatalog;selection?:FcSelection|null;busy:boolean;
  perform:(action:string,body:unknown)=>Promise<unknown>;onChange:(value:FcSelection)=>void}) {
  const [query,setQuery] = useState('');
  const [searchOpen,setSearchOpen] = useState(false), [kind,setKind] = useState('all'), [selectedOnly,setSelectedOnly] = useState(false);
  const searchId = useId(), searchInput = useRef<HTMLInputElement>(null), searchButton = useRef<HTMLButtonElement>(null);
  useEffect(()=>{if(searchOpen) searchInput.current?.focus();},[searchOpen]);
  const records = selection?.workspaceId===catalog?.workspace.id ? selection?.recordIds ?? [] : [];
  const kinds = [...new Set(catalog?.items.map(item=>item.kind) ?? [])];
  const activeKind = kinds.includes(kind) ? kind : 'all';
  const setRecords = (values:string[]) => onChange({workspaceId:catalog!.workspace.id,recordIds:values});
  // One account can have both an ordinary fact and a separately approved date.
  const selected = new Map<string,string>(), balances = new Map<string,string>();
  for (const record of records) {
    const index=record.startsWith(publishedBalance)?balances:selected;
    const id=recordCatalogId(record);
    if(!index.has(id)) index.set(id,record);
  }
  const granted=selectedGrantIds(catalog?.readGrant);
  const ordinary = catalog?.items.filter(isOrdinary).map(item=>'finance-item:'+item.id) ?? [];
  const withOrdinary=new Set([...records,...ordinary]);
  const needle=query.trim().toLocaleLowerCase();
  const matchingItems = catalog?.items.filter(item=>(activeKind==='all' || item.kind===activeKind) && (!selectedOnly || selected.has(item.id) || balances.has(item.id)) && (!needle || `${item.label} ${item.kind} ${item.segment ?? ''}`.toLocaleLowerCase().includes(needle))) ?? [];
  function closeSearch() {setQuery('');setSearchOpen(false);searchButton.current?.focus();}
  function toggle(id:string,checked:boolean,report:boolean) {
    const key = report ? id.replace('report:','') : 'finance-item:'+id;
    const next = records.filter(record=>report ? !record.startsWith(key+':') : record!==key);
    setRecords(checked ? [...next,report ? key+(key==='economic-evidence' ? '::' : ':') : key] : next);
  }
  function date(id:string,index:number,value:string) {
    const previous = selected.get('report:'+id)!;
    const parts=previous.split(':');parts[index]=value;
    setRecords(records.map(record=>record===previous?parts.join(':'):record));
  }
  function setBalance(id:string,value:string|null) {
    const prefix=publishedBalance+id+':';
    const remaining=records.filter(record=>!record.startsWith(prefix));
    setRecords(value===null ? remaining : [...remaining,prefix+value]);
  }
  return <section className="fc-connection" aria-label="Finance Core connection">
    <details className="fc-setup" open={!catalog}>
      <summary>Connection setup<Help label="Private connection" text={`The matching Host installs the pinned reader 1.13.0 / FC API 3.13.0. Import the complete FC configuration from ${codexReview?'a local file':'the clipboard or a local file'}. The token stays out of this page and Chat. A failed import preserves the previous connection.`}/></summary>
      <ol className="connect-steps">
        <li>In FC: <strong>Settings → Connect FRAG</strong>. {codexReview?'Choose an existing private configuration file in the native file dialog. Never paste it in Codex.':'Copy FRAG configuration.'}</li>
        <li><button type="button" disabled={busy} onClick={()=>void perform('fc-connection-open',{})}>Import connection…</button> Then select and save the FRAG scope.</li>
        <li><button type="button" disabled={busy} onClick={()=>void perform('fc-connection-check',{})}>Check saved connection</button></li>
      </ol>
    </details>
    <p className="notice fc-access-notice">A different connection requires new FRAG authorization. Import and check read catalog metadata only.</p>
    {catalog ? <>
      <div className="fc-vault toolbar"><strong>{catalog.workspace.label}</strong><span className="pill">{catalog.workspace.kind}</span><span className="muted">Read only</span></div>
      <p className="muted fc-grant">FC maximum: {ranges[catalog.readGrant.mode]}.</p>
      {selection && selection.workspaceId!==catalog.workspace.id && <p className="notice" role="alert">The saved selection belongs to another Vault. Select items for this Vault before saving authorization.</p>}
      <fieldset className="fc-subset"><legend>FRAG subset<Help label="FRAG financial selection" text="Only checked records may be listed or read by the native Agent. New FC items remain unselected here, even when the FC token covers future items. Each checked account or data item is whole required evidence, not a complete balance sheet. Oversized evidence refuses instead of truncating. Full-scope reports explicitly include their named aggregate scope."/></legend>
        <div className="toolbar fc-selection-toolbar">
          <span className="pill">{records.length} selected</span>
          <button type="button" disabled={busy || withOrdinary.size<=records.length || withOrdinary.size>500}
            onClick={()=>setRecords([...withOrdinary])}>Select current ordinary items</button>
          <button type="button" className="filter-chip" aria-pressed={selectedOnly} onClick={()=>setSelectedOnly(!selectedOnly)}>Selected only</button>
          <button type="button" className="icon-button" ref={searchButton} aria-label={searchOpen ? 'Close item search' : 'Search items'} title={searchOpen ? 'Close item search (Escape)' : 'Search items'} aria-expanded={searchOpen} aria-controls={searchId} onClick={()=>searchOpen ? closeSearch() : setSearchOpen(true)}>
            <svg width="18" height="18" viewBox="0 0 24 24" fill="none" stroke="currentColor" strokeWidth="1.8" strokeLinecap="round" aria-hidden="true"><circle cx="10.5" cy="10.5" r="6.5"/><path d="m16 16 4.5 4.5"/></svg>
          </button>
          <span className="muted fc-result-count" role="status">{matchingItems.length} shown</span>
        </div>
        {searchOpen && <div className="compact-search" id={searchId}><input ref={searchInput} type="search" aria-label="Find an account or item" placeholder="Find an account or item…" value={query} onChange={e=>setQuery(e.target.value)} onKeyDown={e=>{if(e.key==='Escape'){e.preventDefault();closeSearch();}}}/></div>}
        {kinds.length>1 && <div className="toolbar fc-kind-filters" role="group" aria-label="Item type">
          {['all',...kinds].map(value=><button type="button" className="filter-chip" key={value} aria-pressed={activeKind===value} onClick={()=>setKind(value)}>{value==='all' ? 'All' : kindLabels[value] ?? value}</button>)}
        </div>}
        <p className="muted fc-selection-policy">New items stay unselected. Reports need exact dates; Portfolio Reviews need individual approval in FC and here. For a published Living balance, use an explicitly selected FC account and approve its exact date here. Each call reads at most 10 records; oversized whole evidence refuses.</p>
        {catalog.items.some(item=>item.kind==='report') && <p className="notice fc-report-scope">Reports include their named aggregate scope, not just checked accounts.</p>}
        {(['living','investment','vault'] as const).map(segment=>{
          const items=matchingItems.filter(item=>(item.segment ?? 'vault')===segment);
          return items.length>0 && <section className="fc-item-group" aria-label={segmentLabels[segment]} key={segment}>
            <h4 className="fc-group-title">{segmentLabels[segment]} <span className="muted">{items.length}</span></h4>
            <div className="fc-items">{items.map(item=>{
          const report=item.kind==='report', key=item.id.replace('report:','');
          const current=selected.get(item.id);
          const checked=current!==undefined;
          const balance=balances.get(item.id);
          return <div className={`fc-item${checked || balance!==undefined ? ' is-selected' : ''}`} key={item.id}>
            <label className="check"><input type="checkbox" disabled={busy || (!checked && records.length>=500)} checked={checked} onChange={e=>toggle(item.id,e.target.checked,report)}/><span>{item.label}<small className="fc-item-kind">{item.kind}{report ? ' · named aggregate scope' : ''}</small></span></label>
            {(balance!==undefined || exactBalanceGrant(item,granted)) && <div className="fc-report-dates">
              <label className="check"><input type="checkbox" aria-label={`Published Living balance for ${item.label}`} checked={balance!==undefined}
                disabled={busy || (balance===undefined && records.length>=500)} onChange={e=>setBalance(item.id,e.target.checked?'':null)}/>Published Living balance</label>
              {balance!==undefined && <label>Exact published date<input required type="date" aria-label={`Exact published date for ${item.label}`}
                disabled={busy} value={balance.split(':')[3] ?? ''} onChange={e=>setBalance(item.id,e.target.value)}/></label>}
            </div>}
            {report && checked && <div className="fc-report-dates">
              {key==='monthly-review' ? <label>Final completed month<input required type="month" value={current!.split(':')[1] || ''} disabled={busy} onChange={e=>date(key,1,e.target.value)}/></label>
                : <label>{key==='month-to-date' ? 'Cutoff date' : 'Balances as of'}<input required type="date" value={current!.split(':')[1] || ''} disabled={busy} onChange={e=>date(key,1,e.target.value)}/></label>}
              {key==='economic-evidence' && <label>Obligations through<input required type="date" min={current!.split(':')[1] || undefined} value={current!.split(':')[2] || ''} disabled={busy} onChange={e=>date(key,2,e.target.value)}/></label>}
              {key==='month-to-date' && <p className="notice">Posted Journal activity only; partial month. Unrecorded days remain unknown.</p>}
            </div>}
          </div>;
            })}</div>
          </section>;
        })}
        {!catalog.items.length && <p>No items in this grant. Review the selected Vault in FC.</p>}
        {catalog.items.length>0 && !matchingItems.length && <div className="fc-empty" role="status"><p>No items match these filters.</p><button type="button" onClick={()=>{setQuery('');setKind('all');setSelectedOnly(false);}}>Reset filters</button></div>}
        {records.length>=500 && <p className="notice">Selection limit reached. Uncheck an item to choose another.</p>}
      </fieldset>
    </> : <p>Check the saved connection to see its Vault and allowed item names.</p>}
  </section>;
}
