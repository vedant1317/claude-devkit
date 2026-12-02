---
name: performance-optimization
description: Measure-first performance work. Use when anything is "slow", "laggy",
  "takes forever", or "times out" — a slow page load, a slow API endpoint, a Mongo
  query that drags, a Python script that runs for minutes, a huge bundle, a bad
  Lighthouse score, or Render free-tier cold starts. Also use BEFORE anyone starts
  optimizing ("should we add Redis?", "should we memoize this?", "rewrite it in X?")
  to decide whether the work is justified at all. Covers profiling (DevTools,
  Lighthouse, timing middleware, explain(), cProfile), the ROI-ordered usual wins
  (N+1, indexes, bundle size, caching, pagination), and cache invalidation.
---

# Performance Optimization

## Purpose

How to make things measurably faster without guessing. The discipline: get a number,
find the actual bottleneck, apply the cheapest fix that moves the number, re-measure,
stop. Outcome: every optimization you ship has a before number, an after number, and
an explanation of why it worked.

## The standard

- **No optimization without a measurement first.** "It feels slow" starts the work;
  a recorded number (ms, MB, score) authorizes a change. If you cannot produce the
  before number, you are not allowed to claim the after.
- **Optimize the bottleneck, not the code you happen to be reading.** A profile tells
  you where time goes; intuition about "inefficient-looking" code is wrong more often
  than right.
- **Fixes are applied in ROI order** (see Workflow step 3), cheapest-and-biggest
  first. Adding a cache before checking for a missing index is malpractice: the index
  fixes the cause, the cache hides it and adds invalidation risk.
- **Every change is verified against the same measurement**, same conditions (same
  dataset size, cold/warm state noted). A 400ms → 380ms "win" is noise; state your
  threshold before measuring (a real win for an API endpoint is usually ≥ 30%).
