# Thorough mode (`--thorough`)

Everything in SKILL.md applies; these are the extra steps, in phase order. Pass `model: "opus"`
on every spawn.

## Phase 1: plan review

Instead of the lean checklist, spawn `devkit:reviewer` in plan mode. On FIX, send the findings
(blocking and should-fix) to the same architect, re-run `check` yourself, spot-check its claims
(e.g. `scope` a file it says is now owned), then SendMessage the same reviewer to re-review:
previous blocking findings first, then only what changed. At most 2 revision rounds; then take
the plan with the remaining findings listed as risks.

## Phase 2: review every task

- After a builder's `DONE` and a clean `scope`, spawn `devkit:reviewer` (task mode) in the
  background for every task. After a fix round, the **same reviewer** re-reviews
  (`set <id> status=review` first).
- On `PASS`, a non-blocking finding that is a real user-facing bug (focus loss, data loss,
  broken a11y) in files **no later task owns** goes back to the builder as a fix round now
  (`set <id> status=fixing note=...`): after merge, only a new fix task could touch those files.
- `max_fix_rounds` is 3.

## Phase 3: more verifiers, more rounds

- Verifiers: pair 1 `devkit:project-auditor` ∥ `devkit:acceptance-tester`, then pair 2
  `devkit:reviewer` (final mode) ∥ `devkit:ui-qa` (if any `ui` task).
- Triage also counts as blocking: reviewer blocking findings, auditor "Fake or placeholder" /
  "Partially working" / an untested must-have, and ui-qa `medium`.
- Up to 3 verify rounds, then escalate with the remaining findings.
