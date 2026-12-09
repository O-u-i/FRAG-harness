"""Build private matching Host, Codex plugin and rollback VSIX packages."""
from hashlib import sha256
from datetime import datetime, timezone
from pathlib import Path
import json
import re
from runpy import run_path
import zipfile
ROOT=Path(__file__).resolve().parent.parent
VERSION=json.loads((ROOT/'package.json').read_text())['version']
DELIVERY=ROOT/'packages'/f'v{VERSION}'
OUT=DELIVERY
VIEW=ROOT/'.tmp/agents-dist'
BACKEND=['__init__.py','__main__.py','host.py','main.py','fc_reader.py','fc_connection.py','errors.py','request_spec.py','schemas/__init__.py','schemas/context_source.py','schemas/governance.py','schemas/memory.py','schemas/plugin.py','schemas/native.py','services/__init__.py','services/context_source_service.py','services/rag_markdown.py','services/memory_service.py','services/runtime_policy.py','services/source_index.py','services/evidence_tools.py','repositories/__init__.py','repositories/rag_index_repository.py','repositories/tool_store.py']
BACKEND += ['schemas/workflow.py', 'repositories/workflow_store.py',
    'services/workflow_budget.py', 'services/recommendation_workflow.py']
CODEX = ROOT/'integrations/codex'
CODEX_BACKEND = ['codex_protocol.py', 'codex_review.py', 'codex_host.py', 'codex_mcp.py']

def put(archive,source,destination):
    if not source.is_file() or source.is_symlink():
        raise ValueError('Missing or linked package input: '+source.name)
    archive.writestr(destination,source.read_bytes())

