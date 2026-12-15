# Local temporary workspace

`.tmp/` holds local development outputs, not production state. Check it before creating temporary files and at handoff. Every task uses one directory; all its fixtures, logs, profiles and build experiments stay inside it.

Versioned delivery packages and their checksum receipt live in the repository's `packages/v<version>/`, not disposable `.tmp/`. Keep private state and acceptance evidence out of that delivery folder.

## Locations and names

| Location | Permitted writes | Naming |
| --- | --- | --- |
| `.tmp/runs/` | Synthetic tests/evaluations, owned browser review profiles, build experiments and temporary helpers | `YYYYMMDD-HHmm+0800-purpose-NN`, Asia/Shanghai time to the minute; increment NN on a collision |
| `.tmp/evidence/` | Verified archives, screenshots and redacted acceptance receipts retained after a task | The same timestamped task format; retain original paths/hashes inside archives |
| `.tmp/packages/` | Ignored package staging and retained legacy artifacts; not the default delivery output | Versioned package filenames; receipt records artifact time |
| `.tmp/agents-dist/` | The standard Review build used by packaging | Fixed tooling path; regenerated build, not retained evidence |
| `.tmp/uv-cache/`, `.tmp/npm-cache/` | Dependency caches | Fixed tooling paths; clean only when their owners are stopped and the cache is verified disposable |
| `.tmp/plugin-uploads/` | Active backend plugin staging | Fixed service path; never delete an in-flight upload |
| `.tmp/artifacts/` | Two inaccessible legacy pytest directories | Read-only exception; no new files |

Do not create loose files or new arbitrary directories at `.tmp`'s root. Nested fixture names need not repeat the task timestamp. Credentials, copied real KB/finance sources, canonical memory and production databases do not belong in disposable runs. A synthetic test database is allowed only within its test run. Private acceptance evidence belongs in the ignored development ledger or a verified evidence archive.

## Create and close a task

```powershell
$fragTask = & ./scripts/maintain-tmp.ps1 -NewRun backend-tests -Disposable -ReserveMiB 16
# Example: .tmp/runs/20261008-2110+0800-backend-tests-01
# All task files go beneath $fragTask.
try {
    .\backend\.venv\Scripts\python.exe -X utf8 -m pytest backend/tests -o addopts= -p no:cacheprovider --basetemp "$fragTask/pytest"
} finally { & ./scripts/maintain-tmp.ps1 -CloseRun $fragTask }
```

`run.json` records an ISO timestamp with timezone, purpose, owner process and lifecycle. `-Disposable` explicitly declares that contents can be regenerated and contain no unique evidence. Omit it for a browser profile or unarchived review material. `closed` only means work has ended; it is not a successful-test or human-acceptance claim. Pass `-OwnerProcessId` when creating a run for another process. Pass `-ReserveMiB` with `-NewRun` to check anticipated workspace usage against the same ceiling before allocating. Closing a run is an explicit action.

`npm run test:python` and the bridge file-picker test use this allocator automatically. The backend wrapper uses the installed locked environment without dependency synchronization, disables pytest's repository cache and gives each session its own base directory. Pytest keeps failed fixtures and tries to release each successful test's temporary files. To retain successful synthetic cases for inspection, pass `-o tmp_path_retention_policy=all` to `scripts/test-backend.ps1`. The run manifest is closed in either case.

The normal packaging build and dependency caches use the fixed exceptions above. Run `pwsh -NoProfile -File scripts/maintain-tmp.test.ps1` to verify allocation, expiry, protected-state and path/capacity guards. It runs cleanup against an isolated synthetic repository inside its own run, not the checkout's other sessions.

## Capacity and cleanup

The limit is **2048 MiB for all of `.tmp`**, including builds, caches, packages and evidence. Above that limit, automatically remove the **oldest eligible runs first**, stopping at **500 MiB or less**. Age limits do not block overflow cleanup. Newer runs are kept when they fit. The limit is strict: exactly 2048 MiB without pending writes does not trigger cleanup.

`-NewRun` checks the anticipated write (including the manifest), `-CloseRun` checks actual usage, and `npm run build` checks before and after building. Reservations are estimates, not disk allocations. Use `-Auto` around other fixed-location writes. There is no installed watcher, scheduled task or administrator elevation. An unmanaged write is noticed at the next check.

```powershell
# Read-only inventory, naming/capacity warnings and eligible runs.
pwsh -NoProfile -File ./scripts/maintain-tmp.ps1

# Trim only on overflow. No output when within capacity.
pwsh -NoProfile -File ./scripts/maintain-tmp.ps1 -Auto

# Also apply ordinary retention when within capacity.
pwsh -NoProfile -File ./scripts/maintain-tmp.ps1 -Apply
```

Batch cleanup is authorized only inside this repository's `.tmp`. Automatic removal requires a valid `closed` manifest, `disposable: true`, a stopped owner and a readable, link-free tree. Below the ceiling, `-Apply` removes eligible runs aged at least **14 days**, or **2 days** when eligible disposable storage exceeds **300 MiB**. The no-argument inventory is always read-only. The maintenance script serializes allocation, closing and cleanup, inventories exact paths, rechecks files before individual removal and removes only empty directories. It does not recursively delete a tree.

For **retained** runs, never convert the entire run to disposable. Only independently verified old synthetic fixtures, superseded regenerable builds or stopped caches may be batch-cleaned after their useful evidence is retained. For pytest bases in a stopped run closed at least two days ago, pass an array of exact `run-name/base-name` pairs to `-VerifiedFixture` in PowerShell. Preview without `-Apply`, review the **whole** candidate list (including ordinary retention), then repeat with `-Apply`. This option accepts only dedicated pytest trees, not arbitrary files or profiles. Auto mode does not accept it. A name alone never proves disposability.

Preserve active work, trial installations, private state, unclassified or inaccessible paths, required build inputs, current packages, and unique evidence. Report deleted bytes, failures and any shortfall rather than overriding protection. Unreadable or linked paths make totals **lower bounds**. If safe cleanup still leaves insufficient room under the ceiling, allocation fails. No permissions outside this workspace change.

The 2026-10-08 consolidation retained current packages, archived 2,757 verification files and reclaimed approximately 3.54 GB. Two legacy directories (`artifacts/test-runs/pytest-frag` and `pytest-frag-fc`) remain unreadable under the current Windows token; failures are recorded separately from successful deletion.
