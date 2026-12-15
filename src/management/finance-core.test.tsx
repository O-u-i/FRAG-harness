import { expect, test } from 'vitest';
import { renderToStaticMarkup } from 'react-dom/server';
import { FinanceCoreFields, draftFcSelection, draftFcSource, validateFcSelection, type FcCatalog } from './finance-core';

const catalog:FcCatalog = {schemaVersion:1,workspace:{id:'synthetic',label:'Synthetic sandbox',kind:'sandbox'},
  readGrant:{mode:'all',itemIds:[]},selectedRecordIds:[],items:[
    {id:'account:'+'a'.repeat(32),label:'Living cash',kind:'account',segment:'living'},
    {id:'report:month-to-date',label:'Month to date · Journal',kind:'report',segment:'investment'}]};

test('connection UI offers native import and scoped friendly choices, never raw credential fields or JSON editing',()=>{
 const html=renderToStaticMarkup(<FinanceCoreFields catalog={catalog} busy={false} perform={async()=>{}} onChange={()=>{}}/ >);
 for(const label of ['Import connection','Check saved connection','Synthetic sandbox','sandbox','Living cash','Month to date','0 selected','catalog metadata only']) expect(html).toContain(label);
 for(const forbidden of ['type="password"','<textarea','RECORDS_JSON','Copy token']) expect(html).not.toContain(forbidden);
});

test('an explicitly selected report exposes a required native cutoff date, not an inferred full-month range',()=>{
 const html=renderToStaticMarkup(<FinanceCoreFields catalog={catalog} selection={{workspaceId:'synthetic',recordIds:['month-to-date:2026-08-18']}} busy={false} perform={async()=>{}} onChange={()=>{}}/ >);
 expect(html).toContain('type="date"');expect(html).toContain('required=""');expect(html).toContain('value="2026-08-18"');
 expect(html).toContain('1 selected');expect(html).toContain('Posted Journal activity only');
});

test('connected catalogs start compact with an accessible search toggle and meaningful type filters',()=>{
 const html=renderToStaticMarkup(<FinanceCoreFields catalog={catalog} busy={false} perform={async()=>{}} onChange={()=>{}}/>);
 expect(html).toContain('<details class="fc-setup">');
 expect(html).not.toContain('type="search"');
 expect(html).toContain('aria-label="Search items"');expect(html).toContain('aria-expanded="false"');
 for(const label of ['Selected only','aria-label="Item type"','Accounts','Reports','Living','Investment','2 shown']) expect(html).toContain(label);
 expect(html).toContain('New items stay unselected.');
 expect(html).toContain('Reports include their named aggregate scope, not just checked accounts.');
});

test('unconnected setup stays open and a single item type does not add redundant filter controls',()=>{
 const disconnected=renderToStaticMarkup(<FinanceCoreFields busy={false} perform={async()=>{}} onChange={()=>{}}/>);
 expect(disconnected).toContain('<details class="fc-setup" open="">');
 expect(disconnected).toContain('Check the saved connection');
 const oneKind={...catalog,items:[catalog.items[0]]};
 const html=renderToStaticMarkup(<FinanceCoreFields catalog={oneKind} busy={false} perform={async()=>{}} onChange={()=>{}}/>);
 expect(html).not.toContain('aria-label="Item type"');
 expect(html).not.toContain('fc-report-scope');
});

test('an unrelated Vault selection is not silently rebound or displayed as authorized',()=>{
 const html=renderToStaticMarkup(<FinanceCoreFields catalog={catalog} selection={{workspaceId:'different-vault',recordIds:['finance-item:'+catalog.items[0].id]}} busy={false} perform={async()=>{}} onChange={()=>{}}/>);
 expect(html).toContain('role="alert"');expect(html).toContain('saved selection belongs to another Vault');
 expect(html).toContain('0 selected');expect(html).not.toContain('checked=""');
});

test('economic and monthly reports retain explicit required dates and whole-Vault scope',()=>{
 const reports:FcCatalog={...catalog,items:[
  {id:'report:economic-evidence',label:'Economic evidence',kind:'report',segment:null},
  {id:'report:monthly-review',label:'Monthly review',kind:'report',segment:'investment'}]};
 const html=renderToStaticMarkup(<FinanceCoreFields catalog={reports} selection={{workspaceId:'synthetic',recordIds:['economic-evidence:2026-08-18:2026-12-31','monthly-review:2026-07']}} busy={false} perform={async()=>{}} onChange={()=>{}}/>);
 for(const label of ['Whole Vault','Balances as of','Obligations through','Final completed month','value="2026-08-18"','min="2026-08-18"','value="2026-12-31"','type="month"','value="2026-07"']) expect(html).toContain(label);
 expect(html.match(/required=""/g)).toHaveLength(3);
});

