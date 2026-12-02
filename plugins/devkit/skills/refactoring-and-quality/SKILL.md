---
name: refactoring-and-quality
description: >
  How to restructure code without breaking it, and which quality problems are worth fixing:
  the behavior-preserving discipline (never refactor and change behavior in the same
  commit), characterization tests before touching untested code, smells worth fixing vs
  vanity churn, the incremental strangler approach for big rewrites, and knowing when to
  stop. Use this skill whenever you: are asked to "clean up", "refactor", "restructure",
  "modernize", "simplify", or "split up" code; find yourself saying "while I'm here I'll
  also..."; face a 300-line route handler or a god-module you need to change; are tempted
  to rewrite a working file from scratch; inherited untested code you must modify; or are
  measuring code quality and deciding what's worth acting on. If the plan is "change the
  structure but not the behavior", this skill applies before you touch anything.
---

# Refactoring and Quality

## Purpose

This skill makes restructuring safe and worth doing. Following it guarantees that behavior
never changes by accident (every structural change is verified against pinned behavior),
and that refactoring effort lands on smells that cause bugs and slow changes — not on
churn that only satisfies taste.

## The standard

- **One commit changes behavior OR structure, never both.** A refactor commit's diff can be
  reviewed by asking only "is this the same behavior?"; a feature commit's diff by asking
  only "is the new behavior right?". Mixed commits force the reviewer to answer both at
  once, which is how regressions slip through. Commit message says which kind it is:
  `refactor: extract eip filtering from audit handler (no behavior change)`.
- **No refactoring without a green safety net.** If tests exist and pass, refactor. If they
  don't, write characterization tests first — tests that pin *current* behavior, including
  behavior that looks wrong. You are not endorsing the behavior; you are making change
  detectable. Bugs found while characterizing get a TODO-test marked `.todo`/`xfail` and a
  ticket, fixed in a separate behavior commit — never fixed silently mid-refactor.
- **Refactor on demand, not on schedule.** The trigger is friction on real work: you're
  about to add a feature and the structure fights you (rule of thumb: make the change easy
  — that's the refactor commit — then make the easy change — that's the feature commit).
  Code that is ugly but stable and unvisited stays as it is; touching it adds risk and zero
  value.
- **Smells worth fixing** (they cause bugs or slow every future change): duplicated logic
  that must change in lockstep (>2 copies), functions doing several jobs (a name with "and"
  in it), dependency direction violations (low-level module importing from high-level, or
  circular imports), mixed I/O and logic in one function (blocks testing — see
  `testing-and-validation`), dead code (delete, don't comment out — git remembers, see
  `git-workflow`), booleans/flags that switch a function between unrelated modes.
- **Vanity churn — do not spend review budget on it:** reordering for taste, renaming that
  doesn't fix a lie, converting working patterns to newer syntax with no behavior benefit,
  wrapper layers "for flexibility" nobody asked for, splitting a coherent 60-line function
  into six 10-line fragments that must be read together anyway. Abstraction is a debt you
  take on to remove duplication that already exists — never to anticipate duplication.
- **Metrics that matter** (each predicts change-cost): duplication (same logic in N places),
  function length as a *flag* (>~40 lines: look; it may still be fine if it's one linear
  job), dependency direction and cycles (`madge --circular src/` for JS, `pydeps` or import
  order for Python), number of files you must touch for one typical change. **Metrics that
  don't:** raw line count, file count, coverage percentage as a target (see
  `testing-and-validation`), "cyclomatic complexity" chased below thresholds by fragmenting
  functions.
- **Big rewrites use the strangler pattern, not big-bang.** New structure grows next to the
  old, traffic/callers move over one slice at a time, old code is deleted only when nothing
  calls it. At every intermediate commit the system works and ships. A branch that
  "rewrites the module" and stays open for three weeks is a merge conflict with a deadline.

## Workflow

1. **Name the goal and the stopping line before the first edit.**
   Write one sentence: "Extract X so that adding Y becomes a one-file change." If you can't
   name the concrete change this refactor makes easier, stop — it's vanity churn. The
   stopping line: which files are in scope; everything else is out, however tempting.

2. **Establish the safety net.**
   Run the existing suite; note what covers your target (`npx vitest run --coverage` /
   `pytest --cov`). For uncovered target code, write characterization tests: call the real
   function with realistic inputs (recipes in the test-recipes reference bundled with
   the `testing-and-validation` skill), assert whatever it *actually returns today* (run it to
   find out — capture output, paste as the expectation). Cover: happy path, each branch you
   can reach, one error path. Commit them separately: `test: characterize audit handler
   before refactor`. Verify: suite green, and deliberately breaking the target function
   makes at least one test fail.

3. **Refactor in small named moves, running tests after each.**
   Use the standard moves — extract function, extract module, inline needless indirection,
   move I/O to the edges (fetch/save at top and bottom, pure logic in the middle), replace
   flag argument with two functions. One move → run tests → commit. A move that breaks
   tests gets fixed or reverted *before* the next move; never stack broken moves. Keep each
   commit mechanically reviewable: a pure `extract` commit should show identical lines
   moving, which a reviewer can verify in seconds (`git diff --color-moved=zebra`).

4. **For a fat handler or god-module, follow the worked example.**
   Open `references/worked-refactors.md` — it walks the two house-stack cases end to end:
   untangling a 120-line Express route handler (validation → service → I/O edges) and
   splitting a Python pipeline god-module along fetch/parse/summarize seams with a
   strangler migration. Match your situation to the closer example and copy its sequence.

