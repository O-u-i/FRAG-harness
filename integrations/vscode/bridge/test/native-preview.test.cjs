'use strict';
const test = require('node:test'), assert = require('node:assert/strict'), vm = require('node:vm');
const { readFileSync } = require('node:fs');
const { join } = require('node:path');
const { canonical, omit, digest } = require('../tool-result.cjs');
const { preview } = require('../evidence-preview.cjs');
const disposable = () => ({dispose(){}});

const payload = {
  runId:'preview-run', evidence:[{evidenceId:'one',text:'bounded excerpt'},{evidenceId:'two',text:'long optional'.repeat(40)}],
  requiredEvidenceIds:[], sourceBindings:[], memoryBackground:[],
  budget:{maxBytes:16384,omittedEvidenceIds:[]},
};

function fixture({pack=payload, max=0, decide=()=>true, duringFinalize, duringCount} = {}) {
  const methods = new Map(), events = [];
  let configListener, cancellationListener;
  const cancellation = {isCancellationRequested:false,onCancellationRequested(fn){cancellationListener=fn;return disposable();}};
  const owned = {child:{exitCode:null,signalCode:null},installation:'synthetic',
    async request(route, body) {
      if (!route.endsWith('/complete')) {events.push('prepare');return pack;}
      if (body.cancelled || body.failure) {events.push(body.cancelled?'cancel':'fail');return {};}
      events.push('finalize');
      assert.equal(body.approvedDigest,digest(canonical(omit(pack,body.omittedEvidenceIds))));
      if (duringFinalize) duringFinalize(()=>{cancellation.isCancellationRequested=true;cancellationListener();});
      return omit(pack,body.omittedEvidenceIds);
    }};
  const vscode = {workspace:{isTrusted:true, workspaceFolders:[{uri:{scheme:'file',fsPath:'synthetic'}}],
    getConfiguration:()=>({get:key=>key==='evidenceMaxTokens'?max:'synthetic'}),
    onDidChangeConfiguration(fn){configListener=fn;return disposable();}}, env:{},
    lm:{registerTool(name,tool){methods.set(name,tool);return disposable();}}, commands:{registerCommand:disposable},
    CancellationError:class extends Error{}, CancellationTokenSource:class {
      token={isCancellationRequested:false}; cancel(){this.token.isCancellationRequested=true;} dispose(){}
    }, LanguageModelTextPart:class{constructor(value){this.value=value;}},
    LanguageModelToolResult:class{constructor(content){this.content=content;}}};
  const module = {exports:{}};
  vm.runInNewContext(readFileSync(join(__dirname,'../extension.cjs'),'utf8'),{module,process,AbortController,setTimeout,clearTimeout,
    require(name){if(name==='vscode')return vscode;if(name==='./host-launcher.cjs')return {launchHost:async()=>owned};
      if(name==='./evidence-preview.cjs')return {preview:async(_vscode, text, options)=>{
        events.push(options.counting?'preview-for-count':'preview-final');
        return decide(text,options,()=>configListener({affectsConfiguration:key=>key==='frag.evidenceMaxTokens'}));
      }};
      if(name==='./tool-result.cjs')return require('../tool-result.cjs');return require(name);}});
  module.exports.activate({subscriptions:[],globalStorageUri:{fsPath:'synthetic'}});
  return {events, invoke:(name,budget) => methods.get(name).invoke({input:{},tokenizationOptions:budget===undefined?undefined:{
    tokenBudget:budget,countTokens:async (text,token)=>{
      events.push('count');
      duringCount?.(token,()=>configListener({affectsConfiguration:key=>key==='frag.evidenceMaxTokens'}));
      return text.length;
    }}}, cancellation)};
}

test('approval precedes any tokenizer access and changed bytes require a second approval',async()=>{
  const initial = canonical(payload), exact = canonical(omit(payload,['two']));
  const previews=[];
  const f = fixture({max:exact.length,decide:text=>{previews.push(text);return true;}});
  const result = await f.invoke('frag_search',initial.length+10);
  assert.deepEqual(previews,[initial,exact]);
  assert.deepEqual(f.events,['prepare','preview-for-count','count','count','preview-final','finalize']);
  assert.equal(result.content[0].value,exact);
});

test('refusing FC discovery never counts, finalizes or returns its catalog metadata',async()=>{
  const pack={...payload,evidence:[],discovery:{scopes:[{records:[{label:'synthetic discovery sentinel'}]}]}};
  const f=fixture({pack,decide:text=>{assert.match(text,/synthetic discovery sentinel/);return false;}});
  await assert.rejects(f.invoke('frag_fc_read',10000));
  assert.equal(f.events.includes('count'),false);
  assert.equal(f.events.includes('finalize'),false);
  assert.ok(f.events.includes('cancel'));
});

test('declined refit, configuration change, and cancellation during handoff all refuse native return',async()=>{
  for(const f of [
    fixture({max:canonical(omit(payload,['two'])).length,decide:(_,options)=>options.counting}),
    fixture({decide:(_,__,change)=>{change();return true;}}),
    fixture({duringFinalize:cancel=>cancel()}),
  ]) {
    await assert.rejects(f.invoke('frag_read',10000));
    assert.ok(f.events.includes('cancel'));
    if (!f.events.includes('count')) assert.ok(!f.events.includes('finalize'));
  }
  const noTokenizer=fixture({max:1000});
  await assert.rejects(noTokenizer.invoke('frag_search'),/TOKEN_BUDGET_REQUIRES_TOKENIZER/);
  assert.deepEqual(noTokenizer.events,[]);
});

test('a settings change during tokenization cancels the tokenizer and prevents a second disclosure', async () => {
  const cap=canonical(omit(payload,['two'])).length;
  const f=fixture({max:cap,duringCount:(token,change)=>{
    change();
    assert.equal(token.isCancellationRequested,true);
  }});
  await assert.rejects(f.invoke('frag_search',cap+1000));
  assert.deepEqual(f.events,['prepare','preview-for-count','count','cancel']);
});

test('preview renders untrusted text literally, with no state, resources or management messages',async()=>{
  let handler, disposed = 0, close;
  const view={onDidReceiveMessage(fn){handler=fn;return disposable();}};
  const vscode={ViewColumn:{Beside:2},window:{createWebviewPanel(_,__,___,options){
    assert.deepEqual(options.localResourceRoots,[]);
    return {webview:view,onDidDispose(fn){close=fn;return disposable();},dispose(){disposed++;close();}};
  }}};
  const signal=new AbortController();
  const result=preview(vscode,'\u003c/pre><img src="synthetic">',{counting:false,timeout:5000,signal:signal.signal});
  assert.match(view.html,/&lt;\/pre&gt;&lt;img/);
  assert.match(view.html,/default-src 'none'/);
  assert.doesNotMatch(view.html,/<img|setState|fetch\(/);
  handler({action:'approve'}); // No management-shaped messages can approve.
  signal.abort();
  handler('approve');
  assert.equal(await result,false);
  assert.equal(disposed,1);
});
