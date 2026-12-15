# Management UI · FRAG 1.17.0

Open the project's [FRAG Review window](../integrations/codex/README.md) for
**Settings**, **Runs**, and **Memory**. Keep it open while working in Windows
Codex. Codex owns chat, the model and the answer. FRAG reads existing files
and approved Finance Core evidence; it does not create a workspace or change
financial records.

The Review window uses the active monitor's DPI. It does not block Windows
screenshots, recordings, or screen sharing. Do not capture or share private
previews. For the equivalent VS Code commands, see the
[VS Code guide](../integrations/vscode/README.md).

## Settings

- **Local source:** choose a source ID and an absolute folder. Use a reviewed
  folder with exclusions or an exact list of relative files. Exact lists do
  not accept wildcards and are the only way to include `.tex`. Save explicit
  authorization, then **Build / Refresh index**. **Check index** shows the
  current state and document/chunk counts. Existing files are never modified.
  A change to index redaction can also require a refresh. After a file changes,
  refresh and search again; a previous Search ID cannot authorize its new text.
- **Finance Core:** import the full connection, check the Vault and select
  the exact subset. Item filters and **Selected only** do not change the
  selection. Switching to another connection clears the previous connection's
  choices even when both refer to the same Vault. Bulk selection covers current ordinary items, never report
  windows or Portfolio Reviews. Published Living balances require an
  explicitly selected Living account in FC and a separately approved exact
  nonfuture date in FRAG. [Finance Core setup](finance-core-plugin-handoff.md).
- **Confirmed plans and selected Memory:** human-reviewed versions only.
  Review the whole document before confirming it from a completed Search.
  Refreshing an index does not renew a changed confirmation. See [complete
  plans](confirmed-plan-evidence.md) and [Memory](runtime-memory.md).
- **Folders & storage:** see the effective storage container, project-private
  state, `runtime.sqlite3`, `rag/native`, Host and evidence budget. In Codex,
  the budget is 16 KiB with no native tokenizer. FRAG does not migrate or
  merge state when changing storage or Host.

## Evidence review and Runs

Saving source scope is not permission to send its contents. In
**Evidence review**, open the pending call and check the selected Codex model
and exact redacted JSON. Tick the confirmation and select
**Approve exact handoff** to let the original call continue. Use
**Cancel request** to refuse it. Closing Review or letting the request expire
also prevents a pending handoff. FRAG checks source authorization and revisions
again before delivery.

Runs can be filtered by status, ID, tool and source. Completed Runs include the
final pack and revisions; prepared, failed or cancelled Runs do not expose a
preview body. A complete Run records FRAG's handoff, not model consumption,
answer correctness or user adoption. If older workflow receipts exist, Runs
shows their safe metadata separately. They are not actionable or eligible as
Memory evidence.

## Appearance

Switch between Dracula dark and Living light, or use the system theme. The
appearance menu sets density, motion, visible Run count and developer JSON.
Presentation preferences persist locally; they do not change approvals,
evidence limits or financial rules. Search opens from the magnifier; Escape
clears and closes it.

Keep the backend database, FC configuration, indexes and evidence packs out
of Git and shared locations. FC owns Vault storage; FRAG's private state is
not a path to the FC database. See [runtime settings](../README.md#frag-runtime-settings)
and the [Windows desktop gate](../integrations/codex/README.md#windows-desktop-gate).