5. **For rewrites too big for one sitting, set up the strangler seam.**
   Create the new module; route ONE caller (or one route, one event type, one report) to it
   behind the existing interface; ship; watch (see `observability-and-incidents`); migrate
   the next slice. Keep a checklist of callers in the PR description. Delete the old path
   the same week the last caller moves — a permanently-half-strangled module is worse than
   either endpoint.

6. **Stop at the stopping line.**
   You will uncover more smells than you scoped — that is normal. Out-of-scope findings
   become tickets (one line each: file, smell, the change it will block), not commits.
   Verify against step 1's sentence: is the named change now easy? Then you're done, even
   though the code is not "perfect". Perfect is not the goal; the named change is.

7. **Final verification: behavior is provably unchanged.**
   Full suite green; then the manual pass exactly as `testing-and-validation` step 8
   prescribes (curl the touched endpoints / run the pipeline on a known input and diff its
   output byte-for-byte against a pre-refactor run). For pipelines: run old code and new
   code on the same input, `diff old_output.json new_output.json` — empty diff or
   explainable diff only. Self-review the full branch diff per `code-review-standards`
   before pushing.

## Definition of done

- [ ] Every commit in the branch is purely structural or purely behavioral — verifiable by
      reading each commit message and diff (`git log --oneline`, then spot-check).
- [ ] Characterization tests existed (and were committed) before the first structural
      change to previously-untested code.
- [ ] Suite green after every commit, not just at the end (`git rebase -x "npx vitest run"
      main` — or the pytest equivalent — passes if you want proof; note: interactive rebase
      flags don't run in some agent environments — running the suite at HEAD plus reading
      each diff is the acceptable fallback).
- [ ] Pipeline/API output verified identical on a real input (diff transcript or curl
      comparison in the PR).
- [ ] The step-1 sentence is satisfied: the named future change is now demonstrably easier
      (say how, in one line, in the PR).
- [ ] No scope creep: files changed matches the declared stopping line; out-of-scope smells
      are tickets, not commits.
- [ ] Dead code deleted, not commented out; no new abstraction with a single caller unless
      the second caller is in the same PR.

## Failure modes

- **Symptom:** "Refactored the handler and fixed the validation bug while I was in there" —
  one commit.
  **Correction:** Split it, even after the fact: `git reset HEAD~1`, re-commit as
  behavior-fix (with its regression test) then structure, or the reverse order. A reviewer
  cannot verify "same behavior" and "correct new behavior" in one diff, so neither gets
  verified (see `git-workflow` for the mechanics).

- **Symptom:** Rewrote an untested module "carefully" without characterization tests;
  three subtle behaviors changed (default value, error message shape, sort order) and a
  consumer broke a week later.
  **Correction:** Untested + restructured = unverifiable. The characterization step is
  precisely for behaviors nobody remembers are load-bearing — error message shapes and sort
  orders are contract to *somebody* (see Hyrum's law; and `code-review-standards` pass 3).

- **Symptom:** The "quick cleanup" branch is 60 files, touches naming, formatting, folder
  layout, and two logic changes, and nobody will review it.
  **Correction:** Abandon the branch; re-do as 3-5 single-purpose PRs with the logic
  changes first and separate. Reviewability is a hard constraint on refactor size, not a
  nicety — an unreviewable refactor is an unverified one.

- **Symptom:** Extracted an abstraction ("BaseAuditRunner", "utils/helpers.js") that has
  one implementation and one caller "for when we add more audits".
  **Correction:** Inline it back. Speculative abstraction is the most common AI-and-junior
  smell (see `code-review-standards` on over-engineering): you pay indirection cost today
  for duplication that may never come. Extract on the *second* concrete duplicate, when
  the real shape of the commonality is known.

- **Symptom:** Function-length lint set to 20 lines; codebase becomes confetti of
  `doStep1of4()` fragments, each meaningless alone.
  **Correction:** Length is a flag, not a rule. A 50-line function that reads top-to-bottom
  as one linear job is better than five fragments with shared mutable arguments. Split at
  *seams of meaning* (validation / decision / I/O), not at line counts.

- **Symptom:** Strangler migration stalled at 60% for two months; every change now must be
  made in both the old and new module.
  **Correction:** Half-migrated is the most expensive state — set a caller-migration
  checklist with dates when you start, and treat finishing (deleting the old path) as part
  of the work, not an optional epilogue. If priorities changed, roll back to one path
  deliberately rather than living split.

- **Symptom:** Refactoring session with no stopping line turns into a full-week detour;
  the feature that motivated it still isn't built.
  **Correction:** Re-read step 1. The refactor exists to serve a named change; when that
  change is easy, ship and return to the feature. Log the remaining smells as tickets —
  writing them down releases the itch to fix them now.

## References

- `references/worked-refactors.md` — both house-stack worked examples, end to end with
  commit sequence: (1) untangling a fat Express route handler into validation → service →
  I/O edges; (2) splitting a Python pipeline god-module along fetch/parse/summarize seams
  using a strangler migration. Open it at Workflow step 4 when your case matches.

Related skills: `testing-and-validation` (characterization test recipes; the manual
verification pass), `code-review-standards` (reviewing structural diffs; over-engineering
traps), `git-workflow` (atomic commits, splitting a mixed commit, `--color-moved`),
`debugging` (when the refactor *did* change behavior and you must find where),
`feature-extension` (the make-the-change-easy / make-the-easy-change loop),
`performance-optimization` (do not "optimize" during a refactor — measure first, separately).
