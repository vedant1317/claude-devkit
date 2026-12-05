---
description: Stage 1 of a new project — grill me on the problem statement, then record the decisions
argument-hint: "<problem statement file/URL/text>"
disable-model-invocation: true
---

Problem statement: `$ARGUMENTS`

1. Read it (file → read, URL → fetch, otherwise the text itself) and summarize it back in 2-3
   lines. Done when I have the summary.
2. Invoke the Skill tool with `devkit:grilling` and grill me until the frontier is empty. Seed
   the design tree with the branches a hackathon, college project or internship task turns on:
   judging criteria, deadline, team size and skills, required stack, demo format, v1 scope.
   Skip any branch the statement already settles, and look facts up yourself.
3. Write `DECISIONS.md` at the repo root (current directory if not in a repo): one line per
   settled decision with its reason, then open risks. Done when I confirm it matches our shared
   understanding.

The next stage is `/devkit:plan`. Write no plan and no code in this one.
