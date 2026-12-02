---
name: debugging
description: >-
  Systematic debugging at senior standard — reproduce first, binary-search the
  fault space, one hypothesis at a time, instrument before guessing. Use this whenever
  something is broken and the cause is not already known: "it's throwing an error", "500 on
  this endpoint", "works locally but not in prod", "the page is blank", "this worked
  yesterday", "intermittent failure", "CORS error", "it hangs", "memory keeps growing", or any
  stack trace pasted into chat. Use it BEFORE proposing fixes — if you are about to change
  code to "see if it helps", stop and load this skill. For per-symptom recipes (500s, CORS,
  hydration, leaks, hangs, env drift) see references/debugging-playbooks.md.
---

# Debugging

## Purpose

Find the actual cause of a defect and fix that cause — not a symptom, not a lookalike bug
from training data — using a reproducible, evidence-driven loop. The outcome this skill
guarantees: a fix you can explain ("the bug was X, caused by Y, proven by Z"), verified by
the same reproduction that demonstrated the bug.

## The standard

- **No fix without a reproduction.** Before changing code you can trigger the bug on demand
  (a failing test, a curl command, a click sequence) — because without one you cannot know
  the fix worked. The only exception: prod-only bugs you cannot safely reproduce; then the
  reproduction is a prod observation you can re-check (see `observability-and-incidents`).
- **Read the actual error.** The real message, the first error (not the last — later errors
  are usually fallout), the exact file:line in the stack trace. Not "this looks like that
  CORS thing" — the text in front of you. Pattern-matching to a familiar bug before reading
  the evidence is the number-one debugging failure of both juniors and AI models.
- **One hypothesis at a time.** Each experiment changes one thing and predicts its outcome
  *before* running. If you changed three things and it works, you have learned almost nothing
  and shipped two superstitions.
- **Experiments get reverted.** Every probe (log line, commented-out block, hardcoded value)
  is removed once it has answered its question. The fix commit contains the fix, only.
- **A debugging log exists** for anything longer than ~15 minutes: what you tried, what you
  predicted, what happened. This prevents circular debugging and makes handoff possible.
- **The fix is explained, then verified.** You can complete the sentence "the bug was X,
  caused by Y, proven by Z" — and the original reproduction now passes, plus a regression
  test exists where feasible (see `testing-and-validation`).

## Workflow

### 1. Reproduce it

Turn the report into a trigger you control:

```bash
# API bug → a curl you can rerun
curl -si -X POST http://localhost:3000/api/expenses \
  -H "Content-Type: application/json" -d '{"amount": 12.5, "category": "food"}'

# Pipeline bug → rerun on the saved raw input that failed
python -m my_tool parse --input output/raw-2026-07-05.json

# UI bug → an exact click path, at a stated viewport, in a stated browser
```

Record the trigger and the exact observed-vs-expected behavior in the debugging log (below).
If you cannot reproduce: gather the variables that differ (env, data, timing, user), and
reproduce the *conditions* — do not start fixing. Intermittent? See the heisenbug section.

**Verify:** running the trigger twice produces the failure twice (or, for intermittents, you
have a loop that produces it within N runs — see below).

### 2. Read the evidence — all of it, literally

- Read the **first** error in the log/console, not the last. Scroll up.
- Read the whole message including the parenthetical and the "caused by". `Cannot read
  properties of undefined (reading 'map')` names the property — that names the variable.
- Open the top stack frame that is *your code* (skip frames in `node_modules`/site-packages)
  and read that line and the 10 lines above it.
- Browser bugs: DevTools Console AND Network tab (status, response body, request headers).
  A "CORS error" in the console is frequently a 500 wearing a CORS costume — check what
  status the Network tab shows first (see playbooks).

**Verify:** you can restate the error in your own words, naming the file, line, and the
value that was wrong. If you can't, you haven't read it yet.

### 3. Binary-search the fault space

Do not read the whole system. Cut it in half, test which half contains the bug, repeat:

- **Along the data path:** request → route → handler → service → DB. Probe the middle:
  log the value entering the service. Right there? Bug is downstream. Wrong? Upstream.
