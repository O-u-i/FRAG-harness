'use strict';
const test = require('node:test'), assert = require('node:assert/strict'), vm = require('node:vm');
const { linkSync, readFileSync, writeFileSync } = require('node:fs'), { join } = require('node:path');
const { execFileSync } = require('node:child_process');

function setup() {
  const commands = new Map(), requests = [], messages = [], panels = [], launches = [], folders = [];
  let root = 'synthetic-custom-state', choice = 0, configuration = 'synthetic-auth-never-in-Webview', file;
  const catalog = {workspace:{id:'synthetic', label:'Fixture $& </script>'}, items:[], approvalCurrent:false};
  const owned = {child:{exitCode:null,signalCode:null},installation:'synthetic-host',state:'synthetic-private-state',async stop(){},
    async request(route,body){requests.push({route,body});return catalog;}};
  const vscode = {workspace:{isTrusted:true,workspaceFolders:[{uri:{scheme:'file',fsPath:'synthetic-project'}}],getConfiguration:()=>({get:key=>({privateStateRoot:root, hostInstallation:owned.installation, evidenceMaxTokens:2048})[key]})},
    env:{clipboard:{readText:async()=>configuration},openExternal:async uri=>{folders.push(uri.fsPath);return true;}}, Uri:{file:fsPath=>({fsPath})},ViewColumn:{Beside:2},
    lm:{registerTool:()=>({dispose(){}})},commands:{registerCommand(name,fn){commands.set(name,fn);return {dispose(){}};}},
    window:{showQuickPick:async choices=>choices[choice],showOpenDialog:async()=>file?[file]:undefined,
      createWebviewPanel(){const panel={onDidDispose(){},reveal(){},webview:{cspSource:'synthetic',asWebviewUri:()=>({toString:()=> 'synthetic'}),
        onDidReceiveMessage(fn){panel.handle=fn;},async postMessage(value){messages.push(value);}}};panels.push(panel);return panel;}}};
  const module={exports:{}};
  vm.runInNewContext(readFileSync(join(__dirname,'../extension.cjs'),'utf8'),{module,__dirname:join(__dirname,'..'),process,URL,AbortController,Buffer,TextDecoder,
    require(name){if(name==='vscode')return vscode;if(name==='./host-launcher.cjs')return {launchHost:async(...args)=>{launches.push(args);return owned;}};
      if(name.startsWith('./'))return require('../'+name.slice(2));
      if(name==='node:fs')return {...require('node:fs'),readFileSync:()=>'<head></head>'};return require(name);}});
  module.exports.activate({subscriptions:[],globalStorageUri:{fsPath:'synthetic-global'}});
  return {commands,requests,messages,panels,launches,folders,choice:(value)=>choice=value,root:(value)=>root=value,file:(value)=>file=value};
}

test('clipboard import bypasses Webview secrets and locations report the running owner', async () => {
  const s = setup();
  await s.commands.get('frag.connectFC')();
  assert.deepEqual(s.launches[0],['synthetic-host','synthetic-project','synthetic-custom-state']);
  assert.equal(s.requests[0].route,'/api/manage/fc-connection-import');
  assert.equal(s.requests[0].body.configuration,'synthetic-auth-never-in-Webview');
  assert.match(s.panels[0].webview.html,/Fixture \$& \\u003c\/script>/);
  assert.doesNotMatch(s.panels[0].webview.html,/synthetic-auth-never-in-Webview/);
  await s.panels[0].handle({id:1, action:'locations-info',body:{}});
  const loc = s.messages.find(item=>item.id===1).value;
  assert.equal(loc.runtimeDatabase,join('synthetic-private-state','runtime.sqlite3'));
  assert.equal(loc.storageSource,'frag.privateStateRoot');
  assert.equal(loc.evidenceMaxTokens,2048);
  await s.commands.get('frag.openState')();
  assert.deepEqual(s.folders,['synthetic-private-state']);
  s.root('');
  await assert.rejects(s.commands.get('frag.start')(),/RELOAD_REQUIRED/);
  await s.commands.get('frag.stop')();
  await s.commands.get('frag.start')();
  assert.equal(s.launches[1][2],'synthetic-global');
  await s.panels[0].handle({id:2, action:'fc-connection-import',body:{configuration:'forged'}});
  await s.panels[0].handle({id:3, action:'fc-connection-open',body:{configuration:'forged'}});
  assert.equal(s.requests.length,1);
  assert.ok(!JSON.stringify(s.messages).includes('synthetic-auth-never-in-Webview'));
});

test('file picker import and cancelling do not expose or write the selected auth file', async () => {
  const repo = join(__dirname,'../../../..');
  const script = join(repo,'scripts','maintain-tmp.ps1');
  const run = execFileSync('pwsh',['-NoProfile','-File',script,'-NewRun','fc-auth-file-test','-Disposable','-OwnerProcessId',String(process.pid)],{encoding:'utf8'}).trim();
  try {
    const s = setup(), path = join(run,'synthetic.env');
    await s.commands.get('frag.settings')();
    s.choice(1);
    await s.panels[0].handle({id:1,action:'fc-connection-open',body:{}});
    assert.equal(s.messages.find(item=>item.id===1).value.cancelled,true);
    assert.equal(s.requests.length,0);
    writeFileSync(path,'synthetic-auth-file-sentinel');
    s.file({scheme:'file',fsPath:path});
    await s.panels[0].handle({id:2,action:'fc-connection-open',body:{}});
    assert.equal(s.requests[0].body.configuration,'synthetic-auth-file-sentinel');
    assert.equal(readFileSync(path,'utf8'),'synthetic-auth-file-sentinel');
    assert.ok(!JSON.stringify(s.messages).includes('synthetic-auth-file-sentinel'));
    const linked = join(run, 'linked.env');
    linkSync(path, linked);
    s.file({scheme:'file',fsPath:linked});
    await s.panels[0].handle({id:3,action:'fc-connection-open',body:{}});
    assert.equal(s.messages.find(item=>item.id===3).error,'FC_CONFIGURATION_FILE_INVALID');
    assert.equal(s.requests.length,1);
  } finally { execFileSync('pwsh',['-NoProfile','-File',script,'-CloseRun',run]); }
});
