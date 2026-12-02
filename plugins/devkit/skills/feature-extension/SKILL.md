---
name: feature-extension
description: Extend or change an existing codebase without breaking it — find the right seam
  for the new code, follow the project's existing conventions, keep API and data contracts
  backward compatible, and hold scope. Use whenever the task is "add X", "change Y so it also
  does Z", "support a new field/endpoint/page/module", or any modification to working code —
  even small ones, and even when the user doesn't call it a "feature". If the codebase is
  unfamiliar, run codebase-onboarding first, then this.
---

# Feature Extension

## Purpose

Adding to working software is the most common engineering task and the most common way
working software gets broken. This skill produces changes that land where the code
expects them, keep every existing consumer working, and stay inside the requested scope.

## The standard

- The new code sits at a **seam** — a place where the codebase already varies (a new
  route file beside existing route files, a new pipeline stage beside existing stages),
  not spliced into the middle of something that worked.
- The change **follows the conventions already in the file**, even where you'd
  personally choose differently. A codebase with two styles is worse than one with a
  consistently mediocre style, because readers can no longer infer intent from form.
- Every **existing consumer still works**: old API responses keep their shape, old DB
  documents still load, old CLI flags still parse. Compatibility is proven, not assumed.
- **Scope is held.** The diff contains the requested change and nothing else. Problems
  discovered along the way are reported, not silently fixed.

## Workflow

### 1. Restate the change as a contract

Before touching code, write one sentence: *"After this change, when ⟨input/action⟩,
the system will ⟨new behavior⟩, and everything else behaves exactly as before."*
If you can't fill in the blanks, the requirement is ambiguous — resolve that first
(ask, or state your interpretation explicitly in the PR/report).

### 2. Find the seam

Locate where similar functionality already lives, and attach there:

```bash
# Where do features of this kind live?
grep -rn "router\.\(get\|post\)" server/ --include="*.js" | head -20   # Express routes
ls src/features/ src/pages/ src/components/                            # React structure
grep -rn "def main\|argparse" *.py */                                   # Python entry points
```

Read the two nearest neighbors of your new code end to end (e.g., two existing route
files before adding a third). They define the local convention: error handling shape,
naming, response envelope, test location. Your addition should be indistinguishable
in style from its neighbors.

If there is no seam — the change requires cutting into the middle of existing logic —
that is a signal to refactor first: make the change easy (a separate, behavior-preserving
commit, see `refactoring-and-quality`), then make the easy change.

### 3. Check the blast radius before writing

For everything you're about to modify, find its consumers:

```bash
grep -rn "functionName\|/api/route-path\|field_name" . \
  --include="*.js" --include="*.jsx" --include="*.py" --include="*.json"
# one --include per extension: grep's --include takes a single glob, not a brace list,
# so --include="*.{js,py}" silently matches nothing — the worst outcome for this step
```

Classify the change:
- **Additive** (new endpoint, new optional field, new module): safe by default. Prefer
  this shape whenever possible — most breaking changes can be re-designed as additive ones.
- **Modifying** (changing a response shape, renaming a field, altering behavior): every
  consumer found above must be updated in the same change, or the old behavior must be
  preserved alongside the new (versioned endpoint, optional flag, default that matches
  old behavior).
- **Data-shape change** (DB schema/document shape): old records must still load. Write
  code that tolerates both shapes (read-repair or defaults), or a migration script that
  is run and verified before the new code ships. Never assume the DB only contains
  documents the current code would have written. See `database-design`.

### 4. Implement smallest-first

Build the thinnest end-to-end slice first (route returns hardcoded shape → UI renders
it → then real logic), verifying at each step, rather than completing each layer in
isolation and integrating at the end. Integration is where extension bugs live; hit it
early while the diff is still small.

### 5. Verify both directions

- **New behavior works**: exercise the actual feature — run the app, hit the endpoint,
  click the flow (see `testing-and-validation` for the manual pass + automated test).
- **Old behavior unchanged**: run the existing test suite; manually re-run the one or
  two adjacent flows most likely to be disturbed (the neighbors from step 2). If the
  project has no tests, this manual regression pass is mandatory, not optional.

### 6. Report what you noticed but didn't do