- **Along time:** it worked before. `git bisect` finds the breaking commit in log₂(n) steps:

```bash
git bisect start
git bisect bad HEAD
git bisect good v1.2.0          # last known-good tag/commit
# git checks out the midpoint; run your reproduction, then:
git bisect good   # or: git bisect bad
# repeat until it prints the first bad commit; then:
git bisect reset
```

- **Along the config:** works locally, fails in prod → diff the environments variable by
  variable (playbook: env-var drift).
- **Yours vs. dependency vs. environment:** reproduce with a minimal snippet that uses the
  dependency directly, outside your app. Snippet fails too → dependency or environment
  (check the version changelog, pin or upgrade). Snippet works → it's your code. Suspect
  your own code first; it has ~100x the defect rate of a mature library.

**Verify:** each probe halves the suspect region. If two consecutive probes didn't shrink
it, you are guessing — go back to the evidence.

### 4. Hypothesize → predict → test, one at a time

Write it in the log before running: *"Hypothesis: `CORS_ORIGINS` on Render lacks the new
Vercel domain. Prediction: response headers will show no `Access-Control-Allow-Origin`.
Test: `curl -si -H "Origin: https://app.vercel.app" https://api.onrender.com/api/health`."*

Instrument before guessing — add targeted evidence-gathering rather than speculative fixes:

```javascript
console.log("[dbg] expense payload:", JSON.stringify(req.body), "user:", req.userId);
```
```python
print(f"[dbg] {len(events)=} first_keys={list(events[0]) if events else None}", file=sys.stderr)
```

Tag every probe `[dbg]` so `grep -rn "\[dbg\]" src/` finds them all for removal later.
Prediction confirmed → narrow further or you've found it. Refuted → hypothesis is dead;
revert the probe's collateral changes, write the result in the log, next hypothesis. Do not
keep half-believing a refuted hypothesis.

### 5. Fix the cause, revert the experiments, verify

- Fix at the causal point, not where the symptom surfaced. Wrapping the crash site in
  `try/except` or `?.` when the real bug is upstream converts a loud bug into a silent one.
- Remove all instrumentation: `grep -rn "\[dbg\]"` must return nothing; `git diff` must
  contain only the fix. Anything unexplainable in the diff gets reverted.
- Rerun the original reproduction — it must pass. Rerun the surrounding tests. Add a
  regression test that fails without the fix and passes with it (`testing-and-validation`).
- Write the one-sentence explanation into the commit message (`git-workflow`).

**Verify:** the "bug was X, caused by Y, proven by Z" sentence is written and true.

## Bug-class notes (what changes per class)

- **Backend/API:** reproduce with curl, never only through the UI — it removes the frontend
  as a variable. Log the request as received (after middleware), not as sent.
