---
description: Stage 2 of a new project — turn DECISIONS.md into PLAN.md for approval
argument-hint: "[path to DECISIONS.md]"
disable-model-invocation: true
---

Decisions: `$ARGUMENTS` (default: `DECISIONS.md` at the repo root). If it is missing, stop and
tell me to run `/devkit:kickoff` first.

1. Read the decisions and the problem statement they cite.
2. Write `PLAN.md` with these sections, each traced to the decisions it rests on:
   - v1 scope
   - Out of scope
   - Architecture sketch (stack choices per `devkit:project-bootstrap`)
   - Milestones working back from the deadline
   - Demo script: numbered steps with the expected result of each
   Done when every decision appears in at least one section and no section rests on a
   decision that isn't in `DECISIONS.md`. A gap you find goes back to me as a question.
3. Show me the plan and ask for approval. Build nothing until I approve; for a multi-agent
   build after approval, `/devkit:autopilot` takes `PLAN.md` as its problem statement.
