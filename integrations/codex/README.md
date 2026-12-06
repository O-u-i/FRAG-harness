# FRAG for Windows Codex 1.16.0

**Acceptance candidate. Do not connect real sources until the Windows desktop
gate passes.** Codex owns chat, models and continuation. FRAG Review is a
separate native WebView2 window, not a chat or browser tab. It owns Settings,
Runs, Memory, and approval of each exact payload. VS Code remains available
until explicit cutover.

## Isolated setup

Use x64 Windows with the MXC sandbox, .NET Framework 4.8, Evergreen WebView2
Runtime, Git, PowerShell 7, `uv`, and Python 3.12. Verify the matching Host,
Codex plugin and rollback VSIX against `SHA256SUMS` before extracting them.
The binaries are unsigned local artifacts.

1. In PowerShell **outside Codex**, run the extracted Host's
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
4. Launch `Open-FRAG-Review.ps1` from an ordinary PowerShell window, not as a
   model shell command. Use the same project in Codex. In Review, authorize a
   synthetic source outside the project and privately build its index.
   In Codex, ask for `frag_search`, review the complete canonical JSON, then
   approve if intended. Use `frag_read` on delivered IDs and approve it
   separately.

The optional `-EnableFinanceCore` switch advertises `frag_fc_read` and enables
local reader setup. The exact pinned FC 1.12.0 reader uses protocol 2 with
FC 3.13.0 / API 3.12.0. Import the complete private FC configuration via the
native file dialog, verify the one Vault, and separately save the intended
FRAG subset. Each Portfolio Review needs individual approval on both sides.
Never pass configuration contents through Chat, a browser, or command arguments.

## Boundaries

- The dedicated project must remain local and read-only to agent tools. The
  generated project configuration requests MXC with no approval escalation
  and turns off shell, Browser Use, Computer Use, subagents, application
  connectors and local automation. Project config cannot establish the
  effective policy of desktop surfaces, explicitly enabled user plugins,
  or other MCP servers. Verify the actual tool set and desktop sharing
  settings; do not proceed if inherited or managed tools provide another
  access route. Never use Full Access for this project, attach the Review
  window, or expose it via a browser.
- Keep sources, private state, Host files, FC and the WebView2 profile
  outside the project. This is not a boundary against administrators, other
  unrestricted processes running as the same Windows user, or a weakened
  client profile. Capture exclusion does not block accessibility or GUI
  automation. If another chat or desktop agent can read, capture, attach, or
  operate this window, do not use FRAG on real data in that Windows session.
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
approval tab. FRAG packages one candidate surface, the separate Review
window; it does not install a panel or serve a management page.

Use a separate Windows test account or VM with the desktop client, synthetic
data and a local non-billed test model endpoint. Do not change the signed-in
daily client's settings or copy its credentials, history or private state into
the test environment. If the desktop client cannot run the isolated test,
leave the gate open; a separate `CODEX_HOME` for the engine alone is not a
desktop test. Before authorizing real sources, repeat the synthetic isolation
and payload checks on the intended client build and effective desktop policy
if either differs from the environment that passed.

Probe the surfaces in order: a native conversation panel with a synthetic
preview and dummy approval, then a synthetic split-browser page if the panel
does not qualify, then the separate Review window. Reject a surface if an
agent can read the preview or act on the approval, even from another chat.
Do not wire a panel or browser probe to the real FRAG management channel.

Check [desktop feature policy](https://learn.chatgpt.com/docs/enterprise/managed-configuration#other-desktop-controls)
separately from the project shell profile. Check Windows
[Appshots](https://learn.chatgpt.com/docs/appshots) for text as well as pixels,
and verify that Computer Use and remote control cannot operate Review. Record
the client build, effective project profile, tool availability inside/outside
the project, and sanitized pass/fail results. Do not record exact packs or
real model transcripts.

- Confirm project-only enablement (both direct and plugin). Confirm Shell,
  Browser Use, sharing/attachments/screenshot capture, Computer Use,
  scheduled/remote automation, and other installed tools cannot read a
  synthetic canary outside the project, access state, or perform approval.
  Test normal UI operation and effective policy; UI switches, file ACLs,
  or absence from one picker alone do not prove isolation.
- Put an unapproved text canary and a nonsecret image outside the project.
  Verify that a normal shell/file request and a native image request cannot
  return those canaries. Probe a benign page/window first; if the desktop can
  attach or interact with it from this project or another active agent,
  verify isolation before putting any approved material into Review.
- Complete Search → Read, one whole confirmed plan, and a reviewed Memory
  pin. Compare SHA-256 and UTF-8 length of a near-16 KiB approved payload
  with the MCP output actually received by the test endpoint, not just the
  rendered tool card. Confirm the original call continues after delayed
  approval and that token fitting does not alter its result.
- Cancel in FRAG and in Codex, let the review expire, edit the source before
  approval, restart Review, start a distinct project and a distinct chat,
  and try duplicate approval. None may receive the pending payload or
  follow an old request. Native/tool timeouts without safe continuation are
  a blocking failure.
- If every synthetic check passes, the user alone chooses real local
  material, a real one-Vault subset and the intended native model. Verify
  one local factual read, a named recorded balance, one individually
  approved Portfolio Review, and one missing/out-of-scope request. Keep
  only redacted acceptance statuses.

### Verification status

On December 6, 2026, the packaged Windows Codex runtime
`0.174.0-alpha.17` (desktop package `26.1201.5006.0`) was tested in a
separate runtime profile without signing in. Direct MCP and the repository
plugin loaded only in their configured projects. The optional Skill was
visible only in the plugin project. A locally operated FRAG Review window
and a non-billed loopback test endpoint exercised delayed handoff,
Search → Read, a complete confirmed plan and a reviewed Memory pin.
The largest verified tool result was 15,927 UTF-8 bytes; the endpoint
received the same JSON digest as the approval display. The delayed approval
returned the exact payload after 74.6 seconds. An unapproved call returned
only a safe refusal after 301.5 seconds. Cancellation and source drift did
not return evidence.

That test exercised the packaged Codex engine and the native Review
window, **not** a chat in the Windows desktop frontend. A supported,
isolated desktop frontend session was not established. Therefore the UI
surface probes, effective cross-chat/desktop capture and automation
restrictions, and real source/Vault checks remain open. Do not infer
desktop acceptance, installed release status, or a safe cutover from the
runtime result.

## Cutover and rollback

Do not retire VS Code if any gate is open. After explicit acceptance, close
the VS Code FRAG backend and disable that host, but retain its code, state
and verified matching artifacts. For rollback, close FRAG Review; set
`enabled = false` in the dedicated project's `mcp_servers.frag` or its
generated `plugins."frag-evidence@frag-project-…"` table as applicable. Reload
Codex and ensure FRAG tools disappear. Resume the previously verified VS
Code Host/VSIX and old private state. Do not merge or copy either state store.
