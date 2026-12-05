# Evidence and recommendation boundaries

FRAG 1.15.0 reads facts from authorized sources. It does not run a
financial or life recommendation workflow, change a plan, issue an order
or execute a transfer. The former bounded-review implementation is retired.
The native Local Agent owns its own output; FRAG does not filter native Chat
or provide a provider cost guarantee.

## Evidence delivery

FRAG previews the exact redacted evidence before passing it to native token
counting or returning it as a tool result. Refitting that changes the payload
requires a second approval. Source revisions, record permission, required
evidence, selected Memory and the approved payload digest are checked before
committing delivery. Incomplete deliveries do not expose the prepared body in
Runs. Completed Runs are immutable and do not prove native receipt or answer
quality.

Review [complete plan evidence](confirmed-plan-evidence.md) and [Finance Core
coverage](finance-core-plugin-handoff.md) as separate inputs. A partial
account, a three-month flow report or even a whole document does not establish
personal affordability or a complete financial foundation. FRAG does not fill
the gaps with assumptions or substitute calculations for FC-owned facts.

## History and rollback

Safe historical workflow receipts remain readable; they contain no
recommendation body and are not completed evidence or user decisions.
Retiring a feature does not rewrite its receipts, old Runs or Memory.
Model-free safety and evidence regression fixtures remain developer tests;
no acceptance workspace or test command is shipped in the UI.

For a reviewed downgrade, first disable optional sources and preserve a
private state backup with the backend stopped. Exact-file profiles, newer
financial approvals and receipt schemas may not be readable by older builds.
Use a matching retained Host/VSIX pair and an appropriate state backup; never
delete or rewrite records to force compatibility. See [update](../README.md#update).
