---
name: deletion-test
description: Settle whether lines in a skill or agent doc earn their place by deleting them and running it.
argument-hint: "<file> [line or quoted sentence ...]"
disable-model-invocation: true
---

Target: `$ARGUMENTS`. A **no-op** is a sentence the model already obeys by default: it pays
load to say nothing. The test is model-relative, so it is settled by running, never by debate.

1. **Load the rules.** Invoke the Skill tool with `devkit:writing-for-agents`; this skill uses
   its Pruning section as the definition of no-op, duplication, cache and sediment.
   Done when it is in context.
2. **Pick suspects.** Use the sentences given in the arguments; with none, read the file and
   list each sentence that is a likely no-op, duplicate, cache or stale line, with its
   lever. Cap at **3 suspects** per run so the test stays cheap; queue the rest.
   Done when every suspect is quoted exactly with its line number.
3. **Write one probe task** per suspect: a realistic request whose handling the sentence
   claims to change (e.g. for "run the tests before claiming done", a small bug fix in a repo
   with a test command). Same probe for both arms.
4. **Run the A/B.** For each suspect, dispatch two subagents in parallel (`model: "sonnet"`),
   each told to follow the document at a path and do the probe task, reporting their process
   in at most 120 words, without editing the user's files (a scratch copy only):
   - **A**: the document as is;
   - **B**: a copy in the scratchpad with only the suspect sentence deleted.
   Done when both arms reported for every suspect.
5. **Verdict** per suspect, comparing the two processes:
   - **delete**: B behaves the same as A, so the sentence is a no-op;
   - **keep**: B drifts in the way the sentence prevents;
   - **strengthen**: both drift, so the wording is too weak to beat the default; propose a
     stronger leading word, not more sentences.
   One run per arm is a signal, not proof: when the difference is marginal, say so and offer
   a second run before deleting.
6. **Report** under 250 words: suspect | lever | A vs B in one line | verdict | proposed edit.
   Delete whole sentences, never trim words. Apply edits only after the user agrees.