- **Performance work is premature when**: there is no user-facing symptom, no number
  exceeds its budget, the data volume that would make it matter doesn't exist yet, or
  the code is still changing shape (see `refactoring-and-quality` — clarity first,
  speed second). Write the budget instead (e.g. "p95 API < 300ms, LCP < 2.5s,
  JS bundle < 250KB gzipped") and move on.

## Workflow

### 1. Reproduce and record the baseline

Frontend (React/Vite on Vercel):
```bash
npx lighthouse https://yourapp.vercel.app --preset=desktop --output=json --output-path=./baseline.json
node -e "const r=require('./baseline.json');console.log({perf:r.categories.performance.score, LCP:r.audits['largest-contentful-paint'].displayValue, TBT:r.audits['total-blocking-time'].displayValue})"
```
Run 3 times, take the median — Lighthouse varies run to run. For interaction lag, use
Chrome DevTools → Performance tab, record the slow interaction, read the flame chart.

API (Express on Render) — add timing middleware once, keep it forever:
```js
app.use((req, res, next) => {
  const t0 = process.hrtime.bigint();
  res.on('finish', () => {
    const ms = Number(process.hrtime.bigint() - t0) / 1e6;
    console.log(JSON.stringify({ msg: 'req', method: req.method, path: req.route?.path ?? req.path, status: res.statusCode, ms: Math.round(ms) }));
  });
  next();
});
```
Then load the slow endpoint 10× and read the numbers:
```bash
for i in $(seq 10); do curl -s -o /dev/null -w "%{time_total}\n" https://api.example.com/api/projects; done
```
Note whether the first request is a Render free-tier cold start (~30–60s spin-up as of
2026) — that is a hosting behavior, not a code problem; the keepalive pattern in
`observability-and-incidents` addresses it.

Mongo query:
```js
const plan = await Model.find(query).explain('executionStats');
console.log(plan.executionStats.totalDocsExamined, plan.executionStats.nReturned,
            plan.executionStats.executionTimeMillis, plan.queryPlanner.winningPlan.stage);
```
`COLLSCAN` stage or `totalDocsExamined >> nReturned` = missing index.

Python script:
```bash
python3 -m cProfile -o profile.out audit_script.py --profile uat
python3 -c "import pstats; pstats.Stats('profile.out').sort_stats('cumulative').print_stats(15)"
```
For boto3 pipelines the top entries are almost always network calls — the fix is
fewer/batched calls or pagination handled properly, not micro-optimizing Python.

### 2. Identify the single biggest contributor

From the profile, name the one thing that costs the most: a specific query, a specific
component render, a specific loop of API calls. Write it down as a hypothesis with a
predicted saving ("the reviews lookup runs once per project → 40 queries; batching
should cut ~600ms of the 800ms total"). If the profile doesn't show a dominant cost
(flat profile), the problem is architectural (chatty client, oversized payloads) —
look at the network waterfall in DevTools instead. See `debugging` for hypothesis
discipline; it applies here unchanged.

### 3. Apply fixes in ROI order

Work down this list; stop at the first one that applies.

1. **N+1 queries** — a query inside a loop. Mongoose:
   ```js
   // BEFORE: 1 + N queries
   const projects = await Project.find({ userId });
   for (const p of projects) p.tags = await Tag.find({ projectId: p._id });
   // AFTER: 2 queries
   const projects = await Project.find({ userId }).lean();
   const tags = await Tag.find({ projectId: { $in: projects.map(p => p._id) } }).lean();
   ```
   Python/boto3 equivalent: calling a Describe API per resource instead of one
   Describe with a filter, or ignoring built-in paginators.
2. **Missing indexes** — for any query shown in explain() as COLLSCAN on a collection
   over ~1k docs: `schema.index({ userId: 1, createdAt: -1 })` matching the query's
   filter+sort. Verify explain() now shows `IXSCAN` and `totalDocsExamined ≈
   nReturned`. See `database-design` for compound-index ordering rules.
3. **Bundle size** — `npx vite-bundle-visualizer` after `npm run build`. Usual
   offenders: moment/lodash imported whole, an icon library imported unbarreled, a
   chart lib on a page most users never visit. Fix with `React.lazy` route splitting
   and targeted imports. Budget: main chunk < 250KB gzipped.
4. **Caching** — only after the above, because caching a slow query leaves the slow
   query. Cache data that is read often, written rarely, and tolerates staleness.
   Worked example — the portfolio's 1h API cache for GitHub-profile data:
   ```js
   const cache = new Map(); // key -> { data, expires }
   async function cached(key, ttlMs, fetcher) {
     const hit = cache.get(key);
     if (hit && hit.expires > Date.now()) return hit.data;
     const data = await fetcher();
     cache.set(key, { data, expires: Date.now() + ttlMs });
     return data;
   }
   app.get('/api/github', async (req, res) =>
     res.json(await cached('github', 60 * 60 * 1000, fetchGithubStats)));
   ```
   Why 1h works there: the data changes daily, staleness is invisible to visitors,
   and it turns a rate-limited 800ms upstream call into a sub-1ms lookup. The two
   invalidation rules: (a) every entry has a TTL — no "cache forever"; (b) any write
   path that changes the underlying data must delete the key
   (`cache.delete('github')`) or you will serve lies until the TTL expires. If you
   cannot enumerate the write paths, don't cache that data. In-process Maps reset on
   deploy/restart (fine on a single Render instance; not shared across instances).
5. **Pagination** — never return unbounded lists. `Model.find(q).sort({createdAt:-1})
   .skip((page-1)*limit).limit(limit)` with `limit` capped server-side (e.g. ≤ 50);
   for large offsets switch to cursor pagination (`_id: { $lt: lastId }`).

### 4. Re-measure and record

Re-run the exact step-1 measurement. Record before/after in the PR description:

> `/api/projects` p50 780ms → 95ms (n=10 warm requests). Cause: COLLSCAN on
> `projects` (12k docs examined for 20 returned). Fix: compound index
> `{userId:1, createdAt:-1}`. explain() now IXSCAN, 20 docs examined.

If the number didn't move ≥ your stated threshold, revert the change — complexity
without payoff is a net loss — and return to step 2 with the updated profile.

## Definition of done

- [ ] A before number exists, with how it was measured (tool, n runs, warm/cold).
- [ ] The bottleneck was identified from a profile/explain/waterfall, not guessed.
- [ ] The fix chosen is the highest item on the ROI list that applied.
- [ ] After number measured identically; improvement ≥ the threshold stated up front.
- [ ] For any cache added: TTL set, write paths enumerated and invalidating, restart
      behavior noted.
- [ ] For any index added: explain() output pasted showing IXSCAN, and the index
      matches a real query pattern (see `database-design`).
- [ ] Before/after and root cause recorded in the PR (see `git-workflow`).
- [ ] No behavior change — tests still pass (`testing-and-validation`).

## Failure modes

- **Optimizing without a number.** Symptom: PR says "should be faster now".
  Correction: reject in review (`code-review-standards`); measure first, always.
- **Caching the symptom.** Symptom: Redis/memo layer added over a COLLSCAN query;
  fast until the cache misses, plus stale-data bugs. Correction: run explain() first;
  fix indexes/N+1 before any cache.
- **Cache with no invalidation story.** Symptom: user edits data, UI shows the old
  version "sometimes". Correction: TTL on every entry + delete-on-write; if write
  paths can't be enumerated, remove the cache.
- **Trusting one Lighthouse run.** Symptom: "score dropped 12 points" from run
  variance. Correction: median of 3+, same machine, same throttling preset.
- **Measuring dev builds.** Symptom: React "slow" at 3× real cost. Correction:
  measure `vite build && vite preview` output, or the deployed URL — dev mode has
  no minification and extra checks.
- **Blaming code for Render cold starts.** Symptom: first request after idle takes
  30–60s, rest are fine. Correction: that's free-tier spin-down; keepalive ping or a
  paid instance (`observability-and-incidents`), not code changes.
- **Premature memoization.** Symptom: `useMemo`/`useCallback`/`React.memo` sprinkled
  everywhere "for performance", making code harder to read with no measured gain.
  Correction: only memoize what the Performance tab shows re-rendering expensively;
  remove the rest (`refactoring-and-quality`).
- **Micro-optimizing Python around network calls.** Symptom: rewriting list
  comprehensions in a boto3 script where cProfile shows 95% of time in HTTPS calls.
  Correction: batch/filter API calls, use paginators, parallelize independent calls
  with `concurrent.futures` — see `python-engineering`.

## References

None yet — the worked examples above cover the house stacks. For deeper stack
specifics: `database-design` (index design), `react-frontend` (render profiling),
`node-api` (Express middleware patterns), `python-engineering` (profiling and
concurrency), `aws-cloud-ops` (API throttling/backoff). For the measure → hypothesize
→ verify loop in its general form, see `debugging`.
