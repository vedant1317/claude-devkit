---
name: code-review-standards
description: >
  How to review code — and self-review your own diff before pushing — at the standard a
  senior architect would hold: a severity-ordered pass (correctness → security → data safety
  → API contract → readability → style), what blocks a merge vs what is a nit, how to review
  a diff you don't fully understand, and how to review AI-generated code (plausible-but-wrong
  patterns, hallucinated APIs, over-engineering). Use this skill whenever you: are asked to
  "review this PR / diff / change", "take a look at", "LGTM?", or "is this okay to merge";
  are about to push or open a PR yourself (self-review is mandatory, same checklist);
  received code from an AI model or copied it from anywhere and intend to commit it; are
  merging someone else's branch; or are deciding whether a finding should block a merge.
  If a diff exists and a merge decision is pending, this skill applies.
---

# Code Review Standards

## Purpose

This skill defines how a change earns a merge. Following it guarantees that every merged
diff was checked in severity order by someone (possibly you, reviewing yourself) who read
enough surrounding code to judge it, and that every finding was phrased so the author knows
whether it blocks and what to do about it.

## The standard

- **Review in severity order, always the same order:** correctness → security → data safety
  → API contract → readability → style. The order exists because attention is a budget: a
  reviewer who spends it on naming before checking the auth branch has reviewed nothing.
  Stop descending when out of time — a review that covered correctness and security but not
  style is a valid review; the reverse is not.
- **Every finding carries a severity label** and the labels have fixed meanings:
  - `[blocker]` — merge is wrong until fixed: incorrect behavior, security hole, data loss
    risk, breaking API change without versioning/migration, missing regression test for a
    bug fix, secret in the diff.
  - `[should]` — fix before merge unless there's a stated reason not to: missing error
    handling on I/O, unbounded query, misleading name that will cause a future bug, test
    that mirrors implementation.
  - `[nit]` — author's call, never repeat it twice in one review, never let it delay a
    merge: formatting, naming taste, comment phrasing. If a linter could catch it, it should
    be linter config, not a review comment (see `project-bootstrap`).
- **You may not approve a diff you don't understand.** "It looks fine" about code you can't
  explain is a rubber stamp. Your options are: read the surrounding code until you can
  explain the change, run it, ask the author to explain, or say explicitly "I reviewed X and
  Y; I could not judge Z" so the gap is visible.
- **Self-review before pushing is the same checklist**, run on `git diff main...HEAD` as if
  a stranger wrote it. Half of blockers are caught by their own author reading the diff cold
  (see `git-workflow` for staging discipline that makes the diff readable).
- **AI-generated code gets a stricter pass, not a lighter one.** It compiles, reads
  confidently, and is wrong in ways human code isn't (details in Workflow step 6). The
  author who prompted it owns it exactly as if they typed it.
- **Findings are phrased about the code, with the reason and a way out.** "This breaks when
  the list is empty — `items[0]` throws; guard or use `.find()`" — not "why would you do
  this?". Ask questions when genuinely unsure; state findings when sure. Say one true
  positive thing when you see a good decision; reviewers who only emit defects train authors
  to hide code.
- **Review the tests as hard as the code.** A diff whose tests assert nothing meaningful
  (see `testing-and-validation`) is unverified, and "has tests" is not the same as "is
  tested".

## Workflow

1. **Read the PR description and the linked issue first — establish intent.**
   You cannot judge correctness without knowing what the change is supposed to do. No
   description, or description says "fixes stuff"? First finding: `[should]` write one (see
   `git-workflow` for the PR template). Note the claimed scope; diff lines outside that
   scope get extra suspicion (drive-by changes hide bugs).

2. **Size-check before depth.** More than ~400 changed lines of non-generated code cannot be
   reviewed at this standard in one sitting. Options: ask for a split, or review it in
   labeled sittings ("reviewed models + routes today, frontend tomorrow"). Never let size
   pressure you into skimming — say what you actually covered.

3. **Pass 1 — correctness.** Read the diff hunk by hunk asking "when does this line NOT do
   what the author intended?" Standard traps to check every time:
   - boundaries: empty list, `null`/`undefined`/`None`, zero, one item, duplicate items
   - async: missing `await`, unhandled rejection, parallel writes to the same doc
   - error paths: what happens when the DB call / boto3 call / fetch throws — is the error
     swallowed, does the response still get sent, is a partial write left behind
   - off-by-one, timezone, float-money arithmetic
   Verify your read by *running* anything you're less than sure about: check the branch out,
   write a 5-line scratch script or hit the endpoint. Running beats squinting.

4. **Pass 2 — security, then data safety.** Security (deep dive: `security-baseline`):
   input validation on every new externally-reachable parameter, authZ check on every new
   route (not just authN — *who* is allowed?), secrets in code or logs, NoSQL injection
   (`req.body` fed to a Mongo query operator position), IAM policy broader than the change
   needs. Data safety: migrations reversible, deletes soft or confirmed intentional,
   unbounded `find({})` on a growing collection, writes without validation that will poison
   the collection for later readers.

