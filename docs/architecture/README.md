# Architecture artifacts

One current [native evidence workflow](native-tools/workflow.html), [editable JSON](native-tools/workflow.json), and [README SVG](native-tools/workflow.svg) replaces the old two-stage, Research, standalone GUI and AHP diagrams.

Native Local Agent chooses tools. FRAG checks scope, prepares a redacted
byte-bounded pack, and lets the user review it before the native tokenizer.
If fitting changes the payload, FRAG reviews the new bytes with the user.
The backend revalidates authorization, revisions and the approved digest, then
commits the finalized Run. This boundary does not prove that the native Agent
received or used the evidence. A refused delivery retains only safe status,
not the preview body. General model inference and chat stay with VS Code.

Use project-local Archify showcase validation/delivery, then preserve light-only output with `scripts/light-architecture.mjs`. Export SVG from the actual viewer, not an HTML substring. `npm run check:diagrams` binds README Mermaid topology and artifacts. Delivery, final light-only digest, browser containment and perceptual review are separate evidence layers; temporary captures stay ignored.

The viewer contains Archify 2.17 code. Distribute [ARCHIFY-LICENSE.txt](ARCHIFY-LICENSE.txt) with it; the previously approved notice remains intact. Archify is development documentation tooling, not runtime.
