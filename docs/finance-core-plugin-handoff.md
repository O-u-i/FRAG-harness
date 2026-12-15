# Finance Core reader · FRAG 1.17.0

FRAG 1.17.0 reads Finance Core **3.14.2 / API 3.13.0** through the official
**reader 1.13.0 / protocol 2**. The FC app version and reader version are
different: the reader requires API 3.13.0 from `/api/v3/health`. The Host
prepares the bundled reader without granting access. FRAG also works without
Finance Core.

## Install and connect

1. Prepare the [Codex project with `-EnableFinanceCore`](../integrations/codex/README.md#optional-finance-core). Start the standalone Finance Core app. Use synthetic connections for development. Real Vault checks are separate and user-operated.
2. In FC **Settings → Read-only connections → New connection**, choose one Vault and a read ceiling, then create the connection. Use **Copy FRAG configuration** to save the complete export to a private UTF-8 file. Reopen a reveal-enabled connection under **Issued access** if necessary.
3. In the project's **FRAG Review → Settings → Finance Core → Connection setup**, choose **Import connection…** and select that file. The export already includes the Workspace ID, token and loopback endpoints. Do not paste it in Chat or type individual variables into FRAG.
4. Review the Vault and FC grant in FRAG Settings. Select the smaller subset, check the approval box, then **Save authorization**. Use **Select current ordinary items** only if that whole set is intended. Reports need exact dates, and each Portfolio Review needs explicit selection on both sides. No FC index build is needed.

For VS Code, follow the [VS Code import steps](../integrations/vscode/README.md#optional-finance-core).
Existing functionality is retained; new VS Code development is paused.
Import separately for each host. Do not share project state or copy credentials between hosts.

Import checks FC health, token scope, the one active Vault and catalog
metadata before replacing the project-private `fc.env`. It does not prefetch
amounts, holdings or reports. A failed import does not overwrite a valid
previous connection. A different connection or externally edited `fc.env`
requires fresh review and FRAG approval. **Check saved connection** refreshes
metadata; it does not expand approval or read details. If it cannot validate
the live grant, a new read or pending handoff cannot proceed.

Only the native integration and backend handle the secret. FRAG stores it in
a protected private file, not the management Webview, evidence packs or Git.
Keep the source export and clipboard private. Do not attach credentials to
bug reports or grant broader ACLs to repair a failed import.
`FC_ARTIFACT_OR_CONFIG_INVALID` can also mean a reader mismatch, invalid
private file, revoked grant or unreachable FC.

## What the tool can read

| Operation | Contract |
| --- | --- |
| `list` | At most 10 metadata matches per page from the **saved FRAG subset ∩ live FC grant**. Filter by `query` (label, kind, segment or exact record ID), `kind` or `page`. This does not read balances or other financial details. |
| `read` | One exact `workspaceId` and 1–10 selected `recordIds`. Each returned FC record is whole required evidence. If the result is too large, try fewer IDs; if a single item still does not fit, inspect it directly in FC. |
| `published_balance` | One exact FC `account` name and valid, nonfuture `observedDate` (`YYYY-MM-DD`). Resolves only a unique match in the saved, authorized published-balance subset. No preliminary list is needed. |

FRAG stores up to 500 explicitly approved records. New items do not become
approved just because the FC token covers future items. A change in connection,
grant, source revision or record content can invalidate a pending handoff.
The confirmed payload and live authorization are checked again before delivery.
FC's `all`, `living`, `investment` and `selected` grants are ceilings for one
Vault. Report permissions apply to the named aggregate, not just checked accounts.
FC lists the two Journal reports under Investment, not Living. Whole-Vault
economic evidence requires `all` or a separate `selected` report grant.

| Record | Evidence and limits |
| --- | --- |
| `finance-item:account:<id>` | FC account metadata, recorded balance observations with amount, currency, date and confirmation, plus the selected account's scoped posting lines/repayment facts where available. Posting lines do not establish a current balance, and are not whole Journal entries. |
| `published-living-balance:account:<id>:YYYY-MM-DD` | One recorded decimal amount and original currency from the effective published Living record on that date, with source record and revision. FC requires schema 4 and an explicitly selected Living account. FRAG requires separate approval of the exact date; ordinary account selection does not grant it. No draft, nearby date, transactions or other accounts. |
| `finance-item:portfolio-review:<receipt-id>` | Individually approved review receipt, review/checkpoint context, and FC-computed holdings and P&L for its dated scope. A missing quote or result stays unknown; review checkpoint counts are not an investment goal completion percentage. |
| `monthly-review:YYYY-MM` | Whole Journal summary for a completed anchor month and its two predecessors. Recorded cash movement and recognized income/expense are distinct. |
| `month-to-date:YYYY-MM-DD` | Whole Journal summary for that month's first day through the exact approved cutoff. Partial month, posted activity only; unrecorded days are unknown. |
| `economic-evidence:YYYY-MM-DD:YYYY-MM-DD` | Gross recorded stock, debts and dated obligations, separate by segment and currency, with observation dates and coverage. Horizon 1–366 days. Not free cash, a forecast, or a complete balance sheet. |
| Other selected `finance-item:` IDs | Safe FC projections such as assets, cash-flow plans, arrangements and transfer observations. No arbitrary SQL, owner routes, raw backups or writes. |

FC owns the Vault database, decimal amounts, calculations and the standalone
UI. FRAG does not convert or merge currencies, reconstruct financial facts from
raw postings, fill missing balances with zero or offer financial actions.

## First real Vault Runs

These are **user-operated** checks. Verify the actual Vault and the selected
model/provider before using private evidence. For each call, approve the exact
JSON under **Evidence review** in FRAG Review. If disclosure is not intended,
cancel the request.

1. **Account:** “Use `frag_fc_read` to find and read this approved account. What is its latest recorded balance? Include amount, currency, observation date, confirmation status and evidence ID. If there is no balance observation, say so.”
2. **Investment:** “Use my approved Portfolio Review for this period. Summarize the recorded holdings and realized/unrealized P&L by currency, with dates and missing values. Distinguish review progress from progress toward a financial goal.”
3. **Outside scope:** Ask for an unapproved account or a review date with no evidence. The answer should state what could not be read, without broadening the grant, guessing or using zero.

Open **Runs** and compare the completed **read**, not just the
discovery Run, with the standalone FC UI. Inspect the exact evidence text,
source/revision and `requiredEvidenceIds`. FRAG does not grade the native
answer. A completed Run is not evidence of model receipt or actual financial
completeness.

## Integrity and rollback

Reader 1.13.0 requires minimum Host 1.15.1; use the matching 1.17.0 build for
this workflow. The archive SHA-256 is
`0067e79e241b7612f679d90a470d142267729ced05ab5a5792ac5975c77c24ae`.
The installed three-file digest is
`fe846600bbf5698601aef80e2b93dc8ddbfb1ab01028d48279ea2344862b7fe4`.
FRAG checks the exact package before execution and reads; `ui.js` is verified
but not mounted. No floating version or unrestricted legacy-token fallback.
Only the compiled official adapter code is reused. Each load rechecks the
installed files and creates a separate module with private connection settings.
Live grant, record and revision checks still run before delivery.

On startup, the Host can replace an enabled pointer to a released predecessor
(`1.0.0` through `1.12.0`, patch zero) with the pinned reader. It preserves old
version directories and leaves disabled readers alone. If a newer, unknown,
or malformed `plugins/finance-core/current.json` blocks startup of the reader,
core tools remain available. For `FC_ARTIFACT_OR_CONFIG_INVALID`, check the
matching Host and reader versions before reimporting a connection. Do not
delete the pointer or edit credentials to force a downgrade.

To stop FC evidence, uncheck **Enable this source** and save, or revoke the
grant in FC **Issued access**. Completed history is retained. Before a
reviewed downgrade, disable the source, stop the backend and keep the old
matching Host and integration artifacts with a private state backup. A
previous reader pin is not compatible merely because its Host starts. Do
not delete state, rewrite history, or substitute broader credentials for a
failed compatibility check.