5. **Pass 3 — API contract, then readability, then style.** Contract: does the change alter
   a response shape, status code, event format, or exported function signature that existing
   callers depend on? Search callers before deciding it's safe (`grep -rn "functionName"
   src/`). Readability: could you explain each function's job in one sentence; are names
   telling the truth (`getUser` that also *creates* a user is a `[should]`). Style: only
   what the linter missed, only as `[nit]`.

6. **AI-generated code: run the specific traps checklist.** In rough order of frequency:
   - **Hallucinated or wrong-version APIs** — a method that doesn't exist or belongs to a
     different library version. Verify every import and non-obvious API call against the
     installed version (`npm ls <pkg>` / `pip show <pkg>`, then the actual docs), not
     against plausibility.
   - **Plausible-but-wrong logic** — code that handles the happy path beautifully and
     invents behavior for edge cases (wrong default, silently catching and continuing).
     Re-derive edge-case behavior from the requirement, not from the code.
   - **Over-engineering** — factories, config options, and abstraction layers nothing asked
     for. Finding: `[should]` delete speculative generality; it's future review burden with
     no present value (see `refactoring-and-quality`).
   - **Stale idioms** — patterns from older library versions (class components, callback
     Mongoose, `aws-sdk` v2 style in a v3/boto3 codebase).
   - **Confident tests that assert nothing** — mocks asserting they were called, snapshots
     of everything. Apply `testing-and-validation` to them.
   - **Subtly ignored instructions** — the prompt said "don't change the schema" and one
     field changed anyway. Diff against the stated scope line by line.

7. **Write up findings: severity label + location + why + suggested way out.** Group nits at
   the end under one comment. End with an explicit verdict: "Approve", "Approve after
   blockers", or "Request changes: N blockers". For a worked example of the full pass and
   the write-up format, read `references/worked-review.md`.

8. **Self-review variant (before every push):** run `git diff main...HEAD` in a fresh
   terminal, top to bottom, executing steps 3-6 on your own code. Additionally check: no
   leftover `console.log`/`print` debugging, no commented-out code, no accidental file
   (`.env`, editor config, `node_modules` fragment — see `git-workflow`), and the diff
   contains *only* the change the branch name promises.

## Definition of done

- [ ] All three passes done in order (or the stopping point stated explicitly in the review).
- [ ] Every finding has a `[blocker]`/`[should]`/`[nit]` label, a location, a reason, and a
      suggested fix or question.
- [ ] Anything you couldn't judge is named as not-judged — no silent gaps.
- [ ] Any code you were <90% sure about, you ran (checkout, scratch script, curl) — not
      approved on vibes.
- [ ] New/changed tests reviewed against `testing-and-validation` (they fail if behavior
      breaks; they don't mock own logic).
- [ ] AI-authored diffs: every import and non-obvious API verified against installed
      versions; scope diffed against what was asked.
- [ ] Verdict stated explicitly; zero blockers outstanding if verdict is Approve.
- [ ] Self-review: pushed only after reading your own full diff cold and removing debug
      leftovers.

## Failure modes

- **Symptom:** Review contains 12 comments, 11 about naming and formatting, and misses that
  the new route has no auth check.
  **Correction:** Severity order was inverted. Restart at correctness/security; do not write
  a single style comment until those passes are done. If style dominates your findings,
  install/extend the linter instead (see `project-bootstrap`).

- **Symptom:** "LGTM" on a 900-line PR 15 minutes after it opened.
  **Correction:** That's an unreviewed merge with a signature on it. Either split it, review
  in labeled sittings, or state what subset you actually reviewed. Approving what you didn't
  read converts review from a safety mechanism into theater.

- **Symptom:** Reviewer requests changes for a `[nit]`-level disagreement (variable naming
  taste), blocking a correct fix for two days.
  **Correction:** Nits never block. Label it, let the author decide, approve. Blocking power
  is reserved for the fixed `[blocker]` definition in The standard — this keeps review fast
  enough that people keep doing it.

- **Symptom:** Author responds to every finding with a fix commit; reviewer approves without
  reading the fix commits.
  **Correction:** Fix commits are diffs too — review them (they're small; it's fast). The
  most common place a new bug enters a PR is the hasty response to review feedback.

- **Symptom:** AI-generated diff approved because "the tests pass".
  **Correction:** The AI wrote the tests too — they encode the same misunderstanding. Verify
  the *behavior against the requirement* (run it, curl it) and check the traps list in
  Workflow step 6. Passing self-written tests proves internal consistency, not correctness.

- **Symptom:** Reviewer finds a real bug but phrases it as "this is wrong lol" with no
  reason; author gets defensive; thread derails; bug ships anyway in the noise.
  **Correction:** Phrase = code + condition + consequence + way out ("`await` missing on
  line 42 — under load the response returns before the write commits; add `await` and see
  the test in ..."). The phrasing rule isn't politeness theater; it's what makes findings
  actionable and verifiable.

- **Symptom:** Self-review skipped because "I just wrote it, I know what's in it".
  **Correction:** You know what you *meant*, which is exactly why you can't see what you
  typed. Reading the diff cold catches the wrong-file edit, the debug line, the accidental
  `.env`. Five minutes, every push, no exceptions.

## References

- `references/worked-review.md` — a complete worked review of a small flawed Express diff:
  the diff itself, the three passes with the reviewer's actual reasoning, every finding
  labeled and phrased, and the final verdict. Read it once before your first review and
  again whenever your reviews drift toward style-only comments.

Related skills: `testing-and-validation` (the bar the diff's tests must meet),
`security-baseline` (deep checklist behind pass 2), `git-workflow` (PR craft, atomic
commits that make diffs reviewable), `refactoring-and-quality` (what over-engineering and
smells look like), `codebase-onboarding` (how to read unfamiliar surrounding code fast),
`node-api` / `react-frontend` / `python-engineering` (stack-specific correctness traps).
