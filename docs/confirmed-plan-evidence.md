# Complete confirmed-plan evidence

FRAG supports a bounded whole-plan read through Search → Read. This is a
factual document read, not a recommendation workflow or a plan editor.

## Human selection and exact revisions

1. Authorize a local source and explicitly build its index in Settings.
2. Complete a native `frag_search` invocation. Review the **entire** intended Markdown/text file, not just the returned excerpt.
3. In Runs, select **Confirm entire document as a plan**. Management binds the selected document to its current SHA-256 and advances source authorization. Tools cannot confirm plans.
4. Run a fresh Search, then invoke `frag_read` with its returned IDs and `requireCompletePlan: true`.

Only UTF-8 `.md`/`.txt` documents are supported in this initial whole-plan path. Original headings, frontmatter, constraints and counterevidence are retained, subject to existing redaction. No source directory expansion, arbitrary file input, automatic indexing, confirmation inferred from metadata, or automatic plan rewriting occurs. Multiple hits from the same document produce one whole required document.

Whole-plan evidence carries server-generated `role: confirmed_plan`, `planRevision`, `windowed: false` and `requiredEvidenceIds`. Source bindings retain document identity, revision and parser version. Ordinary Read remains a bounded excerpt; an unwindowed section does not become a confirmed plan.

Changed files, scope/profile revisions or selected Memory revisions reject outstanding delivery. Refreshing an index never renews a stale plan confirmation. A human must review and reconfirm its changed revision. Settings can clear plan selections or disable a source; neither operation deletes source files or historical completed Runs.

## Capacity and scope

The complete plan and exact selected Memory must fit the 16 KiB pack and any
applicable token cap. Overflow refuses delivery; FRAG will not window the
required plan, drop selected Memory or remove constraints to fit. The human
reviews the exact payload before handoff, and FRAG revalidates it at completion.

A confirmed plan describes the selected document, not proof that all relevant
financial facts are recorded or that its goals are feasible. Use separate
[FC evidence](finance-core-plugin-handoff.md) for recorded facts. History and
rollback limitations are described in [evidence and recommendation boundaries](recommendation-safety.md).