test('more than ten selections are supported; busy disables financial controls',()=>{
 const items=Array.from({length:11},(_,index)=>({id:`account:${index}`,label:`Synthetic item ${index}`,kind:'account',segment:'living' as const}));
 const bounded:FcCatalog={...catalog,items};
 const selection={workspaceId:'synthetic',recordIds:items.slice(0,10).map(item=>'finance-item:'+item.id)};
 const html=renderToStaticMarkup(<FinanceCoreFields catalog={bounded} selection={selection} busy={false} perform={async()=>{}} onChange={()=>{}}/>);
 expect(html.match(/type="checkbox"/g)).toHaveLength(11);
 expect(html).not.toContain('disabled=""');
 expect(html.match(/checked=""/g)).toHaveLength(10);expect(html).toContain('Select current ordinary items');
 const paused=renderToStaticMarkup(<FinanceCoreFields catalog={bounded} selection={selection} busy={true} perform={async()=>{}} onChange={()=>{}}/>);
 expect(paused.match(/disabled=""/g)).toHaveLength(14);
});

test('a full catalog validates and renders without scanning every item for each selection',()=>{
 let idReads=0;
 const ids=Array.from({length:500},(_,index)=>'account:'+index.toString(16).padStart(32,'0'));
 const full:FcCatalog={...catalog,readGrant:{mode:'selected',itemIds:ids},
  items:ids.map((id,index)=>({get id(){idReads++;return id;},kind:'account',segment:'living',label:'Synthetic '+index}))};
 const selection={workspaceId:'synthetic',recordIds:ids.map(id=>'finance-item:'+id)};
 expect(validateFcSelection(selection,full)).toBeUndefined();
 expect(idReads).toBeLessThanOrEqual(ids.length*2);
 const html=renderToStaticMarkup(<FinanceCoreFields catalog={full} selection={selection} busy={false} perform={async()=>{}} onChange={()=>{}}/>);
 expect(html.match(/checked=""/g)).toHaveLength(500);
 expect(html).toContain('Selection limit reached');
 expect(html).not.toContain('Exact published date');
 expect(validateFcSelection(selection,{...full,items:full.items.slice(0,-1)})).toContain('outside');
});

test('rendering names and selections never prefetches financial evidence or changes authorization',()=>{
 const perform=()=>{throw new Error('Unexpected fetch');}, onChange=()=>{throw new Error('Unexpected selection change');};
 expect(()=>renderToStaticMarkup(<FinanceCoreFields catalog={catalog} busy={false} perform={perform} onChange={onChange}/>)).not.toThrow();
});

const validationCatalog:FcCatalog={...catalog,items:[...catalog.items,
 {id:'report:monthly-review',label:'Monthly review',kind:'report',segment:'investment'},
 {id:'report:economic-evidence',label:'Economic evidence',kind:'report',segment:null}]};
const validate=(recordIds:string[],workspaceId='synthetic')=>validateFcSelection({workspaceId,recordIds},validationCatalog,'2026-10-19');

test('complete selection validation rejects missing report dates independently of filtered or unmounted controls',()=>{
 // The form validates the draft, not rendered inputs: a type/search/selected filter cannot hide these failures.
 for(const report of ['monthly-review:','month-to-date:','economic-evidence::','economic-evidence:2026-10-19:']) {
  expect(validate(['finance-item:'+catalog.items[0].id,report])).toBeTypeOf('string');
 }
 expect(validate(['finance-item:'+catalog.items[0].id,'monthly-review:2026-09','month-to-date:2026-10-19','economic-evidence:2026-10-19:2026-12-31'])).toBeUndefined();
});

test('economic report validation checks real dates and the exact positive 366-day maximum horizon',()=>{
 for(const record of ['economic-evidence:2026-02-30:2026-03-31','economic-evidence:2026-02-28:2026-02-30',
  'economic-evidence:2026-10-19:2026-10-19','economic-evidence:2026-10-19:2026-10-18',
  'economic-evidence:2026-10-19:2027-10-21','economic-evidence:2026-10-19:2026-12-31:extra']) expect(validate([record])).toBeTypeOf('string');
 for(const record of ['economic-evidence:2026-10-19:2026-10-20','economic-evidence:2026-10-19:2027-10-20',
  'economic-evidence:2024-02-29:2024-03-01']) expect(validate([record])).toBeUndefined();
});

test('report validation does not infer missing dates, accept invalid months or authorize future Journal activity',()=>{
 for(const record of ['monthly-review:2026-00','monthly-review:2026-13','monthly-review:2026-10','monthly-review:2026-09:extra',
  'month-to-date:2026-10-20','month-to-date:2026-02-30','month-to-date:2026-10-19:extra',
  'month-to-date:0000-01-01']) expect(validate([record])).toBeTypeOf('string');
 expect(validate(['monthly-review:2026-09'])).toBeUndefined();expect(validate(['month-to-date:2026-10-19'])).toBeUndefined();
});