- **Frontend/UI:** three suspects in order — the data (Network tab: what did the API really
  return?), the state (React DevTools: what is in the component's props/state?), the render
  (only then read JSX). Most "UI bugs" are data bugs.
- **Async/race:** symptoms — intermittent failure, order-dependent tests, "fixed" by adding
  a sleep. Never ship a sleep: it converts a reliable failure into a rare one. Find the
  unawaited promise (`node --unhandled-rejections=strict`), the shared mutable state, or the
  missing dependency in a `useEffect`. Make the race deterministic to reproduce it: add an
  artificial delay *at the suspected interleaving point* — as a probe, then revert.
- **Works-locally-fails-in-prod:** the bug is in a *difference*: env vars, Node/Python
  version, build vs. dev mode (`npm run build && npm run preview` reproduces prod builds
  locally), data volume, cold starts, `NODE_ENV`. Enumerate differences and bisect them —
  playbook: env-var drift; and see `deployment-cicd` for where prod config lives.
- **Heisenbugs:** first, make it loud. Loop the reproduction (`for i in $(seq 50); do npm
  test -- --run flaky.test.js || break; done`), stress timing, freeze inputs (fixed seed,
  fixed clock, recorded network via saved fixtures). A heisenbug is a race, an uninitialized
  value, or an environment dependency ~90% of the time — instrument for those three first.

## The debugging log

Keep it in the scratchpad or a `DEBUGLOG.md` you delete before merging. Format:

```markdown
BUG: POST /api/expenses returns 500 in prod, 201 locally. Repro: curl (above), prod URL.
- 14:02 H1: body not parsed (missing express.json in prod path?). Predict: req.body undefined
  in logs. Result: body present. DEAD.
- 14:11 H2: MONGODB_URI on Render points at old cluster. Predict: conn error in Render logs.
  Result: "MongoServerSelectionError" in logs at 14:09. CONFIRMED → root cause: env drift.
- Fix: updated MONGODB_URI on Render; added /api/health db check to CI smoke test.
```

Why: memory is the first thing debugging pressure destroys. The log stops you from retrying
dead hypotheses at hour two, and lets another engineer (or model) take over mid-hunt.

## Definition of done

- [ ] Reproduction existed before the fix and passes after it.
- [ ] The first error was read at file:line; the explanation names cause, not symptom.
- [ ] Each experiment tested one hypothesis with a stated prediction (log shows this).
- [ ] All `[dbg]` instrumentation removed; `git diff` contains only the fix.
- [ ] Regression test added, or a stated reason why not (e.g., prod-env-only condition —
      then a monitoring check instead, see `observability-and-incidents`).
- [ ] Root cause sentence recorded in the commit/PR (`git-workflow`, `code-review-standards`).
- [ ] If the cause was env drift or a dependency: the fix includes prevention (env var added
      to `.env.example` and deploy checklist; version pinned), not just the correction.

## Failure modes

- **Pattern-matched diagnosis.** Symptom: "this is the classic X error" within seconds,
  followed by a fix for a bug you don't have; the real message said something else.
  Correction: quote the actual error text into your log before hypothesizing. If your
  diagnosis doesn't cite the message, it's a guess. This is *the* failure mode to watch for
  in AI-assisted debugging.
- **Shotgun fixing.** Symptom: five changes at once, bug gone, no idea why; two of the five
  are now permanent superstition and one masks a second bug. Correction: revert all five,
  reapply one at a time against the reproduction.
- **Fixing the symptom's location.** Symptom: `?.` / `try:pass` added where it crashed; the
  crash stops, corrupted data flows onward silently. Correction: ask "why was this value
  wrong?" until the answer is a decision in code, and fix there.
- **Debugging without reproducing.** Symptom: "deployed a likely fix, waiting to see if it
  recurs." Correction: that is not a fix, it's a bet with days-long feedback. Build the
  reproduction first, even when it's tedious — especially when it's tedious.
- **Leaving instrumentation in.** Symptom: `console.log` of request bodies (possibly with
  secrets) in prod logs weeks later. Correction: `[dbg]` tag + grep sweep before commit; a
  permanent logging need goes through structured logging instead (`observability-and-incidents`,
  `security-baseline` for what must never be logged).
- **Blaming the dependency first.** Symptom: hours reading library issues for a bug in your
  own argument order. Correction: minimal-snippet test (step 3) before opening GitHub issues;
  your code is guilty until proven innocent.
- **Adding sleeps to async bugs.** Symptom: `setTimeout`/`sleep(2)` "fixes" a race; it
  returns under prod load at 3am. Correction: a sleep is a probe, never a fix — find the
  ordering guarantee that's missing (await, lock, transaction, idempotency key).

## References

- `references/debugging-playbooks.md` — per-symptom recipes with commands: HTTP 500s, CORS
  failures, React hydration/blank-page errors, memory leaks, hanging processes, env-var
  drift. Open it when your bug matches a playbook title; the workflow above still governs.

Related skills: `testing-and-validation` (regression tests, smoke tests),
`observability-and-incidents` (prod evidence: logs, metrics, incident flow),
`codebase-onboarding` (debugging in a repo you don't know — recon first), `git-workflow`
(bisect hygiene, fix commits), `performance-optimization` (when "slow" is the bug),
`node-api` / `react-frontend` / `python-engineering` (stack-specific conventions),
`aws-cloud-ops` (CloudTrail/IAM evidence for cloud-side bugs), `handbook` for the index.
