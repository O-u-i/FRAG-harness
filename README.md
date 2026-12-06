# FRAG-harness 1.16.0

A **local evidence harness for Codex and VS Code**: read-only tools for
authorized sources, bounded evidence packs, tool Runs and human-reviewed Memory.
The native host owns chat and models; FRAG is not a separate chat app or agent
runtime. The Windows Codex integration is an acceptance candidate; the
existing VS Code host is retained until explicit cutover.

[![Original code: MIT](https://img.shields.io/badge/original_code-MIT-blue.svg)](LICENSE)
[![GitHub repository](https://img.shields.io/badge/GitHub-FRAG--harness-181717?logo=github)](https://github.com/O-u-i/FRAG-harness)

[Issues](https://github.com/O-u-i/FRAG-harness/issues) · [Pull requests](https://github.com/O-u-i/FRAG-harness/pulls)

## Features

- Search and read explicitly authorized local sources with revision-bound evidence.
- Review the exact evidence before handoff, inspect completed Runs and pin human-reviewed Memory.
- Optionally answer factual questions with approved Finance Core account, report and Portfolio Review evidence.

FRAG reads existing files, whether real or supplied by another application. It
does not create a synthetic workspace, write to Finance Core or run investment recommendations.

## Stack

| Layer | Technology |
| --- | --- |
| Desktop integration | Project-scoped Codex MCP `stdio`; retained VS Code Language Model Tools |
| Management | React 19, TypeScript, Vite; FRAG Review (Windows WebView2) or VS Code Webview |
| Local backend | Python 3.12, FastAPI, SQLite FTS5 |
| Optional finance | Finance Core 3.13.0, API 3.12.0, exact-pinned official reader 1.12.0 (protocol 2) |

## Windows Codex acceptance candidate

See [dedicated project setup, acceptance and rollback](integrations/codex/README.md).
Use the local plugin with the matching Host in a dedicated trusted project;
do not activate it globally. Review approvals in the separate FRAG window.
Codex starts with empty isolated state and does not import VS Code data.
Do not attach real sources or retire VS Code until the desktop isolation,
whole-payload and real-source acceptance gates pass.

## First install

The following instructions are for the retained **VS Code** integration.
Requirements: Windows, VS Code 1.140+, Git, PowerShell 7 (`pwsh`), `uv`,
Python 3.12 and a tool-capable native model.

**Use a matching build:** [build the current source](#development), or use
`frag-host-1.16.0.zip`, `frag-bridge-1.16.0.vsix` and `receipt-1.16.0.json`
from the same build's local `packages/v1.16.0/` directory. These files are not
included in a source checkout. A package is not proof of installation or
human acceptance.

1. Obtain the Host ZIP, VSIX and receipt from the same build. Compare both files' SHA-256 hashes with that receipt, then put the ZIP and VSIX in Downloads.
2. In **PowerShell 7**, extract the Host and run its installer:

```powershell
$ErrorActionPreference = 'Stop'
$Zip = Join-Path $env:USERPROFILE 'Downloads/frag-host-1.16.0.zip'
$Bundle = Join-Path $env:USERPROFILE 'Downloads/frag-host-1.16.0'
Expand-Archive -LiteralPath $Zip -DestinationPath $Bundle
pwsh -NoProfile -File (Join-Path $Bundle 'install-host.ps1')
```

The installer creates `%LOCALAPPDATA%/FRAG/host/1.16.0` and initializes locked Python dependencies. It refuses existing targets: retain failed installations for inspection and choose a new extraction folder if needed. Use the extracted bundle's installer, not the source checkout's copy.

3. In the **main VS Code window**, open your project. Run **Extensions: Install from VSIX**, select the matching VSIX, then **Developer: Reload Window**. Leave `frag.hostInstallation` empty for the default Host; an explicit old path overrides it.
4. Select **Local → Agent → your model**. Test ordinary chat with FRAG tools disabled first. Keep credentials in VS Code's native secure settings.
5. Create the sample file in [Usage](#usage) outside FRAG, or choose an existing nonsecret file. Run **FRAG: Open Settings**, set its directory and file scope, **Save authorization**, then **Build / Refresh index**. No source is discovered or indexed automatically.
6. Enable `frag_search` and `frag_read` in Chat's tools picker, then try the example below.

Saving a source permits preparation, not model handoff. Each result has a separate
review. These controls do not sandbox the Agent's other tools.

## Usage

Before building the index, put a `demo.md` in a nonsecret folder with
the sentence `The demo review happens on Friday.` Use source ID `kb`, then ask:

> Use frag_search to find demo review in source kb. Use frag_read on the returned evidence, then answer: when does the demo review happen? Cite the evidence.

Review each exact payload in the **FRAG · Review evidence** tab. Confirm the
model/provider in native Chat before approving it. If token fitting removes
evidence, review the resulting payload again. **FRAG: Open Runs** shows
completed Search and Read results. Check the native answer separately against
the cited file and section.

### Use a local portfolio as evidence

Add a source such as `portfolio` with the repository root and **Only exact
files listed below**. Enter one concrete relative file per line: for example,
the chosen Article edition's `index.md` or `paper.tex`, Literature note `.md`
files, or the Architecture source `.md`. Keep private reviews, unpublished
material you did not choose, financial captures, generated pages and build
outputs off the list. Save and build the index, then ask the Agent to
`frag_search` the `portfolio` source and `frag_read` the relevant matches.
Evidence carries a file path, section or LaTeX line-range locator, and revision.
FRAG does not compile LaTeX, follow includes or conflate different editions.

Use the same tools with other directories. No Portfolio-specific tool or
Skill is required. An optional native Skill can guide a repeatable research
workflow; it does not grant access, alter the index or bypass payload review.

## Management

Open **FRAG: Open Settings** for Sources, **Runs** for evidence and **Memory** for
reviewed background. The appearance button controls theme, density, motion and
visible Run count. **Check index** shows readiness and document/chunk counts for
a saved local source. Developer JSON is optional; historical workflow receipts
are read-only and separate from evidence Runs. See the [management guide](docs/management-ui.md).

## FRAG runtime settings

| FRAG control | What it does |
| --- | --- |
| Search and Read | SQLite FTS5 ranks keyword matches using BM25, keeps distinct parent sections, and returns bounded excerpts. Read expands only IDs from a completed Search. This is not embedding search or model-based compression. |
| `frag.evidenceMaxTokens` | Machine-scoped User Setting, per tool result. `0` uses the native budget if available; otherwise only the byte limit applies. A positive integer requires the native tokenizer and uses the smaller of the two budgets. |
| Pack limits and review | Up to 16 KiB of redacted JSON. Optional evidence can be omitted by ID; required evidence and selected applicable Memory stay whole or the call fails. Review before any token counting; changed bytes require a second approval. Closing, cancelling or timing out refuses the pending payload. |
| Storage and Host | `frag.privateStateRoot` selects the private storage container and `frag.hostInstallation` selects the versioned backend. Use **Folders & storage** to see effective locations before changing them. |

If a call reports `TOOL_TOKEN_BUDGET_REQUIRES_TOKENIZER`, that invocation did
not provide a native tokenizer. Leave the cap at `0` if the 16 KiB byte limit
is sufficient for your workflow.

VS Code owns the model, provider, chat, tool policy, model context window,
reasoning, cost and final output. FRAG cannot verify the current model/provider
identity, block native Send, control the provider's retention or measure total
chat usage. A completed Run means FRAG finalized that evidence, not that the
host consumed it or that the model's answer is correct.

## Private state and location

FRAG keeps source approvals, indexes, Runs, reviewed Memory, reader files and the
optional secret `fc.env` **outside the source project and Host installation**.
By default it uses VS Code's extension storage, with a separate
`projects/<project-hash>/` directory for each canonical project path. On standard
Windows VS Code this is usually:

```text
%APPDATA%/Code/User/globalStorage/frag-local.frag-bridge/projects/<project-hash>/
```

Portable builds and other VS Code editions/profiles may differ. Settings →
**Folders & storage** shows the actual `runtime.sqlite3` and `rag/native` index
directory. **FRAG: Open Private State Folder** opens the exact project directory
in Explorer. The hash is an isolation key, not encryption.
Keep the same project path, instance and profile to retain the default state;
moving the source project changes its identity. Never commit or share this folder.

### Choose a custom location

In VS Code **User Settings**, search `@id:frag.privateStateRoot` and set **FRAG:
Private State Root** to an absolute private local folder. This machine-scoped
setting is not a project `.vscode/settings.json` value. FRAG appends
`projects/<project-hash>/`; do not point it at an individual hash folder.
Relative paths, UNC network paths, links/junctions and roots overlapping the project
or Host are rejected. Use a local disk, not a mapped network drive or a shared,
cloud-synced or Git-tracked folder.

**Stop the backend before changing the setting, then reload the window.** Selecting
a new root never moves, deletes or merges old state: an empty root starts with
empty approvals, Runs and Memory. Back up the old state while stopped; preserving
it at another location requires a separately reviewed offline migration. Clearing
the setting returns to the original VS Code location. No storage setting changes
native model credentials or the Finance Core Vault location.

## Update

Keep the **same project, VS Code instance and profile**.

1. Locate private state with **FRAG: Open Private State Folder** and back up outside Git.
2. Run **FRAG: Stop Evidence Backend**. Install the new matching Host/VSIX in a new versioned directory; keep the old Host for rollback.
3. Clear or update explicit `frag.hostInstallation`, then reload the same window. Test ordinary chat, then Search/Read.
4. Refresh changed indexes and reconfirm stale Memory pins only as required. For FC, check or import the connection and save a fresh FRAG subset. Never erase state or recreate working model keys as an upgrade step.

[Legacy migration and troubleshooting](integrations/vscode/README.md).

## Repository structure

```text
backend/                 Python evidence API, Codex adapter, index, Runs and tests
src/management/          Settings, Runs, Memory and evidence review
integrations/codex/      Local plugin and native Windows review window
integrations/vscode/     Extension, Host installer and setup guide
scripts/                 Build, packaging and safety checks
packages/v1.16.0/        Matching Host, local Codex plugin, rollback VSIX and checksums
docs/                    Evidence contracts and architecture
```

Local verification notes, credentials, indexes, databases, private sources and test outputs are ignored, not distributable source. Do not add them with `git add -f`.

## Optional Finance Core

Run Finance Core separately. FC owns the Vault database, recorded facts and calculations.

1. FC **Settings → Read-only connections → New connection**: select one Vault and read scope, then **Copy FRAG configuration**.
2. VS Code **FRAG: Connect Finance Core**: choose **Import copied FC configuration** or **Choose local FC auth file…**. FRAG validates the connection and saves it privately; no manual ID/token entry.
3. On the Finance Core page, verify the Vault and grant, select the FRAG subset, and **Save authorization**. No index build or separate reader installation.

Enable `frag_fc_read`. Ask for a named account's **recorded** balance as of the
latest available observation, or for a specific approved investment review.
The tool finds matches in the approved subset without fetching their details,
then reads selected records. New items, missing balances and unapproved reports
stay out. [Connection, scope and first factual Runs](docs/finance-core-plugin-handoff.md).

## Daily use and safety

- Open the same project/profile; the first command/tool starts the backend. Refresh changed sources manually.
- Inspect **Runs** and manually review/promote/pin **Memory**. Use **FRAG: Stop Evidence Backend** or close its owning window to stop.
- The authenticated loopback backend is not a public server. Do not expose it through port forwarding, reverse proxies or tunnels.
- No automatic vault discovery/indexing/approval. Keep private state/backups outside Git and approve only the smallest required source scope.
- No financial writes, account reconstruction, production action recommendations or native chat capture.

[Setup/troubleshooting](integrations/vscode/README.md) · [Plans as evidence](docs/confirmed-plan-evidence.md) · [Memory](docs/runtime-memory.md) · [Safety](docs/recommendation-safety.md) · [Acceptance](docs/manual-acceptance.md)

## Development

Use Node.js 22, npm and PowerShell 7 for development. Clone with Git (or
download/extract the source and start from its repository root):

```powershell
git clone https://github.com/O-u-i/FRAG-harness.git
Set-Location FRAG-harness
npm.cmd ci --cache .tmp/npm-cache
uv sync --frozen --extra codex --project backend --cache-dir .tmp/uv-cache
npm.cmd test
npm.cmd run test:bridge
npm.cmd run test:security
npm.cmd run test:python
npm.cmd run build
```

To build matching artifacts, obtain the exact FC reader archive and the
[reviewed WebView2 SDK](docs/codex-dependency-review.md). The builders verify
the pinned archives. Use the Windows .NET Framework x64 compiler:

```powershell
$Reader = Read-Host 'Path to the exact official finance-core-frag-plugin-v1.12.0.zip'
$Sdk = Read-Host 'Path to Microsoft.Web.WebView2.1.0.4370.26.nupkg'
$Run = & ./scripts/maintain-tmp.ps1 -NewRun codex-review-build -Disposable
try {
  python -X utf8 scripts/build-codex-review.py --sdk "$Sdk" --output "$Run/review"
  if ($LASTEXITCODE -ne 0) { throw 'Review Window build failed.' }
  python -X utf8 scripts/package-agents.py --fc-archive "$Reader" --codex-review "$Run/review"
} finally { & ./scripts/maintain-tmp.ps1 -CloseRun $Run }
```

The default output is `packages/v1.16.0/`; use `--output-dir .tmp/packages/v1.16.0`
for ignored staging when you need to preserve an existing build. Use only
matching archives and checksums for
[installation](#first-install). Use synthetic fixtures and follow
[temporary-workspace rules](docs/tmp-workspace.md). Building does not install,
publish or establish live acceptance.

## Flow

<details>
<summary>Architecture diagram</summary>

![Native evidence workflow](docs/architecture/native-tools/workflow.svg)

[Interactive flowchart](docs/architecture/native-tools/workflow.html) · [Editable source](docs/architecture/native-tools/workflow.json)

```mermaid
flowchart LR
  chat[Native Chat] --> agent[Native Agent]
  agent --> permission[Host tool policy]
  permission --> read[Scoped evidence: FTS5 or FC]
  read --> pack[Deterministic Context pack]
  pack --> review[Human reviews exact payload]
  review --> handoff[Revalidate and commit handoff]
  handoff --> continue[Native Agent researches or answers]
  continue --> permission
  handoff --> runs[FRAG tool Runs]
  settings[Human approval and manual index] --> read
  memory[Human-reviewed pinned Memory] --> pack
```

</details>

## Contributing

[Issues](https://github.com/O-u-i/FRAG-harness/issues) and focused
[pull requests](https://github.com/O-u-i/FRAG-harness/pulls) are welcome. For help or a bug report, include
the version, expected/actual behavior and a minimal synthetic reproduction—never
credentials, personal sources or native chat logs.

Keep PRs scoped, run the relevant [development checks](#development), and update
affected usage/compatibility documentation when behavior changes. Original-code
contributions use MIT unless explicitly agreed otherwise; contribute only
material you have the right to share and preserve third-party notices.

## License

Original code and documentation use the [MIT License](LICENSE), unless a file
states otherwise. Third-party terms remain separate, including the
[Archify notice](docs/architecture/ARCHIFY-LICENSE.txt) and packaged dependency
notices. New Host builds include the [Finance Core MIT notice](integrations/finance-core-LICENSE.txt)
alongside the unchanged byte-pinned reader. Include the applicable project
licenses and existing notices when redistributing older packages too.
