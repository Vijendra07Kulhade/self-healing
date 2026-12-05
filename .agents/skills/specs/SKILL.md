---
name: specs
description: Inspect or develop self-healing specifications using agent-skills spec-driven-development. Use to view specs or specify a project change.
---

Work from the repository root. Start with `spec/README.md`,
`spec/capability-map.md`, `spec/contracts.md`, and `spec/acceptance.md`.
Read relevant module specifications. Check source and `TODO.md` when reporting
implementation status; proposed contracts do not establish shipped behavior.

With no requested change, summarize the specification index, approval status,
and open questions without editing files.

For new or revised requirements, load and follow the installed
`agent-skills:spec-driven-development` skill. Report a missing workflow dependency.
Keep specifications in the existing `spec/` structure and update its index when
adding a document. Follow the capability map and shared contracts, making any
contract changes explicit. Preserve the workflow's review gates and end after
presenting the specification for review, before planning or implementation.
