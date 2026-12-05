'use strict';
const { randomBytes } = require('node:crypto');
const html = text => text.replace(/[&<>]/g, c => ({'&':'&amp;', '<':'&lt;', '>':'&gt;'})[c]);

/** Isolated, disposable local panel; no management RPC, external resources or view state. */
function preview(vscode, payload, { counting, timeout, signal }) {
  if (signal.aborted || timeout <= 0) return Promise.resolve(false);
  const panel = vscode.window.createWebviewPanel('frag.evidencePreview', 'FRAG · Review evidence', vscode.ViewColumn.Beside,
    { enableScripts: true, localResourceRoots: [] });
  const nonce = randomBytes(16).toString('hex');
  return new Promise(resolve => {
    let completed = false;
    const disposables = [];
    function finish(approved, close = true) {
      if (completed) return;
      completed = true;
      clearTimeout(timer);
      signal.removeEventListener('abort', cancel);
      for (const disposable of disposables) disposable.dispose();
      if (close) {
        try { panel.dispose(); } catch { approved = false; }
      }
      resolve(approved);
    }
    const cancel = () => finish(false);
    const timer = setTimeout(cancel, timeout);
    disposables.push(panel.onDidDispose(() => finish(false, false)));
    disposables.push(panel.webview.onDidReceiveMessage(message => {
      if (message === 'approve' || message === 'cancel') finish(message === 'approve' && !signal.aborted);
    }));
    signal.addEventListener('abort', cancel, { once: true });
    try {
      panel.webview.html = `<!doctype html><html lang="en"><head><meta charset="utf-8">
      <meta http-equiv="Content-Security-Policy" content="default-src 'none'; style-src 'nonce-${nonce}'; script-src 'nonce-${nonce}';">
      <meta name="viewport" content="width=device-width, initial-scale=1">
      <style nonce="${nonce}">body{padding:1rem;color:var(--vscode-foreground);font-family:var(--vscode-font-family)}
      pre{white-space:pre-wrap;overflow-wrap:anywhere;user-select:text;padding:1rem;border:1px solid var(--vscode-panel-border);
      background:var(--vscode-textCodeBlock-background);direction:ltr;unicode-bidi:isolate}
      button{font:inherit;padding:.5rem .75rem;margin:.5rem .5rem .5rem 0}</style></head><body>
      <h1>${counting ? 'Review evidence before token counting' : 'Review exact evidence for handoff'}</h1>
      <p>${counting ? 'The VS Code tokenizer will receive this text. If fitting removes evidence, you will review the final payload separately.' :
        'Only the text below will be returned by this FRAG tool call.'}</p>
      <p>Confirm the selected model and provider in native Chat. FRAG cannot identify them or verify their routing or retention. Cancel if this scope is not intended or you cannot verify the model.</p>
      <label><input type="checkbox" id="checked"> I verified the selected model/provider and approve this evidence scope for this call.</label><br>
      <button id="approve" disabled>${counting ? 'Allow token counting and unchanged handoff' : 'Approve exact handoff'}</button>
      <button id="cancel">Cancel</button>
      <pre tabindex="0" aria-label="Exact evidence payload">${html(payload)}</pre>
      <script nonce="${nonce}">
        const vscode = acquireVsCodeApi(), checked = document.getElementById('checked'), approve = document.getElementById('approve');
        approve.disabled = !checked.checked;
        checked.onchange = () => { approve.disabled = !checked.checked; };
        approve.onclick = () => { if (checked.checked) vscode.postMessage('approve'); };
        document.getElementById('cancel').onclick = () => vscode.postMessage('cancel');
      </script></body></html>`;
    } catch { finish(false); }
  });
}
module.exports = { preview };