test('full selection validation preserves grant, Vault, uniqueness and count boundaries',()=>{
 expect(validateFcSelection()).toBeTypeOf('string');expect(validate([])).toBeTypeOf('string');
 expect(validate(['month-to-date:2026-10-19'],'other-vault')).toBeTypeOf('string');
 expect(validate(['finance-item:account:'+'b'.repeat(32)])).toBeTypeOf('string');
 expect(validate(['month-to-date:2026-10-19','month-to-date:2026-10-19'])).toBeTypeOf('string');
 expect(validate(Array.from({length:11},(_,index)=>`month-to-date:2026-10-${String(index+1).padStart(2,'0')}`))).toBeUndefined();
 expect(validateFcSelection({workspaceId:'synthetic',recordIds:['entry:outside']})).toBeTypeOf('string');
});

test('an explicitly selected Portfolio Review is valid, but a different connection does not inherit it',()=>{
 const id='portfolio-review:'+'c'.repeat(64), record='finance-item:'+id;
 const updated:FcCatalog={...catalog,approvalCurrent:true,items:[...catalog.items,{id,kind:'portfolio-review',label:'Review',segment:'investment'}]};
 const saved={workspaceId:'synthetic',recordIds:[record]};
 expect(validateFcSelection(saved,updated)).toBeUndefined();
 expect(draftFcSelection(updated,saved)).toEqual(saved);
 expect(draftFcSelection({...updated,approvalCurrent:false},saved).recordIds).toEqual([]);
 expect(draftFcSelection({...updated,items:catalog.items},saved).recordIds).toEqual([]);
});

test('returning through the sidebar cannot restore a previous connection’s selections for the same Vault',()=>{
 const review='portfolio-review:'+'b'.repeat(64);
 const connection:FcCatalog={...catalog,approvalCurrent:false,readGrant:{mode:'selected',itemIds:[catalog.items[0].id,review,catalog.items[1].id]},
   items:[...catalog.items,{id:review,kind:'portfolio-review',label:'Review',segment:'investment'}]};
 const saved={revision:4,enabled:true,fcSelection:{workspaceId:catalog.workspace.id,recordIds:[
   'finance-item:'+review,'published-living-balance:'+catalog.items[0].id+':2026-08-18','month-to-date:2026-08-18'
 ]}};
 for(const entry of ['connection','sidebar'] as const) {
   const draft=draftFcSource(saved,connection,entry);
   expect(draft).toEqual({...saved,fcSelection:{workspaceId:catalog.workspace.id,recordIds:[]}});
   expect(draftFcSource(saved,{...connection,approvalCurrent:true},entry)).toEqual(saved);
 }
 const disabled={...saved,enabled:false,fcSelection:null};
 expect(draftFcSource(disabled,connection,'sidebar')).toEqual(disabled);
 expect(draftFcSource(disabled,connection,'connection').enabled).toBe(true);
});

test('an exact published Living date is approved separately from ordinary account facts',()=>{
 const item=catalog.items[0], prefix=`published-living-balance:${item.id}:`;
 const selected:FcCatalog={...catalog,approvalCurrent:true,items:[item],readGrant:{mode:'selected',itemIds:[item.id]}};
 const saved={workspaceId:'synthetic',recordIds:[prefix+'2026-08-18']};
 const render=(connected:FcCatalog,selection?:typeof saved)=>renderToStaticMarkup(
   <FinanceCoreFields catalog={connected} selection={selection} busy={false} perform={async()=>{}} onChange={()=>{}}/>);
 expect(render(catalog)).not.toContain('aria-label="Published Living balance for Living cash"');
 expect(render(selected,saved)).toContain('aria-label="Exact published date for Living cash"');
 expect(render(selected,saved)).toContain('1 selected');
 expect(render(selected,saved)).toContain('value="2026-08-18"');
 expect(draftFcSelection(selected,saved)).toEqual(saved);
 expect(validateFcSelection(saved,selected,'2026-08-31')).toBeUndefined();
 expect(validateFcSelection(saved,catalog,'2026-08-31')).toContain('explicitly selected Living account');
 for(const date of ['', '2026-02-30', '2026-09-01']) {
   expect(validateFcSelection({...saved,recordIds:[prefix+date]},selected,'2026-08-31')).toContain('nonfuture date');
 }
 expect(validateFcSelection({...saved,recordIds:[...saved.recordIds,prefix+'2026-08-19']},selected,'2026-08-31')).toContain('one published');
});
