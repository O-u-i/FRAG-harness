# Management UI · FRAG 1.16.0

The Codex candidate opens the same tabs in the separate [FRAG Review window](../integrations/codex/README.md).
Its evidence queue approves only the original in-flight call. It uses byte
limits without token fitting and imports the private FC file via a native picker.

**FRAG: Open Settings**, **FRAG: Open Runs** and **FRAG: Open Memory** open the
extension Webview in the main VS Code window. Native Chat owns the model and
answer. FRAG reads existing files and approved Finance Core evidence; it does
not create a workspace or change financial records.

## Settings

- **Local source:** choose a source ID and an absolute folder. Use a reviewed
  folder with exclusions or an exact list of relative files. Exact lists do
  not accept wildcards and are the only way to include `.tex`. Save explicit
  authorization, then **Build / Refresh index**. **Check index** shows the
  current state and document/chunk counts. Existing files are never modified.
- **Finance Core:** import the full connection, check the Vault and select
  the exact subset. Item filters and **Selected only** do not change the
  selection. Bulk selection covers current ordinary items, never report
  windows or Portfolio Reviews. [Finance Core setup](finance-core-plugin-handoff.md).
- **Confirmed plans and selected Memory:** human-reviewed versions only.
  Review the whole document before confirming it from a completed Search.
  Refreshing an index does not renew a changed confirmation. See [complete
  plans](confirmed-plan-evidence.md) and [Memory](runtime-memory.md).
- **Folders & storage:** see the effective storage container, project-private
  state, `runtime.sqlite3`, `rag/native` and Host, plus the tool-result token
  cap. Open the exact private folder or native User Settings here. Stop the
  backend and reload after changing the storage/Host location; FRAG does not
  migrate or merge old state.

## Evidence review and Runs

Saving source scope is not permission to send its contents. The separate
**FRAG · Review evidence** tab displays the exact redacted JSON under
consideration. Check the native Chat model/provider and review the content
before approving. If token fitting changes the bytes, review the new payload.
Cancel, close the tab, or let it expire to refuse the handoff. Source
authorization and evidence revisions are verified again at completion.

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
of Git and shared locations. FC owns Vault storage; the extension's storage is
not a path to the FC database. See [runtime settings](../README.md#frag-runtime-settings)
and [acceptance checks](manual-acceptance.md).
