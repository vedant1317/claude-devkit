---
name: skill-evaluator
description: Grade devkit skills, commands and agents against writing-for-agents and propose the fixes.
argument-hint: "[skill name | path | --all]"
disable-model-invocation: true
---

Target: `$ARGUMENTS` (a skill name, a path, or `--all`; empty means `--all`).

1. **Load the rules.** Invoke the Skill tool with `devkit:writing-for-agents` and read
   [`SKILL-MECHANICS.md`](../writing-for-agents/SKILL-MECHANICS.md). Every verdict below cites
   one of their levers by name; this skill adds no rules of its own.
   Done when both are in context.
2. **Measure.** Run
   `python3 "${CLAUDE_PLUGIN_ROOT}/skills/skill-evaluator/scripts/skill_stats.py" "${CLAUDE_PLUGIN_ROOT}"`
   (add `--json` to filter). It reports invocation, body lines, description words, pointers,
   broken pointers, negations, flags, cross-file duplicates and the total always-loaded words.
   Done when you have the table; trust it over your own counting.
3. **Grade each target** on the levers, reading the file in full:
   - **invocation**: user-invoked unless the agent or another skill must reach it alone, or an
     agent preloads it via `skills:`. Preloading only works for model-invoked skills (tested;
     `name` and `plugin:name` both resolve). Playbooks that only agents need belong in plain
     files their agent bodies point at, at zero main-session context load.
   - **pointer**: description front-loads the leading word, one trigger per branch, no
     identity the body repeats; a user-invoked description is a human one-liner.
   - **hierarchy**: steps first; reference only some branches reach is disclosed behind a
     pointer; no sprawl.
   - **completion criteria**: every step ends on one, clear and demanding.
   - **leading words**: the same concept uses the same word everywhere; restated triads
     collapse into one word.
   - **negation**: prohibitions rephrased as the positive target unless a hard guardrail.
   - **pruning**: duplication (point to the single source of truth), caches of the
     environment, sediment, no-ops.
   For `--all`, grade the five largest and every flagged item in full; for the rest, grade
   invocation and pointer only.
   Done when every target has a verdict on every lever it was graded on.
4. **Report**, most impact first, under 500 words for `--all`, 250 for one target:
   a table of target | lever | finding (file:line) | fix, then the always-loaded word total
   before and after the proposed invocation changes. List sentences you suspect are no-ops
   and hand them to `/devkit:deletion-test`; they are settled by running, not by debate.
5. **Change nothing** until the user picks fixes; then apply them and re-run step 2.
