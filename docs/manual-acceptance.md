# Verify FRAG 1.17.0

For Windows Codex, use the dedicated [desktop gate and cutover checklist](../integrations/codex/README.md#windows-desktop-gate).
The steps below apply to the VS Code integration, whose existing features
remain available while new feature development is paused.

Verify the matching Host and VSIX against the checksum receipt first.
Installation/load, native tool invocation, continuation, and human acceptance
are separate checks. A passing automated regression suite does not establish
any of them.

## Local files and tool handoff

1. Open a trusted local folder in the main VS Code window. Use existing
   nonsecret files or create a small fixture **outside FRAG**, as in the
   [README example](../README.md#usage). FRAG does not create the test workspace.
2. In Settings, approve the folder or choose exact relative files, save and
   manually build. **Check index** must show ready and the intended count.
3. Enable `frag_search` and `frag_read` in the Local Agent. Invoke Search,
   review the exact redacted payload, verify the selected model/provider, and
   approve. Expand a returned ID with Read and approve that call separately.
4. Check the completed Runs and compare the native reply with the source.
   For LaTeX, verify the edition and original line range.
5. Repeat and cancel the review. The Agent must not receive the evidence;
   Runs must show only a safe non-delivery record. When a refit changes the
   payload, cancel the second review and check that the refitted pack is not
   returned either.
6. Change a source file after the preview opens, then approve. The stale
   evidence must be refused. Review the change and refresh deliberately.
   Reconfirm whole-plan and Memory revisions only if still intended.

## Real Vault acceptance

Use the three [Finance Core checks](finance-core-plugin-handoff.md#first-real-vault-runs):
a recorded account balance, an approved Portfolio Review, and a missing or
out-of-scope request. This requires the user's actual Vault selection and
model/provider approval. Use a nonsecret local export only when testing
connection mechanics; never put real values, auth files or screenshots in
regression fixtures or Git.

For a Vault with a published Living record, the recorded-balance check can
exercise the exact-date `published_balance` path: explicitly select the
Living account in FC, then separately authorize its exact nonfuture date in
FRAG. Compare the returned amount, currency and date with that published
record in FC.

A completed discovery only confirms delivery of metadata. Check the
completed read against FC, then check the answer against the read. No FRAG
signal certifies financial accuracy, whole-Vault completeness, provider
behavior or human approval.
