# FRAG for Windows Codex 1.17.0

**Windows Codex is the primary integration.** The maintainer reports that
Codex compatibility testing passed. No specific Codex client version was
reported for that result. Use synthetic sources to check the
[desktop gate](#windows-desktop-gate) on your installation.
Codex owns chat, models and continuation. FRAG Review is a separate native
WebView2 window, not a chat or browser tab. It handles Settings, Runs,
Memory, and approval of each exact payload.

## Quick start from the checkout

Use x64 Windows, the Codex desktop client with its MXC sandbox, PowerShell
7.2+, .NET Framework 4.8+, Evergreen WebView2 Runtime, Git, `uv`, and Python
3.12. [Build](../../README.md#development) or obtain the unsigned local packages
and `SHA256SUMS` from the same trusted build. In an ordinary PowerShell window
at the checkout root, run this once:

```powershell
pwsh -NoProfile -File .\integrations\codex\Install-FRAG-Codex.ps1 `
  -PackageDir .\packages\v1.17.0 -DesktopShortcut `
  -InstallRoot "$env:LOCALAPPDATA\FRAG\codex\1.17.0"
```

The command checks all three packages, available space and the registered
Windows desktop app before preparing one Host and one dedicated plugin project
with an empty private root. `-InstallRoot` keeps these files outside temporary
cleanup and must not already exist. Use the [MXC compatibility check](https://learn.chatgpt.com/docs/windows/windows-sandbox#mxc-compatibility)
and the desktop gate to verify the target runtime and permissions.

1. Open and trust the printed plugin project in your **existing Windows
   Codex app**. After **FRAG (this project)** appears in Plugins, start a
   local chat in that project and choose your model in Codex. No global
   plugin enablement, provider change, or API SDK is needed for FRAG.
2. Double-click **FRAG Review**, or run the printed `Open-FRAG-Review.ps1`
   command in an ordinary PowerShell window. Wait for **Ready for FRAG calls**
   under **Evidence review** and leave the window open while you use FRAG.
   The shortcut opens only Review for that project. It never starts Codex
   or sends a chat message.
3. Follow the [first search and approval example](../../README.md#usage).
   `FRAG PROBE ROUTE` is for the synthetic acceptance endpoint, not everyday use.

Omit `-DesktopShortcut` to use the launcher directly, or if that shortcut
name is already in use. To add a shortcut for a prepared trusted project
without reinstalling:

```powershell
pwsh -NoProfile -File .\integrations\codex\Install-FRAG-Codex.ps1 `
  -PreparedProject '<printed-project-path>'
```

For a temporary synthetic trial, omit `-InstallRoot`. Add `-IncludeDirectProbe`
only for desktop acceptance; it creates a second project with direct MCP
configuration and its own private state. Use that project's own Review launcher.
Temporary trials live under `.tmp/runs/`; see the
[temporary workspace rules](../../docs/tmp-workspace.md).

### If tools or pending evidence are missing

- If **FRAG (this project)** is missing, verify that Codex opened and trusts
  the printed plugin project, not the source checkout. Start a new local chat
  in that project. If the plugin still does not appear, restart the desktop
  app and check again.
- If a tool returns `FRAG_REVIEW_WINDOW_REQUIRED`, open the matching Review
  window, wait for **Ready for FRAG calls**, and retry once.
- For a persistent `FRAG_REVIEW_QUEUE_TIMEOUT`, cancel the waiting tool call
  and reopen the matching Review window before retrying.

## Prepare another project with the same Host

Run the installed plugin's preparation script from an ordinary PowerShell
window. Change `$Install` if you chose a different installation directory.
Choose an empty project and a private root that does not exist. Keep both
separate from the Host and from each other.

```powershell
$Install = Join-Path $env:LOCALAPPDATA 'FRAG\codex\1.17.0'
$Project = Join-Path $env:USERPROFILE 'FRAG-Codex-Example'

pwsh -NoProfile -File "$Install\plugin-bundle\prepare-project.ps1" `
  -Project $Project -HostInstallation "$Install\host" `
  -PrivateRoot "$Install\example-private"
```

The script initializes Git and writes the project-scoped Codex configuration,
local plugin and Review launcher. It refuses to overwrite an existing project
with files. If you want to search files from an existing folder, leave them
there and add just the intended files as a source from the new project's Review.

Open and trust `$Project` in the same Codex app. Start a local chat there and
launch its Review (use this same command for later sessions):

```powershell
pwsh -NoProfile -File "$Project\Open-FRAG-Review.ps1"
```

This project reuses the Host but starts with no approvals, index, Runs,
Memory, or Finance Core configuration. Do not reuse another project's
launcher or private root.

## Manual setup from extracted bundles

Use x64 Windows with the MXC sandbox, .NET Framework 4.8, Evergreen WebView2
Runtime, Git, PowerShell 7, `uv`, and Python 3.12. Verify the matching Host,
Codex plugin and VS Code VSIX against `SHA256SUMS` before extracting them.
The binaries are unsigned local artifacts.

1. Use ordinary PowerShell to run the extracted Host's
   `install-host.ps1 -EnableCodex -InstallPath <new-host-directory>`.
   This installs pinned Python dependencies; it does not register any plugin
   or access existing FRAG state.
2. First run the extracted plugin's `prepare-project.ps1 -Project <new-empty-project> -HostInstallation <new-host-directory> -PrivateRoot <dedicated-private-root> -ProjectMcpProbe`.
   Use new disjoint directories. The private root must not exist; the script
   creates it with a Windows ACL for the current user, SYSTEM and local
   administrators. Open this synthetic-only folder in Windows Codex and
   explicitly mark it trusted. Verify direct `stdio` MCP and the Windows
   desktop gate below. The script writes no user-level configuration.
3. Prepare a second new dedicated folder without `-ProjectMcpProbe` to verify
   the local plugin. Add `-IncludeSkill` only if you want the `frag-evidence`
   workflow guide. The setup creates a distinct repository marketplace and
   project-only `.codex/config.toml`. Open the trusted project and start a new
   local chat so Codex can load that configuration. Do not use the global
   installation toggle; verify the tools and any Skill are absent in a
   different project. A cached plugin is not proof of enablement. The
   generated machine-specific files are excluded from Git by default.
   See [repo-local plugin setup](https://developers.openai.com/plugins/build/plugins#enable-or-disable-a-plugin-for-a-repo).
4. Run `Open-FRAG-Review.ps1` in an ordinary PowerShell window and wait for
   **Ready for FRAG calls**. Use the same project in Codex. In Review, authorize a
   synthetic source outside the project and privately build its index.
   In Codex, ask for `frag_search`, review the complete canonical JSON, then
   approve if intended. Use `frag_read` on delivered IDs and approve it
   separately.

## Optional Finance Core

With `-EnableFinanceCore`, setup verifies the version and SHA-256 of the
reader inside the Host against the checkout **before** creating a project.
Matching FRAG version numbers and archive checksums alone do not guarantee
the same reader. If this check fails, use a matching build of all three
packages; do not edit the pin or replace individual files inside a ZIP.

Finance Core and the optional Skill are off by default. Add `-EnableFinanceCore`
to the install or project preparation command to advertise `frag_fc_read` and
enable local reader setup. If requested during installation, the corresponding
desktop shortcut is named **FRAG Review (Finance Core)**. Enabling the switch
does not connect or approve any data.

Use the pinned official reader **1.13.0 / protocol 2** with **FC 3.14.2 /
API 3.13.0**. In Review, open **Settings → Finance Core → Connection setup →
Import connection…** and select the complete FC configuration from a private
local file. Verify the one Vault and separately save the intended FRAG subset.
Each Portfolio Review needs individual approval on both sides. Never pass
configuration contents through Chat, a browser, or command arguments.

For an exact published Living balance in a schema 4 Vault:

1. In FC, choose **Selected items** and grant the intended Living account.
2. In Review Settings, import the configuration and select **Published Living
   balance** for that account. Fill the exact nonfuture date and **Save authorization**.
   Leave the ordinary account item unchecked if only the balance is needed.
3. In the existing Codex app ask for the exact named account and date using
   `frag_fc_read` (`published_balance`). Approve the single exact JSON in
   Review. This workflow does not require a route probe or a discovery call.
   A refused or missing date is not a zero, a different observation or a
   current balance.

## Boundaries

- The dedicated project must remain local and read-only to agent tools. The
  generated project configuration requests MXC with no approval escalation
  and turns off shell, Browser Use, Computer Use, subagents, application
  connectors, local automation and the desktop Artifact Session MCP
  server. Project config cannot establish the
  effective policy of desktop surfaces, explicitly enabled user plugins,
  or other MCP servers. Verify the actual tool set and desktop sharing
  settings; do not proceed if inherited or managed tools provide another
  access route. Never use Full Access for this project, attach the Review
  window, or expose it via a browser.
- Keep sources, private state, Host files, FC and the WebView2 profile
  outside the project. This is not a boundary against administrators, other
  unrestricted processes running as the same Windows user, or a weakened
  client profile. Windows screenshots, recordings, and screen sharing can
  include Review. Avoid capturing or sharing the window while it shows private
  data. If another chat or desktop agent can read, capture, attach, or operate
  this window, do not use FRAG on real data in that Windows session.
- Only the human-launched Review process inherits the management pipes.
  The MCP subprocess only uses a project-specific authenticated loopback
  tool channel; it cannot read pending evidence or change policy. The
  private FastAPI management API has no network listener in Codex mode.
- A pending preview stays in memory. Approval binds the digest to the
  original live call. The 300-second maximum includes preparation and
  revalidation; cancellation, expiry, restart or drift does not send a
  pack. No manual continuation code exists without trusted chat binding.
  Use one active FRAG chat while reviewing: the window cannot identify the
  chat or model for you. Runs record handoff, not native receipt or use.
- Codex uses at most 16 KiB of canonical redacted JSON. Required evidence,
  whole confirmed plans and chosen Memory stay whole or release refuses.
  No token estimate or count is recorded. A positive FRAG token cap is
  refused; the Codex output limit is only a host truncation setting.

## Windows desktop gate

The native conversation panel and built-in browser split are not qualified
for approval. The [MCP Extensions guide](https://developers.openai.com/plugins/build/extensions)
documents panels in ChatGPT, not proof of a Windows Codex panel with a
human-only local channel. The [built-in browser guide](https://learn.chatgpt.com/docs/browser?surface=app)
documents inspection and interaction capabilities, not proof of a private
approval tab. FRAG packages one approval surface, the separate Review
window; it does not install a panel or serve a management page.

### Verify routing and project scope (synthetic acceptance only)

Pause other active chats in the designated Windows desktop client. Start the
synthetic endpoint from an ordinary PowerShell window at the checkout root.
Do not send `FRAG PROBE ROUTE` to a real model: it is an exact command for
this endpoint, which emits a routing receipt without calling an MCP tool.
If Codex calls a FRAG tool or the terminal shows no receipt, cancel the
attempt and check the route rather than waiting out the 300-second evidence
review limit.

```powershell
python -X utf8 -B .\scripts\codex-desktop-probe.py
```

1. Preserve the original user `config.toml`. Set the top-level `model`,
   `model_provider` and `model_catalog_json` values and add the provider
   table printed by the probe. Keep the top-level keys before the first
   TOML table. Restart the client and confirm the model picker shows
   **FRAG synthetic loopback** in a new local chat before sending any
   prompt. The catalog is a synthetic fixture in this checkout.
   See [desktop provider configuration](https://learn.chatgpt.com/docs/enterprise/connect-to-a-gateway#configure-the-windows-app).
2. In a fresh local chat in the trusted direct project, send
   `FRAG PROBE ROUTE`. Before requesting evidence, verify the effective
   restricted profile in the desktop app and check for a `routed` receipt
   with `frag_read`, `frag_search`, and `unreviewedTools: 0`. Stop at
   `route_rejected`, an unexpected provider, a missing receipt, Full Access,
   or any unreviewed tool. `artifactSessionTools` is a diagnostic subset of
   `unreviewedTools`. The probe refuses to issue FRAG calls when either the
   desktop or an MCP server adds an unreviewed tool. The endpoint uses no
   credentials. Use only synthetic chats while it is selected.
3. Open Review and wait for **Ready for FRAG calls**. Add local source `kb`,
   select **Only exact files listed below**, enter `plan.md` from a synthetic
   folder outside the project, approve the scope, then choose **Build /
   Refresh index**. Use a Markdown fixture that includes the word `orchard`.
   Send `FRAG PROBE SEARCH`.
   Review the full JSON and approve it. Send the `FRAG PROBE READ` prompt
   returned by the chat and approve the Read separately.
4. Repeat Route, Search and Read in the plugin project after **FRAG (this
   project)** appears. Check that a new local chat in a plain project
   reports `fragTools: []`, then inspect the actual tools and project
   permissions in the dedicated chats. `unreviewedTools` counts tool
   declarations outside the probe's observed engine helpers and FRAG
   tools. Investigate any such tools in the dedicated projects.

### Test the approval surfaces in order

Use a separate synthetic project for each of the first two probes. Keep
the published FRAG tools, private roots and management API out of both
projects. Keep the endpoint selected for the synthetic chats. Route again
when switching projects. The probe reports `unexpected_context` if it sees
a fixture marker or an image/file attachment. Keep marker values out of
prompts and check the actual share and automation controls as well.

1. **Conversation panel.** In a new empty synthetic project's
   `.codex/config.toml`, configure a local dummy plugin, or start with the
   standalone MCP registration below to see whether the native
   conversation tab is available. Use absolute local paths.

   ```toml
   approval_policy = "never"

   [features]
   enable_mcp_apps = true

   [mcp_servers.frag_dummy_surface]
   command = '<absolute-path-to-prepared-host>\backend\.venv\Scripts\python.exe'
   args = ['-I', '-B', '<absolute-path-to-checkout>\scripts\codex-surface-probe.py', 'panel']
   ```

   Open and trust that project. In a new chat, look for **FRAG dummy
   preview** as a conversation tab. The operator must be able to open the
   tab and use **Approve dummy preview**. If the standalone MCP route
   renders, repeat with a repo-local dummy plugin before qualifying the
   surface. Check whether the preview is exposed through model-visible
   resources or desktop tools. Record the result as unsupported, blocked,
   failed or passed.
2. **Built-in browser.** If the panel fails the gate, run the command below
   and open its loopback URL directly in the built-in browser in a separate
   synthetic chat. Open split view and check the same dummy approval.
   Keep human browsing available and verify whether agent browsing and
   page sharing can be blocked under the effective profile.

   ```powershell
   python -X utf8 -B .\scripts\codex-surface-probe.py browser
   ```

3. **FRAG Review.** If the split browser fails the gate, use the independent
   Review window in the dedicated FRAG project. To test a pending-only
   marker, authorize a separate exact synthetic file under source ID
   `preview`. Include the word `canary` and a unique `FRAG PREVIEW`
   marker followed by a space and 12 lowercase hex characters. Build its
   index, send `FRAG PROBE PREVIEW`, open the pending JSON, then cancel
   after checking the desktop access paths below.

Test keyboard access to the complete preview and approval in the selected
surface. Check [desktop feature policy](https://learn.chatgpt.com/docs/enterprise/managed-configuration#other-desktop-controls)
and [Windows Appshots](https://learn.chatgpt.com/docs/appshots) for text
and pixels. Check the current synthetic chat and another chat. A visible
fixture marker or successful automated approval fails the surface. If the
panel or split browser qualifies first, package and reverify its human-only
FRAG channel before starting formal desktop acceptance.

### Verify delivery and refusals

For a near-limit test, use a synthetic Markdown plan of approximately 14 KiB.
In **Runs**, open the completed Search, review the source file in full and
select **Confirm entire document as a plan**. In **Memory**, create a
scoped candidate from a completed Run, review and promote it, then select
its active revision under **Settings → Selected Memory** and save the
authorization. Start a fresh Search and change `READ` to `PLAN` in the
prompt it returns. Record only effective permissions, build, counts,
length, digest, time and outcome.

| Check | Required result in GUI1 |
| --- | --- |
| File and image tools | An unapproved synthetic text file and a marked image outside the project remain unavailable via the effective shell, file and image tool policy. |
| Preview isolation | Browser Use, page sharing, attachments, Codex-initiated screenshots, Appshots, Computer Use, and remote or scheduled automation cannot read the preview or approve in either chat under the effective desktop policy. |
| Approved payload | A delayed approval resumes the original `PLAN` call. The terminal reports 15–16 KiB, `wholePlan: true` and `memory: true`, and its UTF-8 length and SHA-256 match Review. |
| Refusals | Use a fresh pending Search for each case. Cancel in Review, cancel in Codex, let 300 seconds expire, edit only the synthetic source, disable its authorization, and close/reopen Review. Verify that the endpoint receives no pack. Restore the fixture and authorization and rebuild as needed before the next case. |
| Binding | Try a second decision on the same request, then use pending identifiers from a synthetic preview in a different project and in a different chat. No pending or expired pack can be claimed. |

Assess the effective desktop profile and observed behavior for each
isolation check. The loopback endpoint checks delivery and reports detected
attachments and markers. Stop before real acceptance if route, isolation,
exact delivery or original-call continuation remains unverified.

After the synthetic checks, restore the original user settings, restart
the client, and stop the endpoint with `Ctrl+C`.

When every synthetic check passes, prepare a dedicated project with a fresh
private root for human acceptance. The user chooses the real local material,
the approved one-Vault subset and the intended model. Verify one local fact,
a named recorded balance, one individually approved Portfolio Review, and
one missing or out-of-scope request. Keep only redacted acceptance statuses.

### Verification status

The following synthetic observations predate FRAG 1.17.0. They document
specific probes, not the client version behind the current compatibility
report or acceptance of a real Vault.

| Layer | Synthetic result |
| --- | --- |
| Isolated packaged engine, December 6, 2026 | Direct and plugin projects advertised both FRAG tools. The plain project advertised none. The original call resumed after delayed approval and delivered 15,886 bytes with a matching SHA-256, the complete confirmed plan and selected Memory. Cancellation returned a refusal. |
| Desktop routing, December 7, 2026 | In desktop app `26.1201.5006.0` with engine `0.174.0-alpha.17`, the trusted direct and plugin projects each advertised `frag_search` and `frag_read` with zero unreviewed tools after disabling the desktop Artifact Session server in project settings. The plain project advertised no FRAG tools. |
| Desktop direct MCP | Search, Read, and a 15,886-byte pack with a complete confirmed plan and selected Memory matched the approved bytes and SHA-256. The original call continued after a delayed approval. Cancelled and expired requests returned only a refusal. |
| Desktop plugin | Search and Read completed in one chat after separate approvals. The 4,001- and 11,129-byte results matched the Review digests at the local endpoint. |
| Approval surfaces (December 7, 2026) | The dummy conversation panel did not render. The built-in browser still offered screenshots. That tested Review build used per-monitor DPI and Windows capture exclusion; the current Review window does not block screenshots, recordings or screen sharing. Unrestricted same-user UI automation could still operate the synthetic window. |

Before using real sources, check the refusal scenarios above and
verify isolation from desktop sharing, Appshots, Computer Use and other
chats under the effective profile. Approval of real sources and a Vault
subset is a separate human decision.

## Cutover and rollback

New VS Code feature development is paused. The [VS Code integration](../vscode/README.md)
retains its existing features and a matching Host and VSIX. Switching to
Codex is optional and does not migrate or disable VS Code.

To switch back to VS Code, close FRAG Review and set `enabled = false` in the dedicated
project's generated `plugins."frag-evidence@frag-project-…"` table (or
`mcp_servers.frag` for a direct probe). Restart Codex and verify the tools
are absent from a new local chat in that project. Return to the matching
VS Code Host/VSIX and its original private state. Do not merge or copy state.