Adjacent bugs, dead code, outdated docs, refactors that would help — list them in the
PR description or your report. This preserves the value of the observation without
contaminating the change. (In a Claude Code session, this is what a spawned follow-up
task or a TODO note is for.) One standing exception: a doc that actively lies about
current behavior gets fixed now, not listed — a false doc is a live hazard, not scope
creep (see `documentation`).

## Worked example A — new endpoint + UI in a MERN app

Task: "show total contact-form messages in the portfolio admin view."

1. Contract: *GET `/api/messages/count` returns `{ count: number }`; nothing else changes.*
2. Seam: `server/routes/` has `contact.js`, `github.js` — read both. Convention:
   router file exports an Express router; errors go through `next(err)`; responses are
   bare JSON objects. Add `server/routes/messages.js` matching that shape, mount it in
   the same place the others are mounted.
3. Blast radius: additive — new route, no existing consumer changes. The Mongoose model
   already exists; `countDocuments()` is read-only.
4. Slice: route returning `{ count: 0 }` → verify with `curl localhost:5001/api/messages/count`
   → wire `countDocuments()` → verify again → add the UI card in the client using the
   same fetch hook pattern the other cards use.
5. Verify: new endpoint curled; contact-form submit (nearest neighbor) still works;
   `npm test` green.

## Worked example B — new module in a Python audit pipeline

Task: "add an S3 public-bucket check to the audit tool" (arcon-style layout: one folder
per module, `config.py` constants, uat/prod split).

1. Contract: *`s3/` module produces `s3/{env}/public_buckets.json`; existing cloudtrail/
   iam/eip runs are untouched.*
2. Seam: the repo already varies by module folder — copy the structure of `eip/`
   (scripts subfolder, per-env output dirs). Thresholds/constants go in `config.py`
   like `KEY_AGE_THRESHOLD_DAYS`, not hardcoded.
3. Blast radius: additive. Shared code touched only if `aws_client.py` needs a new
   client getter — extend it the way existing getters are written.
4. Verify: run against uat with a read-only profile (`aws-cloud-ops` read-only rule),
   check the JSON output shape matches the other modules' style, then confirm an
   existing module still runs.

## Definition of done

- [ ] One-sentence contract written; the diff does exactly that and nothing else.
- [ ] New code's style is indistinguishable from its two nearest neighbors.
- [ ] All consumers of anything modified were found (grep evidence) and updated, or the
      change was made additive instead.
- [ ] Old data/requests still work: existing tests pass, adjacent flows manually re-run.
- [ ] New behavior verified against the running app, not just unit tests.
- [ ] Anything noticed-but-not-done is listed in the PR/report.

## Failure modes

- **Convention override.** Symptom: the new route uses try/catch + `res.status(500)`
  while every neighbor uses `next(err)`. The next reader now can't tell if the
  difference is intentional. Correction: match neighbors; propose style changes
  separately.
- **Invisible consumer.** Symptom: renamed a JSON field, updated the one frontend call
  you knew about, broke the mobile client / cron script / other page you didn't grep
  for. Correction: step 3 grep is mandatory; when consumers are unknowable (public
  API), the change must be additive or versioned.
- **Old-data crash.** Symptom: new code reads `user.preferences.theme`; documents
  created before this feature have no `preferences` and the page 500s only for old
  users. Correction: default at read time (`user.preferences?.theme ?? "light"`) or
  migrate first — decided consciously, not by luck.
- **Scope creep.** Symptom: "added the endpoint, and also upgraded Express, renamed
  three files, and reformatted the repo." Now the reviewer can't find the feature and
  a revert takes everything with it. Correction: one change per changeset; step 6 for
  the rest.
- **Integration-last.** Symptom: backend "done", frontend "done", nothing works
  together and the deadline is spent debugging the joint. Correction: thinnest
  end-to-end slice first (step 4).

## References

None bundled. Closest companions: `codebase-onboarding` (run it first on unfamiliar
code), `refactoring-and-quality` (make-the-change-easy loop when there's no seam),
`database-design` (migrations and dual-shape reads), `testing-and-validation` (the
verification pass), `code-review-standards` (self-review before pushing),
`git-workflow` (atomic commits for step 6 separation).
