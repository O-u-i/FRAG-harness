# FRAG-harness 1.17.0

<img src="docs/images/frag-logo.png" alt="FRAG-harness logo: glowing gold fragments and the FRAGMENTS wordmark on black" width="208">

A **local evidence harness for Windows Codex**. Codex runs the chat and
chooses the model; FRAG searches authorized sources and shows you the exact
evidence before a tool sends it back to the chat. FRAG also keeps Runs and
human-reviewed Memory. It does not run a separate chat or manage model credentials.

[![Original code: MIT](https://img.shields.io/badge/original_code-MIT-blue.svg)](LICENSE)
[![GitHub repository](https://img.shields.io/badge/GitHub-FRAG--harness-181717?logo=github)](https://github.com/O-u-i/FRAG-harness)

[Quick start](#first-install) · [First search](#usage) · [VS Code setup](integrations/vscode/README.md)

[Issues](https://github.com/O-u-i/FRAG-harness/issues) · [Pull requests](https://github.com/O-u-i/FRAG-harness/pulls)

## Host compatibility

| Host | FRAG version | Status |
| --- | --- | --- |
| Windows Codex desktop | `v1.17.0` | Primary integration. The maintainer reports that Codex compatibility testing passed. |
| VS Code native Local Agent | `v1.17.0` | Existing features remain available. New VS Code feature development is paused. Use the [matching Host and VSIX](integrations/vscode/README.md) from the same build. |
| VS Code native Local Agent | `v1.15.0` | Last VS Code-first source snapshot: [vscode-v1.15.0](https://github.com/O-u-i/FRAG-harness/tree/vscode-v1.15.0). It does not include the matching Host ZIP and VSIX; see the tagged README for build instructions. |

The compatibility report does not identify a specific Codex client build or
certify a new installation. Check the [desktop profile and evidence handoff](integrations/codex/README.md#windows-desktop-gate)
before using private sources. You can keep using VS Code without migrating
its project state.

## Features

- Search and read explicitly authorized local sources with revision-bound evidence.
- Review the exact evidence before handoff, inspect completed Runs and pin human-reviewed Memory.
- Optionally answer factual questions with approved Finance Core account,
  exact-date published Living balance, report and Portfolio Review evidence.

FRAG reads existing files, including files supplied by another application.
The Codex setup prepares an empty project configuration; FRAG does not
generate sample evidence data, write to Finance Core or run investment recommendations.

## Stack

| Layer | Technology |
| --- | --- |
| Desktop integration | Local Codex plugin with project-scoped MCP `stdio` |
| Management | FRAG Review (Windows WebView2), React 19, TypeScript, Vite |
| Local backend | Python 3.12, FastAPI, SQLite FTS5 |
| Optional finance | Finance Core 3.14.2, API 3.13.0, exact-pinned official reader 1.13.0 (protocol 2) |

## First install

Use x64 Windows, the Codex desktop app with MXC, PowerShell 7.2+, Git, `uv`,
Python 3.12, .NET Framework 4.8+, and Evergreen WebView2. See the
[Windows setup guide](integrations/codex/README.md) for details.

[Build](#development) or obtain the matching Host ZIP, Codex plugin ZIP,
VS Code VSIX, and `SHA256SUMS` in `packages/v1.17.0/`. These unsigned
packages are not included in a source checkout. Use the set from one trusted
build. From the checkout root in a regular PowerShell window, run once:

```powershell
pwsh -NoProfile -File .\integrations\codex\Install-FRAG-Codex.ps1 `
  -PackageDir .\packages\v1.17.0 -DesktopShortcut `
  -InstallRoot "$env:LOCALAPPDATA\FRAG\codex\1.17.0"
```

If the desktop shortcut name is already in use, omit `-DesktopShortcut`
and use the printed Review command.

1. In your existing Codex app, open and trust the printed **plugin project**.
   Check for **FRAG (this project)** in Plugins and start a new local chat.
   The generated `.codex/config.toml` enables FRAG only for that project; no
   global plugin, Skill, API key, or SDK setup is required for FRAG.
2. Open the **FRAG Review** shortcut or run the printed `Open-FRAG-Review.ps1`
   command for that project. Wait for **Ready for FRAG calls** under
   **Evidence review**. Keep Review open while calling FRAG tools.

Already installed? [Prepare another project using the same Host](integrations/codex/README.md#prepare-another-project-with-the-same-host).
The setup requires an empty project and new private state. Keep existing
nonsecret files in a separate folder and authorize them in Review.

## Usage

1. Put `demo.md` in a separate, nonsecret folder with the sentence `The demo
   review happens on Friday.` In Review, open **Settings → + Local source**.
   Set **Source ID** to `kb`, enter the **Approved folder**, select **Only
   exact files listed below**, and enter `demo.md`.
2. Check the source confirmation, choose **Save authorization**, then
   **Build / Refresh index**. No source is indexed automatically.
3. In the local Codex chat, ask:

   > Use `frag_search` to find “demo review” in source `kb`. Use `frag_read` on the returned evidence, then answer: when does the demo review happen? Cite the evidence.

4. In Review under **Evidence review**, open the pending `frag_search` call.
   Check the selected Codex model and the exact JSON, tick the confirmation,
   and click **Approve exact handoff**. The original call continues. Review
   and approve `frag_read` separately when it appears.

**Save authorization** allows FRAG to prepare evidence; it does not send
anything to the model. **Runs** shows what FRAG handed off, not whether the
model used it. Check the answer against the cited file and section.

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

In **FRAG Review**, use **Settings** for Sources, **Runs** for completed
tool results, and **Memory** for reviewed background. Use **Check index** to
see readiness and document/chunk counts. The appearance button controls theme,
density, motion and visible Run count. Historical workflow receipts are
separate from evidence Runs. See the [management guide](docs/management-ui.md).

## FRAG runtime settings

| FRAG control | What it does |
| --- | --- |
| Search and Read | SQLite FTS5 ranks keyword matches using BM25, keeps distinct parent sections, and returns bounded excerpts. Read expands only IDs from a completed Search. This is not embedding search or model-based compression. |
| Pack limits | Up to 16 KiB of redacted JSON. Optional entries may be omitted by ID. Required evidence, complete confirmed plans, and selected Memory stay whole or the call refuses. |
| Approval | Approval applies to the exact payload of the original live tool call. Cancellation, expiry (up to five minutes), closing Review, or source changes can prevent delivery. An interrupted call is not replayed. |
| Token limits | FRAG uses a byte limit in Codex, does not estimate tokens, and rejects a positive FRAG token cap without a native tokenizer. Codex controls its own context and output limits. |

Codex owns chat, the selected model/provider, other tool permissions, and
the final answer. FRAG cannot identify the model on your behalf or control
provider retention.

## Private state and location

Each Codex project starts with empty private state, separate from the
project directory and the Host. It holds source approvals, indexes, Runs,
Memory and optional FC reader state. In Review, **Settings → Folders &
storage** shows the effective locations. Keep private state and backups
off Git and out of shared folders. Codex does not import VS Code state,
approvals, Memory or credentials.

After updating from an earlier build, **Check index** may report a stale
local index even if the source files have not changed. Review the source
scope and select **Build / Refresh index**. The new index masks recognized
credential fields in headings and search text before splitting snippets.
This does not sanitize old Runs, backups or the original files. Do not
authorize credential files or rely on redaction to make private data public.

## Update

Use a separate versioned installation for a new build. Keep earlier
installations and private state; do not point two installations at the same
project database. To switch back to VS Code, first
[disable FRAG in the Codex project](integrations/codex/README.md#cutover-and-rollback)
and then use a matching Host and VSIX with the original VS Code state. Do not
merge or copy the two state stores.

## Repository structure

```text
backend/frag_api/        Python evidence API, Codex adapter, index, Runs and Memory
backend/tests/           Synthetic tests; test-only workflow helpers live in synthetic/
src/management/          Settings, Runs, Memory and evidence review
integrations/codex/      Local plugin and native Windows review window
integrations/vscode/     Native VS Code adapter and shared Host installer
scripts/                 Build, packaging and safety checks
packages/v1.17.0/        Matching Host, local Codex plugin, VSIX and checksums
docs/                    Evidence contracts and architecture
```

Local verification notes, credentials, indexes, databases, private sources and test outputs are ignored, not distributable source. Do not add them with `git add -f`.

## Optional Finance Core

Run Finance Core separately. FC owns the Vault database, recorded facts and calculations.

1. Add `-EnableFinanceCore` when preparing the Codex project. Core file search
   does not need this switch. Use a synthetic connection until the desktop gate passes.
2. In FC, create a one-Vault read-only connection. In **FRAG Review → Settings
   → Finance Core → Connection setup**, use **Import connection…** to load the
   complete configuration from a private local file. Do not paste it into Codex.
3. Verify the Vault and grant, select the smaller FRAG subset, then
   **Save authorization**. No index build or separate reader installation.

Use `frag_fc_read` for a named account's recorded observations, an exact-date
published Living balance, or a specifically approved Portfolio Review. A
published balance requires an explicitly selected Living account in the FC
grant and a separately approved, valid nonfuture date in FRAG. Approve each
  tool payload in Review. Missing balances and unapproved reports are not
  returned. See
[Finance Core setup and the exact-date balance workflow](integrations/codex/README.md#optional-finance-core)
and the [reader's coverage and limits](docs/finance-core-plugin-handoff.md).

## Daily use and safety

- Open the same Codex project and its matching Review launcher. If evidence
  is missing, check the **Evidence review** queue and the source index before
  retrying. Refresh changed sources manually.
- Keep the generated restrictions for the dedicated project. Review is not
  a boundary against another unrestricted process running as your Windows
  user. Do not share, attach or automate the Review window. Use only synthetic
  data until the [desktop gate](integrations/codex/README.md#windows-desktop-gate)
  passes for your setup.
- Review and promote Memory manually. No automatic source discovery, indexing,
  or approval. Keep state outside Git and authorize the smallest source scope.
- No financial writes, account reconstruction, production action recommendations or native chat capture.

[Codex setup and troubleshooting](integrations/codex/README.md) · [Plans as evidence](docs/confirmed-plan-evidence.md) · [Memory](docs/runtime-memory.md) · [Safety](docs/recommendation-safety.md) · [VS Code guide](integrations/vscode/README.md)

## Development

Use Node.js 22, npm and PowerShell 7 for development. Start from a Git
checkout:

```powershell
git clone https://github.com/O-u-i/FRAG-harness.git
Set-Location FRAG-harness
npm.cmd ci --cache .tmp/npm-cache
uv sync --frozen --extra codex --project backend --cache-dir .tmp/uv-cache
npm.cmd test
npm.cmd run test:bridge
npm.cmd run test:security
npm.cmd run test:tmp
npm.cmd run test:python
npm.cmd run build
```

`npm run tmp:check` previews usage without deleting anything. Managed runs and
builds automatically trim the oldest closed disposable runs when `.tmp` would
exceed **2048 MiB**, aiming for **500 MiB or less**. Use `npm run tmp:auto`
after unmanaged writes. Private state and unique evidence stay protected even
if the [cleanup target](docs/tmp-workspace.md#capacity-and-cleanup) cannot be met.

The default backend run skips checks that need external archives. To include
the pinned reader and rollback tests, pass local artifacts explicitly:

```powershell
$Reader = Read-Host 'Path to the exact official finance-core-frag-plugin-v1.13.0.zip'
$RetainedHost = Read-Host 'Path to the retained FRAG 1.13.0 Host ZIP (rollback test only)'
pwsh -NoProfile -File scripts/test-backend.ps1 --fc-archive $Reader --legacy-host $RetainedHost
```

These are synthetic compatibility checks, not a desktop installation.

To build matching artifacts, obtain the exact FC reader archive and the
[reviewed WebView2 SDK](docs/codex-dependency-review.md). The builders verify
the pinned archives. Use the Windows .NET Framework x64 compiler:

```powershell
$Reader = Read-Host 'Path to the exact official finance-core-frag-plugin-v1.13.0.zip'
$Sdk = Read-Host 'Path to Microsoft.Web.WebView2.1.0.4370.26.nupkg'
$Run = & ./scripts/maintain-tmp.ps1 -NewRun codex-review-build -Disposable -ReserveMiB 8
try {
  python -X utf8 scripts/build-codex-review.py --sdk "$Sdk" --output "$Run/review"
  if ($LASTEXITCODE -ne 0) { throw 'Review Window build failed.' }
  python -X utf8 scripts/package-agents.py --fc-archive "$Reader" --codex-review "$Run/review"
} finally { & ./scripts/maintain-tmp.ps1 -CloseRun $Run }
```

The default output is `packages/v1.17.0/`; use `--output-dir .tmp/packages/v1.17.0`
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
