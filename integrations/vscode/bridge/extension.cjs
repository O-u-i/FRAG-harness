'use strict';
const vscode = require('vscode');
const { dirname, isAbsolute, join } = require('node:path');
const { readFileSync, openSync, closeSync, readSync, lstatSync, fstatSync } = require('node:fs');
const { randomBytes } = require('node:crypto');
const { launchHost } = require('./host-launcher.cjs');
const { canonical, digest, fitPack, omit } = require('./tool-result.cjs');
const { preview } = require('./evidence-preview.cjs');
const LOCAL_ACTIONS = new Set(['ui-preferences-read','ui-preferences-save','settings-open','state-open','locations-info','fc-connection-open']);
const ACTIONS = new Set(['overview','run-get','source-save','source-status','source-build','plan-confirm','fc-connection-check','memory-candidate','memory-revise','memory-promote','memory-retire','memory-versions','memory-conflict','memory-resolve','memory-recommend', ...LOCAL_ACTIONS]);
const DELIVERY_SETTINGS = ['frag.evidenceMaxTokens', 'frag.privateStateRoot', 'frag.hostInstallation'];
const PREVIEW_MS = 5 * 60 * 1000;
const AUTH_LIMIT = 16 * 1024;
const PREFERENCE_KEY = 'frag.presentation.v1';
const PREFERENCE_DEFAULTS = { theme: 'system', density: 'compact', motion: true, runLimit: 50, advanced: false };
function normalizePreferences(value, strict = false) {
  const input = value && typeof value === 'object' && !Array.isArray(value) ? value : {};
  if (strict && (Object.keys(input).sort().join(',') !== Object.keys(PREFERENCE_DEFAULTS).sort().join(',') ||
      !['system','dracula','living'].includes(input.theme) || !['compact','comfortable'].includes(input.density) ||
      typeof input.motion !== 'boolean' || ![25,50,100,200].includes(input.runLimit) || typeof input.advanced !== 'boolean')) throw new Error('UI_PREFERENCES_INVALID');
  return { theme: ['system','dracula','living'].includes(input.theme) ? input.theme : PREFERENCE_DEFAULTS.theme,
    density: ['compact','comfortable'].includes(input.density) ? input.density : PREFERENCE_DEFAULTS.density,
    motion: typeof input.motion === 'boolean' ? input.motion : PREFERENCE_DEFAULTS.motion,
    runLimit: [25,50,100,200].includes(input.runLimit) ? input.runLimit : PREFERENCE_DEFAULTS.runLimit,
    advanced: typeof input.advanced === 'boolean' ? input.advanced : PREFERENCE_DEFAULTS.advanced };
}
let host, starting, panel;
function readAuthFile(uri) {
  if (uri.scheme !== 'file' || !isAbsolute(uri.fsPath) || /^[\\/]{2}/.test(uri.fsPath)) throw new Error('FC_CONFIGURATION_FILE_INVALID');
  let file;
  try {
    for (let parent = dirname(uri.fsPath); ; parent = dirname(parent)) {
      const info = lstatSync(parent);
      if (!info.isDirectory() || info.isSymbolicLink()) throw new Error();
      if (parent === dirname(parent)) break;
    }
    const before = lstatSync(uri.fsPath);
    if (!before.isFile() || before.nlink !== 1 || before.size > AUTH_LIMIT) throw new Error();
    file = openSync(uri.fsPath, 'r');
    const info = fstatSync(file);
    const changed = next => ['dev','ino','size','mtimeMs','ctimeMs'].some(key => info[key] !== next[key]);
    if (changed(before)) throw new Error();
    const buffer = Buffer.alloc(AUTH_LIMIT + 1);
    const size = readSync(file, buffer);
    if (size !== info.size || changed(fstatSync(file)) || changed(lstatSync(uri.fsPath))) throw new Error();
    return new TextDecoder('utf-8', { fatal: true }).decode(buffer.subarray(0, size));
  } catch {
    throw new Error('FC_CONFIGURATION_FILE_INVALID');
  } finally { if (file !== undefined) closeSync(file); }
}
function activate(context) {
  function locations() {
    const config = vscode.workspace.getConfiguration('frag');
    const configured = config.get('privateStateRoot');
    return {
      installation: config.get('hostInstallation') || join(process.env.LOCALAPPDATA, 'FRAG', 'host', '1.16.0'),
      storage: configured || context.globalStorageUri.fsPath,
      storageSource: configured ? 'frag.privateStateRoot' : 'VS Code globalStorageUri',
    };
  }
  function tokenCap() {
    const value = vscode.workspace.getConfiguration('frag').get('evidenceMaxTokens') ?? 0;
    if (!Number.isSafeInteger(value) || value < 0) throw new Error('TOOL_TOKEN_BUDGET_INVALID_SETTINGS');
    return value;
  }
  async function start() {
    if (!vscode.workspace.isTrusted || vscode.env.remoteName || vscode.workspace.workspaceFolders?.length !== 1 || vscode.workspace.workspaceFolders[0].uri.scheme !== 'file') {
      throw new Error('FRAG requires one trusted local desktop workspace.');
    }
    const { installation, storage, storageSource } = locations();
    if (host && host.child.exitCode === null && host.child.signalCode === null) {
      if (host.storage !== storage || host.installation !== installation) throw new Error('FRAG_RELOAD_REQUIRED_AFTER_LOCATION_CHANGE');
      return host;
    }
    if (starting) return starting;
    starting = launchHost(installation, vscode.workspace.workspaceFolders[0].uri.fsPath, storage)
      .then(owned => Object.assign(owned, { storage, storageSource }));
    try { host = await starting; return host; } finally { starting = undefined; }
  }
  async function stop() {
    if (starting) await starting.catch(() => {});
    if (host) { await host.stop(); host = undefined; }
  }
  async function connectFC() {
    const clipboard = 'Import copied FC configuration', file = 'Choose local FC auth file…';
    const choice = await vscode.window.showQuickPick([clipboard, file], { title: 'Connect Finance Core',
      placeHolder: 'Import the complete configuration from Finance Core Settings. Do not paste it in Chat.' });
    if (!choice) return { cancelled: true };
    let configuration;
    if (choice === clipboard) {
      try { configuration = await vscode.env.clipboard.readText(); }
      catch { throw new Error('FC_CLIPBOARD_UNAVAILABLE'); }
    } else {
      const selected = await vscode.window.showOpenDialog({ canSelectMany: false, canSelectFolders: false,
        title: 'Choose existing FC auth configuration', openLabel: 'Validate and import' });
      if (!selected?.length) return { cancelled: true };
      configuration = readAuthFile(selected[0]);
    }
    if (typeof configuration !== 'string' || !configuration.trim() || Buffer.byteLength(configuration) > AUTH_LIMIT) throw new Error('FC_CONFIGURATION_INVALID');
    return (await start()).request('/api/manage/fc-connection-import', { configuration });
  }
  async function localAction(action, body = {}) {
    if (action === 'ui-preferences-save') {
      const value = normalizePreferences(body, true);
      if (!context.globalState?.update) throw new Error('UI_PREFERENCES_UNAVAILABLE');
      try { await context.globalState.update(PREFERENCE_KEY, value); } catch { throw new Error('UI_PREFERENCES_SAVE_FAILED'); }
      return value;
    }
    if (!body || typeof body !== 'object' || Array.isArray(body) || Object.keys(body).length) throw new Error('UI_PREFERENCES_INVALID');
    if (action === 'fc-connection-open') return connectFC();
    if (action === 'ui-preferences-read') return normalizePreferences(context.globalState?.get(PREFERENCE_KEY));
    if (action === 'settings-open') {
      try { await vscode.commands.executeCommand('workbench.action.openSettings', 'frag'); } catch { throw new Error('SETTINGS_OPEN_FAILED'); }
      return { opened: true };
    }
    if (action === 'state-open') {
      const owned = await start();
      if (!await vscode.env.openExternal(vscode.Uri.file(owned.state))) throw new Error('FRAG_PRIVATE_STATE_FOLDER_OPEN_FAILED');
      return { opened: true };
    }
    if (action === 'locations-info') {
      const owned = await start();
      return { stateRoot: owned.state, hostRoot: owned.installation, storageRoot: owned.storage, storageSource: owned.storageSource,
        runtimeDatabase: join(owned.state, 'runtime.sqlite3'), indexRoot: join(owned.state, 'rag', 'native'), evidenceMaxTokens: tokenCap() };
    }
    throw new Error('LOCAL_ACTION_INVALID');
  }
  context.subscriptions.push({ dispose() { void stop(); } });
  for (const name of ['frag_search','frag_read','frag_fc_read']) {
    context.subscriptions.push(vscode.lm.registerTool(name, {
      prepareInvocation() { return { invocationMessage: 'Reading authorized FRAG evidence' }; },
      async invoke(options, cancellation) {
        const owned = await start();
        if (cancellation.isCancellationRequested) throw new vscode.CancellationError();
        const abort = new AbortController();
        const counting = new vscode.CancellationTokenSource();
        let pack, handedOff = false, cancelled = false, cancellationReceipt;
        function recordCancellation() {
          if (pack && !cancellationReceipt) cancellationReceipt = owned.request('/api/tools/complete', {
            runId: pack.runId, cancelled: true,
          }).catch(() => {});
          return cancellationReceipt;
        }
        function cancel() {
          if (abort.signal.aborted) return;
          cancelled = true;
          abort.abort();
          counting.cancel();
          // Don't wait for a slow upstream revision check before cancelling its pending delivery.
          void recordCancellation();
        }
        const listener = cancellation.onCancellationRequested(cancel);
        const configListener = vscode.workspace.onDidChangeConfiguration?.(event => {
          if (DELIVERY_SETTINGS.some(key => event.affectsConfiguration(key))) cancel();
        });
        const deadline = Date.now() + PREVIEW_MS;
        const expiry = setTimeout(cancel, PREVIEW_MS);
        try {
          const maxTokens = tokenCap();
          const tokenizer = options.tokenizationOptions;
          if (maxTokens && !tokenizer) throw new Error('TOOL_TOKEN_BUDGET_REQUIRES_TOKENIZER');
          pack = await owned.request('/api/tools/' + name, options.input, abort.signal);
          const initial = canonical(pack);
          const confirm = (text, beforeCount) => preview(vscode, text, { counting: beforeCount, timeout: deadline - Date.now(), signal: abort.signal });
          if (!await confirm(initial, !!tokenizer)) cancel();
          if (abort.signal.aborted || cancellation.isCancellationRequested) throw new vscode.CancellationError();
          const fitted = await fitPack(pack, tokenizer, counting.token, maxTokens);
          const exact = fitted.omitted.length ? canonical(omit(pack, fitted.omitted)) : initial;
          if (exact !== initial && !await confirm(exact, false)) cancel();
          if (abort.signal.aborted || cancellation.isCancellationRequested || tokenCap() !== maxTokens || Date.now() >= deadline) {
            cancel();
            throw new vscode.CancellationError();
          }
          const result = await owned.request('/api/tools/complete', { runId: pack.runId, omittedEvidenceIds: fitted.omitted,
            tokenCount: fitted.tokens, maxTokens, hostTokenBudget: tokenizer?.tokenBudget ?? null, approvedDigest: digest(exact) }, abort.signal);
          if (abort.signal.aborted || cancellation.isCancellationRequested) throw new vscode.CancellationError();
          if (canonical(result) !== exact) throw new Error('TOOL_RESULT_FAILED');
          handedOff = true;
          return new vscode.LanguageModelToolResult([new vscode.LanguageModelTextPart(exact)]);
        } catch (error) {
          if (pack && !handedOff) {
            if (cancelled || cancellation.isCancellationRequested) await recordCancellation();
            else await owned.request('/api/tools/complete', {runId: pack.runId, failure: error.message?.includes('TOKEN_BUDGET') ? 'TOOL_TOKEN_BUDGET_TOO_SMALL' : 'TOOL_RESULT_FAILED'}).catch(() => {});
          }
          if (cancelled || cancellation.isCancellationRequested) throw new vscode.CancellationError();
          throw new Error(/^[A-Z][A-Z_]{5,79}$/.test(error.message || '') ? error.message : 'TOOL_RESULT_FAILED');
        } finally {
          clearTimeout(expiry);
          counting.dispose();
          listener.dispose();
          configListener?.dispose();
          // UI delivery must never change a persisted tool's success/error outcome.
          try { if (panel) void panel.webview.postMessage({ type: 'runsChanged' }).then(undefined, () => {}); }
          catch { /* A closing Webview must not mask a tool result. */ }
        }
      },
    }));
  }
  async function open(page, sourceId = '', fcCatalog) {
    const owned = await start();
    if (!panel) {
      panel = vscode.window.createWebviewPanel('frag.management', 'FRAG · 1.16.0', vscode.ViewColumn.Beside, {
        enableScripts: true, localResourceRoots: [vscode.Uri.file(join(owned.installation, 'resources', 'dist'))],
      });
      panel.iconPath = vscode.Uri.file(join(__dirname, 'frag-mark.png'));
      const webview = panel.webview, nonce = randomBytes(16).toString('hex');
      const base = webview.asWebviewUri(vscode.Uri.file(join(owned.installation,'resources','dist'))).toString();
      const html = readFileSync(join(owned.installation,'resources','dist','index.html'), 'utf8');
      // Catalog metadata only; escape closing tags and keep it out of persistent view state.
      const initialCatalog = JSON.stringify(fcCatalog ?? null).replace(/</g, '\\u003c');
      webview.html = html.replace(/(src|href)="\.\/([^\"]+)"/g, (_, attr, path) => `${attr}="${base}/${path}"`)
        .replace(/<script /g, `<script nonce="${nonce}" `)
        .replace('<head>', () => `<head><meta http-equiv="Content-Security-Policy" content="default-src 'none'; script-src 'nonce-${nonce}'; style-src ${webview.cspSource}; img-src ${webview.cspSource} data:; font-src 'none'; connect-src 'none';"><script nonce="${nonce}">globalThis.FRAG_INITIAL_PAGE=${JSON.stringify(page)};globalThis.FRAG_INITIAL_SOURCE_ID=${JSON.stringify(sourceId)};globalThis.FRAG_INITIAL_FC=${initialCatalog};</script>`);
      panel.onDidDispose(() => { panel = undefined; });
      webview.onDidReceiveMessage(async message => {
        if (!message || typeof message.id !== 'number' || !ACTIONS.has(message.action)) return;
        try { const value = LOCAL_ACTIONS.has(message.action) ? await localAction(message.action, message.body) : await (await start()).request('/api/manage/' + message.action, message.body || {});
          await webview.postMessage({ id: message.id, value });
        } catch (error) { await webview.postMessage({ id: message.id, error: error.message }); }
      }, undefined, context.subscriptions);
    }
    panel.reveal(vscode.ViewColumn.Beside);
    await panel.webview.postMessage({ page, sourceId, fcCatalog });
  }
  for (const page of ['settings','runs','memory']) context.subscriptions.push(vscode.commands.registerCommand('frag.' + page, () => open(page)));
  context.subscriptions.push(vscode.commands.registerCommand('frag.start', start));
  context.subscriptions.push(vscode.commands.registerCommand('frag.stop', stop));
  context.subscriptions.push(vscode.commands.registerCommand('frag.connectFC', async () => {
    const value = await connectFC();
    if (!value.cancelled) await open('settings', 'finance-core', value);
  }));
  context.subscriptions.push(vscode.commands.registerCommand('frag.openState', async () => {
    const owned = await start();
    if (!await vscode.env.openExternal(vscode.Uri.file(owned.state))) throw new Error('FRAG_PRIVATE_STATE_FOLDER_OPEN_FAILED');
  }));
  context.subscriptions.push(vscode.commands.registerCommand('frag.openFC', async () => {
    const url = vscode.workspace.getConfiguration('frag').get('financeCoreUI') || 'http://127.0.0.1:5174';
    const parsed = new URL(url);
    if (!['http:','https:'].includes(parsed.protocol) || !['127.0.0.1','localhost','[::1]'].includes(parsed.hostname) || parsed.username || parsed.password) throw new Error('Use a loopback Finance Core UI URL without credentials.');
    await vscode.env.openExternal(vscode.Uri.parse(parsed.toString()));
  }));
  return { start, stop };
}
module.exports = { activate };
