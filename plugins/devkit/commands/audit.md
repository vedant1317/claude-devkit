---
description: Audit a project's real implementation status — what works, what is fake, what is untested
argument-hint: "[path or feature] [--write]"
disable-model-invocation: true
---

Audit the project with the `devkit:project-auditor` agent. Arguments: `$ARGUMENTS`

1. Check whether the arguments contain the flag `--write`. If so, remember that and remove it; what remains is the target. If the target is empty, use the repo root (current directory).
2. Dispatch the `devkit:project-auditor` agent (Agent/Task tool, subagent type `devkit:project-auditor`) with the target. Tell it the target is a path or a feature name.
3. Print the agent's report as returned, with all four sections: Working, Partially working, Fake or placeholder, Untested.
4. Only if `--write` was passed: write the report to `STATUS.md` at the repo root, replacing any existing file. Without `--write`, do not create or change any file.

Do not fix anything the audit finds unless I ask.
