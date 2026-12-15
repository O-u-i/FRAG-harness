import { execFileSync } from 'node:child_process';
import { createHash } from 'node:crypto';
import { lstatSync, readFileSync } from 'node:fs';

const violations = [];
const privateParts = new Set(['.agents', '.codex', '.obsidian', '.tmp', 'private', 'personal', 'real-data',
  'imports', 'exports', 'attachments', 'agents.md', 'agents.override.md', 'fc.env', '.frag-codex-project', 'active-mcp.json']);
const forbiddenArtifact = /(^|\/)(\.env(?:\..+)?|.+\.env|\.fc-import-.*\.tmp|active-mcp\..*\.new|.+\.(?:sqlite3?|db)(?:[-.].*)?|.+\.(?:csv|tsv|xlsx?|pdf|docx?|png|jpe?g|webp|ico|pem|key|p12|pfx))$/i;
// The synthetic screenshot, artwork and cropped derivatives are byte-reviewed.
const reviewedAssets = new Map([
  ['docs/images/management.png', 'f4e6f5c3ca473e40fcb905c1532786e8e56168c2a081bf8227362b0961cc127b'],
  ['docs/images/frag-logo.png', '75fccd6bb370d040403cf6fd374604d9bb7d65b04799fc94ecb3adb78fe17ceb'],
  ['integrations/vscode/bridge/frag-mark.png', 'f7286af3c4b5d781298bb5632c0764157861ec8fd8bb92ddd99ec3a64716128f'],
  ['integrations/codex/windows/frag-mark.ico', '5da5070cc0f1730ce8f708683f9c304f840dd9fa7a87e5ffd5b3fae796df2899'],
]);

function gitPaths(...args) {
  return execFileSync('git', [...args, '-z'], { encoding: 'utf8' }).split('\0').filter(Boolean);
}

function blocked(name) {
  const lower = name.toLowerCase();
  return lower.split('/').some(part => privateParts.has(part) || part.startsWith('.local-'))
    || (lower.startsWith('local-sources/') && name !== 'local-sources/README.md')
    || /^\.github\/(?:agents|skills)\//.test(lower) || lower.startsWith('docs/codex-skills/')
    || lower === 'scripts/check-skill-lock.mjs' || lower === 'docs/history-transition.md'
    || (forbiddenArtifact.test(name) && !name.endsWith('.env.example') && !reviewedAssets.has(name));
}

function checkBytes(name, bytes, origin) {
  const report = reason => violations.push(name + ' (' + origin + '): ' + reason);
  const digest = reviewedAssets.get(name);
  if (digest) {
    if (createHash('sha256').update(bytes).digest('hex') !== digest) report('asset differs from reviewed bytes');
    return;
  }
  const source = bytes.toString('utf8');
  const assignments = /(?:FINANCE_CORE_(?:ACCESS|PLUGIN_READ)_TOKEN|FRAG_EXTENSION_TOKEN)\s*=\s*['"]?([^\s#'"]+)/gi;
  for (const [, value] of source.matchAll(assignments)) {
    if (!value.startsWith('<') && !value.startsWith('synthetic-') && !/^\{token\}(?:\\n)?$/.test(value)) {
      report('non-placeholder credential assignment');
      break;
    }
  }
  const bearer = /Bearer\s+([A-Za-z0-9._$<>~+\/{}=-]{12,})/gi;
  for (const [, value] of source.matchAll(bearer)) {
    if (!/^(?:<|\$\{|\{|synthetic-)/.test(value)) {
      report('non-placeholder Bearer credential');
      break;
    }
  }
  if (name === 'README.md' && /\b[A-Z]:\\|C:\/Users\/|\bSoren\b|\bXin\b|\bSFOS\b/i.test(source)) {
    report('personal identity, absolute machine path, or obsolete project label');
  }
}

// Inspect the actual staged blob, even if a later edit or deletion hid its contents on disk.
const staged = new Set(gitPaths('diff', '--cached', '--name-only', '--no-renames', '--diff-filter=ACMT'));
for (const entry of gitPaths('ls-files', '--stage')) {
  const tab = entry.indexOf('\t');
  const [mode, oid, stage] = entry.slice(0, tab).split(' ');
  const name = entry.slice(tab + 1);
  if (!['100644', '100755'].includes(mode) || stage !== '0') {
    violations.push(name + ': linked file, submodule or unresolved index entry');
  } else if (staged.has(name) && !blocked(name)) {
    checkBytes(name, execFileSync('git', ['cat-file', 'blob', oid], { maxBuffer: 32 * 1024 * 1024 }), 'index');
  }
}
for (const name of gitPaths('ls-files', '--cached', '--others', '--exclude-standard')) {
  if (blocked(name)) {
    violations.push(name + ': private state, source, agent instructions or unreviewed artifact');
    continue;
  }
  const info = lstatSync(name, { throwIfNoEntry: false });
  if (!info) continue;
  if (!info.isFile() || info.isSymbolicLink()) {
    violations.push(name + ': nonregular or linked repository input');
    continue;
  }
  checkBytes(name, readFileSync(name), 'worktree');
}

if (violations.length) {
  console.error('Repository-safety check failed:');
  violations.forEach(item => console.error('- ' + item));
  process.exit(1);
}
console.log('Repository-safety check passed: checked paths, staged changes, reviewed assets and credential patterns.');