def build(fc_archive, codex_review=None):
    pins=(ROOT/'backend/frag_api/fc_reader.py').read_text()
    pin=re.search(r'^FC_ARCHIVE_SHA256 = "([a-f0-9]{64})"$',pins,re.M).group(1)
    fc_version=re.search(r'^FC_VERSION = "(\d+\.\d+\.\d+)"$',pins,re.M).group(1)
    if not fc_archive.is_file() or fc_archive.is_symlink() or sha256(fc_archive.read_bytes()).hexdigest()!=pin:
        raise ValueError('Supply the exact byte-pinned official Finance Core reader archive.')
    OUT.mkdir(parents=True,exist_ok=True)
    if not (VIEW/'index.html').is_file():raise ValueError('Build the management Webview first.')
    manifest=json.loads((ROOT/'integrations/vscode/bridge/package.json').read_text())
    if manifest['version']!=VERSION:raise ValueError('Backend and VSIX must match exactly.')
    host=OUT/f'frag-host-{VERSION}.zip'
    artifacts = []
    if codex_review is not None:
        windows = run_path(str(ROOT/'scripts/build-codex-review.py'))
        receipt = json.loads((codex_review/'review-receipt.json').read_text(encoding='utf-8'))
        if (receipt['sdk'] != windows['PIN']
                or receipt.get('sources') != {name: windows['digest'](CODEX/'windows'/name) for name in windows['REVIEW_SOURCES']}
                or receipt['files'] != {name: windows['digest'](codex_review/name) for name in windows['REVIEW_FILES'][:-1]}):
            raise ValueError('Review Window binary, notice or build receipt does not match.')
        plugin = OUT/f'frag-codex-{VERSION}.zip'
        manifest = CODEX/'plugin/frag-evidence.json'
        if json.loads(manifest.read_text())['version'] != VERSION:
            raise ValueError('Codex plugin and Host versions do not match.')
        with zipfile.ZipFile(plugin,'w',zipfile.ZIP_DEFLATED) as archive:
            put(archive,manifest,'plugin/plugin.json')
            put(archive,CODEX/'plugin/skills/frag-evidence/SKILL.md','plugin/skills/frag-evidence/SKILL.md')
            put(archive,CODEX/'prepare-project.ps1','prepare-project.ps1')
            put(archive,CODEX/'README.md','README.md')
            put(archive,ROOT/'LICENSE','LICENSE')
        artifacts.append(plugin)
    with zipfile.ZipFile(host,'w',zipfile.ZIP_DEFLATED) as archive:
        for name in BACKEND:put(archive,ROOT/'backend/frag_api'/name,'backend/frag_api/'+name)
        if codex_review is not None:
            for name in CODEX_BACKEND:
                put(archive,ROOT/'backend/frag_api'/name,'backend/frag_api/'+name)
            for name in windows['REVIEW_FILES']:
                put(archive,codex_review/name,'resources/codex/'+name)
            put(archive,CODEX/'README.md','resources/codex-setup.md')
        for name in ['pyproject.toml','uv.lock']:put(archive,ROOT/'backend'/name,'backend/'+name)
        put(archive,ROOT/'backend/LICENSE','backend/LICENSE')
        put(archive,ROOT/'LICENSE','resources/licenses/FRAG-harness-LICENSE.txt')
        # Only assets referenced by this build's entrypoint; stale fixed-cache output is never bundled.
        html=(VIEW/'index.html').read_text()
        assets=re.findall(r'(?:src|href)="\./(assets/[^"?#]+)"',html)
        if len(assets)!=2 or any('..' in Path(name).parts for name in assets):raise ValueError('Unexpected Webview entry assets.')
        put(archive,VIEW/'index.html','resources/dist/index.html')
        for name in assets:put(archive,VIEW/name,'resources/dist/'+name)
        put(archive,ROOT/'integrations/vscode/README.md','resources/install.md')
        put(archive,ROOT/'integrations/vscode/install-host.ps1','install-host.ps1')
        put(archive,fc_archive,f'resources/finance-core/finance-core-frag-plugin-v{fc_version}.zip')
        put(archive,ROOT/'integrations/finance-core-LICENSE.txt','resources/licenses/Finance-Core-LICENSE.txt')
        put(archive,ROOT/'integrations/dracula-LICENSE.txt','resources/licenses/Dracula-LICENSE.txt')
        notices=[f'Finance Core official reader {fc_version}: MIT; original license in Finance-Core-LICENSE.txt. The byte-pinned reader archive is unchanged.']
        notices.append('Dracula palette: MIT, Copyright (c) 2023 Dracula Theme; original license in Dracula-LICENSE.txt. Colors adapted for accessible muted text; no theme code copied. Source commit e22ebcc048b8aff586f9bc94db30ff5347070b42.')
        locked=json.loads((ROOT/'package-lock.json').read_text())['packages']
        for name in ['react','react-dom','scheduler']:
            package=ROOT/'node_modules'/name
            version=json.loads((package/'package.json').read_text())['version']
            if locked['node_modules/'+name]['version']!=version:raise ValueError('Installed dependency differs from lock.')
            put(archive,package/'LICENSE',f'resources/licenses/{name}-LICENSE.txt')
            notices.append(f'{name} {version}: MIT; original license in {name}-LICENSE.txt')
        notices.append('Backend wheels and Python/uv are not bundled; install locked dependencies separately.')
        if codex_review is not None:
            notices.append('FRAG Review uses Microsoft.Web.WebView2 1.0.4370.26 (BSD-3-Clause); see resources/codex/WebView2-LICENSE.txt and WebView2-NOTICE.txt. The Evergreen Runtime is not bundled.')
            notices.append('The optional Codex environment resolves MCP Python SDK 1.30.0 (MIT) and locked dependencies; their wheels carry the original notices and are not redistributed in the Host.')
        archive.writestr('resources/licenses/THIRD_PARTY_NOTICES.txt','\n'.join(notices)+'\n')
    bridge=ROOT/'integrations/vscode/bridge'
    vsix=OUT/f'frag-bridge-{VERSION}.vsix'
    icon='frag-mark.png'
    with zipfile.ZipFile(vsix,'w',zipfile.ZIP_DEFLATED) as archive:
        for name in ['package.json','extension.cjs','host-launcher.cjs','tool-result.cjs','evidence-preview.cjs','README.md',icon]:put(archive,bridge/name,'extension/'+name)
        put(archive,ROOT/'LICENSE','extension/LICENSE.txt')
        archive.writestr('[Content_Types].xml','''<?xml version="1.0" encoding="UTF-8"?><Types xmlns="http://schemas.openxmlformats.org/package/2006/content-types"><Default Extension="json" ContentType="application/json"/><Default Extension="cjs" ContentType="application/javascript"/><Default Extension="md" ContentType="text/markdown"/><Default Extension="txt" ContentType="text/plain"/><Default Extension="png" ContentType="image/png"/><Default Extension="vsixmanifest" ContentType="text/xml"/></Types>''')
        archive.writestr('extension.vsixmanifest',f'''<?xml version="1.0" encoding="UTF-8"?><PackageManifest Version="2.0.0" xmlns="http://schemas.microsoft.com/developer/vsx-schema/2011"><Metadata><Identity Language="en-US" Id="frag-bridge" Version="{VERSION}" Publisher="frag-local"/><DisplayName>FRAG Evidence Tools</DisplayName><Description xml:space="preserve">Read-only evidence tools for the native Local Agent.</Description><Icon>extension/{icon}</Icon><Properties><Property Id="Microsoft.VisualStudio.Code.Engine" Value="^1.140.0"/><Property Id="Microsoft.VisualStudio.Code.ExtensionKind" Value="ui"/></Properties></Metadata><Installation><InstallationTarget Id="Microsoft.VisualStudio.Code"/></Installation><Dependencies/><Assets><Asset Type="Microsoft.VisualStudio.Code.Manifest" Path="extension/package.json" Addressable="true"/><Asset Type="Microsoft.VisualStudio.Services.Content.Details" Path="extension/README.md" Addressable="true"/><Asset Type="Microsoft.VisualStudio.Services.Content.License" Path="extension/LICENSE.txt" Addressable="true"/><Asset Type="Microsoft.VisualStudio.Services.Icons.Default" Path="extension/{icon}" Addressable="true"/></Assets></PackageManifest>''')
    receipt=[{'file':p.name,'bytes':p.stat().st_size,'sha256':sha256(p.read_bytes()).hexdigest(),'artifactWrittenAt':datetime.fromtimestamp(p.stat().st_mtime,timezone.utc).isoformat()} for p in [host,*artifacts,vsix]]
    (OUT/'SHA256SUMS').write_text(''.join(f"{item['sha256']}  {item['file']}\n" for item in receipt), encoding='ascii')
    (OUT/f'receipt-{VERSION}.json').write_text(json.dumps(receipt,indent=2)+'\n');print(json.dumps(receipt,indent=2))

if __name__=='__main__':
    import argparse
    parser=argparse.ArgumentParser(description=__doc__);parser.add_argument('--output-dir',type=Path,default=OUT);parser.add_argument('--fc-archive',type=Path,required=True);parser.add_argument('--codex-review',type=Path,required=True);args=parser.parse_args();OUT=args.output_dir.resolve()
    if OUT!=DELIVERY and not OUT.is_relative_to((ROOT/'.tmp').resolve()):raise ValueError('Packages must use the current versioned delivery directory or ignored .tmp.')
    build(args.fc_archive.resolve(), args.codex_review.resolve())
