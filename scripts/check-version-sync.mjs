import { readFileSync } from 'node:fs';
const sources = new Map();
function read(path) {
 if (!sources.has(path)) sources.set(path, readFileSync(path,'utf8').replaceAll('\r\n','\n'));
 return sources.get(path);
}
const manifest=JSON.parse(read('package.json')), lock=JSON.parse(read('package-lock.json'));
const version=manifest.version;
const reader=read('backend/frag_api/fc_reader.py');
const readerVersion=reader.match(/^FC_VERSION = "(\d+\.\d+\.\d+)"/m)?.[1];
const apiVersion=reader.match(/^FC_API_VERSION = "(\d+\.\d+\.\d+)"/m)?.[1];
const fcVersion=read('README.md').match(/\| Optional finance \| Finance Core (\d+\.\d+\.\d+)/)?.[1];
const extension=read('integrations/vscode/bridge/extension.cjs');
const checks={
 'package locks':lock.version===version&&lock.packages[''].version===version,
 'backend version':read('backend/pyproject.toml').includes(`version = "${version}"`) && read('backend/uv.lock').includes(`name = "frag-harness-backend"\nversion = "${version}"`),
 'health version':read('backend/frag_api/main.py').includes(`VERSION = "${version}"`),
 'source contract':read('backend/frag_api/schemas/governance.py').includes(`HOST_VERSION = "${version}"`),
 'Webview title':read('index.html').includes(`<title>FRAG ${version}</title>`)&&read('src/management/main.tsx').includes(`<span>${version}</span>`),
 'VSIX manifest':JSON.parse(read('integrations/vscode/bridge/package.json')).version===version,
 'VS Code default Host and panel':extension.includes(`'FRAG', 'host', '${version}'`) && extension.includes(`'FRAG · ${version}'`),
 'Codex plugin manifest':JSON.parse(read('integrations/codex/plugin/frag-evidence.json')).version===version,
 'Codex setup':read('integrations/codex/README.md').startsWith(`# FRAG for Windows Codex ${version}`),
 'launcher':read('integrations/vscode/bridge/host-launcher.cjs').includes(`VERSION = '${version}'`),
 'installer':read('integrations/vscode/install-host.ps1').includes(`FRAG\u005c\u005chost\u005c\u005c${version}`)||read('integrations/vscode/install-host.ps1').includes(`FRAG\\host\\${version}`),
 'README':read('README.md').startsWith(`# FRAG-harness ${version}`),
 'diagram':JSON.parse(read('docs/architecture/native-tools/workflow.json')).meta.title.includes(version),
};
for (const path of ['integrations/vscode/README.md','integrations/vscode/bridge/README.md',
 'docs/manual-acceptance.md','docs/management-ui.md','docs/finance-core-plugin-handoff.md']) {
 checks[path+' title']=read(path).split(/\r?\n/,1)[0].endsWith(' '+version);
}
for (const path of ['backend/tests/test_native_tools.py','backend/tests/test_fc_connection.py']) {
 const expectations=[...read(path).matchAll(/\[['"]serviceVersion['"]\]\s*==\s*['"](\d+\.\d+\.\d+)['"]/g)];
 checks[path+' health expectations']=expectations.length>0 && expectations.every(match=>match[1]===version);
}
for (const path of ['README.md','integrations/codex/README.md','docs/finance-core-plugin-handoff.md']) {
 const text=read(path).replaceAll('**','').replace(/\s+/g,' ');
 checks[path+' FC version']=!!fcVersion && text.match(/\b(?:Finance Core|FC) (\d+\.\d+\.\d+)\b/)?.[1]===fcVersion;
}
for (const path of ['README.md','integrations/codex/README.md','docs/finance-core-plugin-handoff.md',
 'integrations/vscode/README.md','integrations/vscode/bridge/package.json','src/management/finance-core.tsx']) {
 const text=read(path).replaceAll('**','').replace(/\s+/g,' ');
 checks[path+' reader/API pins']=!!readerVersion && !!apiVersion
   && text.includes('reader '+readerVersion+' ') && text.includes('API '+apiVersion);
}
for (const field of ['FC_ARCHIVE_SHA256','FC_INSTALLED_DIGEST']) {
 const digest=reader.match(new RegExp('^'+field+' = "([a-f0-9]{64})"$','m'))?.[1];
 checks['reader '+field]=!!digest && read('docs/finance-core-plugin-handoff.md').includes(digest);
}
const archives = [...read('README.md').matchAll(/finance-core-frag-plugin-v(\d+\.\d+\.\d+)\.zip/g)];
checks['reader archive examples']=archives.length>0 && archives.every(match=>match[1]===readerVersion);
for(const path of ['README.md','integrations/vscode/README.md','integrations/vscode/bridge/README.md']) {
 const refs=[...read(path).matchAll(/frag-(?:host|bridge)-(\d+\.\d+\.\d+)\.(?:zip|vsix)/g)];
 checks[path+' examples']=refs.every(m=>m[1]===version);
}
for(const path of ['README.md','integrations/codex/README.md']) {
 checks[path+' Codex installer']=read(path).includes(`-PackageDir .\\packages\\v${version} -DesktopShortcut`);
}
const bad=Object.entries(checks).filter(([,ok])=>!ok).map(([label])=>label);
if(bad.length) throw new Error('Version mismatch: '+bad.join(', '));
console.log(`Version surfaces synchronized: ${version}.`);
