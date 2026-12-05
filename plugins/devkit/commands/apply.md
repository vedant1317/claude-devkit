---
description: Match a job description to your best 2 projects, then answer an application question or draft a short email
argument-hint: "<JD file, URL, or pasted text> [question]"
disable-model-invocation: true
---

Prepare an application with the `devkit:career-writer` agent. Arguments: `$ARGUMENTS`

1. Split the arguments: the job description (a file path, a URL, or pasted text) and an optional question. If no job description can be identified, ask me for one and stop.
2. Dispatch the `devkit:career-writer` agent (Agent/Task tool, subagent type `devkit:career-writer`). Give it the JD (the path, URL, or text as given) and the question if there is one. Tell it to use only my real GitHub repos (`gh repo list vedant1317`), my resume, and my portfolio, and never invent anything.
3. Ask it to return, in this order:
   a. The 2 best-matching projects for this JD, each with a one-line reason.
   b. If a question was given: the answer to it, leading with the single most relevant project. Otherwise: an application email of at most 150 words.
   c. The evidence used and any `[TODO: ...]` gaps.
4. Print the agent's output as returned. Do not edit my resume or any file; if the agent proposed resume changes, show them and wait for me to say apply.
