---
name: skill-climb
description: Hill climb your skill descriptions, one change per measurement, to fire more reliably or cost fewer words.
argument-hint: "[misses | words | <skill name>] [--budget <usd>]"
disable-model-invocation: true
---

Goal: `$ARGUMENTS`. **misses** (default) raises the score; **words** cuts always-loaded words while
the score holds; a skill name limits the climb to that skill.

Work in a devkit repo checkout, on a branch. `SCORE` is
`python3 <repo>/plugins/devkit/skills/skill-climb/scripts/trigger_score.py`, run with
`--plugin <repo>/plugins/devkit`. One full pass costs about $4 on Sonnet at API prices; on a
subscription it draws on the usage limit.

1. **Agree the target.** Propose a stopping point (a score or word count, and a maximum number of
   attempts) and a budget, default $10. Done when the user says yes.
2. **Freeze the ruler.** `prompts.json` and the script stay untouched for the whole climb. When a
   miss looks like a wrong answer key, or like a prompt about code the test project lacks ("this
   file"), put it to the user and restart from a new baseline.
3. **Baseline.** Run `SCORE score --out ~/.cache/skill-climb/base.json`, and read
   `climb-log.tsv` for what was already tried. For **words**, also record the always-loaded total
   from the skill-evaluator's `skill_stats.py`. Done when both numbers are logged.
4. **Climb**, one hypothesis at a time:
   - Name the mechanism: which prompt misfires, which skill took it, and which words in the two
     descriptions explain that. Invoke `devkit:writing-for-agents` for how to word the change.
   - Edit one description.
   - Measure cheaply first: `--only <that skill>,<the skill it competes with> --runs 3`.
   - When that looks better, run the full set and `SCORE compare base.json new.json`.
   - **Keep** when the target improved in all 3 runs (for **words**: the count fell) and the full
     set broke nothing that stays broken on a second look; the noise is about one prompt per pass.
     **Revert** otherwise.
   - Add a log row either way, commit a kept change, and make it the new base.
   Done when the target or the limit from step 1 is reached.
5. **Change direction on a plateau.** After 3 reverts in a row, try another kind of change: edit the
   competing skill instead, merge or split two skills, or make one user-invoked.
6. **Confirm** once, at the end: the holdout set (`--set holdout`) against its own baseline, and
   the full set on the model the user works with (`--model opus`). A win that fails here was
   fitted to the practice prompts: revert it. Keep the holdout out of steps 3-5.
7. **Report** under 200 words: baseline to final, kept and reverted counts, each kept change in one
   line, money spent, and the best untried idea. Stop there; pushing is the user's call.
