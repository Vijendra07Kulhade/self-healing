---
name: plan
description: Plan self-healing project work using agent-skills planning-and-task-breakdown. Use for an implementation plan or the next project slice.
---

Work from the repository root. Read `README.md`, `TODO.md`, `tasks/plan.md`,
`tasks/todo.md`, and the relevant `spec/` documents and source.

Load and follow the installed `agent-skills:planning-and-task-breakdown` skill.
Report a missing workflow dependency instead of silently substituting one.
Keep plans in `tasks/plan.md` and task progress in `tasks/todo.md`; root `TODO.md`
records outstanding feature and operational gaps. Preserve incomplete work and
existing completion evidence when revising the same plan.

With no requested feature, summarize current progress and propose the next
unfinished slice, checking its status against the code. For requested work,
produce a dependency-ordered plan with acceptance criteria, likely files, and
verification commands. End with the reviewable plan before implementation.
