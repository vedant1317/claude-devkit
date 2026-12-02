# Debugging Playbooks — Per-Symptom Recipes

Open the playbook whose title matches your symptom. Each follows the same shape: what the
symptom usually means, the evidence to collect first, the ranked causes, and the verification
that you actually fixed it. The main `debugging` workflow (reproduce → read → bisect →
one hypothesis) still governs; these are accelerants, not substitutes.

**Contents:** 1. HTTP 500s · 2. CORS failures · 3. React hydration & blank pages ·
4. Memory leaks · 5. Hanging processes · 6. Env-var drift

---

## 1. HTTP 500s

**Meaning:** an unhandled exception server-side. The browser/client can only tell you *that*
it happened; the cause is always in the server's log.

**Evidence first:**
```bash
# Reproduce from curl so the frontend is out of the loop
curl -si -X POST https://api.example.com/api/expenses \
  -H "Content-Type: application/json" -d '{"amount": 1}'
# Then read the SERVER log at that timestamp (Render: Dashboard > service > Logs;
# local: the terminal running the API). Find the stack trace, read the FIRST frame in your code.
```

**Ranked causes (house Express stack):**
1. Database unreachable or misconfigured — `MongoServerSelectionError`, timeouts. Check
   `MONGODB_URI` (env drift, playbook 6) and Atlas network access list.
2. `req.body` undefined/wrong shape — missing `express.json()` middleware, or client sent
   no `Content-Type: application/json`. Log `req.headers["content-type"]` and `req.body`.
3. Async handler throwing with no error middleware — Express 4 (still common as of
   mid-2026) does NOT catch rejected promises in handlers; the request may also just hang.
   Wrap async routes or add an error middleware `(err, req, res, next)` — see `node-api`.
4. Undefined nested property on a DB result — the record didn't match the shape your code
   assumed (schema drifted; see `database-design` migrations).

**Fixed when:** the curl reproduction returns the correct 2xx/4xx AND the server log shows
no stack trace. A 500 that became a 400 with a clear message is often the *correct* fix —
bad input should be a 400, not a crash.

---

## 2. CORS failures

**Meaning:** the browser blocked a cross-origin response. Two very different cases hide
under the same console message — distinguish them FIRST.

**Evidence first:** DevTools → Network tab → click the failing request.
- Status 500/404/network error → **not really CORS.** Error responses often lack CORS
  headers, so the browser reports CORS while the real bug is the failure itself. Go to
  playbook 1. This misdirection wastes more hours than real CORS bugs do.
- Status 200 (or a failing `OPTIONS` preflight) but console still blocks → real CORS.

```bash
# Test CORS headers directly, outside the browser:
curl -si -H "Origin: https://myapp.vercel.app" https://api.onrender.com/api/health | grep -i access-control
# Preflight (what the browser sends before non-simple requests):
curl -si -X OPTIONS -H "Origin: https://myapp.vercel.app" \
  -H "Access-Control-Request-Method: POST" \
  -H "Access-Control-Request-Headers: content-type" https://api.onrender.com/api/expenses
```

**Ranked causes (house Vercel + Render stack):**
1. The deployed frontend origin isn't in the API's allowed list — `CORS_ORIGINS` on Render
   still says `http://localhost:5173`, or lists the prod domain but you're on a Vercel
   *preview* URL (each preview gets a unique origin).
2. Origin string mismatch: trailing slash, `http` vs `https`, `www.` — origins must match
   exactly.
3. Preflight not handled — the `OPTIONS` request 404s because a proxy/route intercepts it.
4. Credentialed requests with wildcard — `Access-Control-Allow-Origin: *` is invalid with
   `credentials: "include"`; you must echo the specific origin and set
   `Access-Control-Allow-Credentials: true`.

**Fixed when:** the curl above returns `access-control-allow-origin` matching your origin,
AND the browser flow works from the deployed frontend (not just localhost).

---

## 3. React hydration errors & blank pages

**Meaning:** blank page = an exception before first render, or a build/deploy problem.
Hydration mismatch = server-rendered (or prerendered) HTML disagreed with the client render.
House Vite SPAs don't SSR, so with Vercel + Vite, blank pages are the common case; hydration
errors appear if the project uses SSR/prerendering (Next.js or vite-ssr variants).

**Evidence first:** DevTools Console (the first red error), then Network tab (did
`index-*.js` load, or 404?), then `view-source:` (is the HTML shell there at all?).

**Ranked causes — blank page on Vercel, works locally:**
1. Runtime env var missing in the deployed build — `VITE_*` vars are baked at build time;
   if unset in Vercel's dashboard, `import.meta.env.VITE_API_URL` is `undefined` in prod
   only. Reproduce locally: `npm run build && npm run preview` (dev mode hides build-time
   issues). See playbook 6.
2. SPA routing without a rewrite — deep links 404 because the host looks for
   `/expenses/index.html`. Vercel: ensure a rewrite of all routes to `/` (checked-in
   `vercel.json`).
3. A top-level exception in a component — one throwing component blanks the whole tree
   without an error boundary. The console names it; add error boundaries per `react-frontend`.
4. Crawler/preview shows nothing meaningful — not a bug; client-only SPAs render after JS.
   If SEO matters, that's a stack decision (see `project-bootstrap` references).

**Ranked causes — genuine hydration mismatch (SSR stacks):** non-deterministic render values
(`Date.now()`, `Math.random()`, locale-formatted dates), browser-only globals during SSR
(`window`, `localStorage`), invalid HTML nesting (`<div>` inside `<p>`), and browser
extensions mutating the DOM (test in a private window before trusting the report).

**Fixed when:** the deployed URL renders for a fresh private-window visit, deep links load
directly, and the console shows zero errors on load.

---

## 4. Memory leaks

**Meaning:** memory grows without bound under steady load. Symptom in the house stacks:
Render instance restarts/OOMs after hours; Python pipeline killed by the OS on big inputs.

**Evidence first — prove growth before hunting:**
```bash
# Node: log heap every 30s under steady synthetic load
node -e 'setInterval(() => console.log((process.memoryUsage().heapUsed/1e6).toFixed(1), "MB"), 30000)'
# In-app equivalent: log process.memoryUsage() from a setInterval in index.js (as a [dbg] probe).
# Python:
/usr/bin/time -l python -m my_tool --env uat 2>&1 | grep "maximum resident"   # macOS
/usr/bin/time -v python -m my_tool --env uat 2>&1 | grep "Maximum resident"   # Linux
```
Sawtooth (grows, GC drops it) = normal. Staircase that never descends = leak.

**Ranked causes:**
1. **Node/Express:** module-level caches/arrays that only grow (a `Map` keyed by user/request
   with no eviction); listeners registered per-request on a shared emitter
   (`MaxListenersExceededWarning` in logs is a smoking gun); unbounded in-memory sessions.
2. **React:** subscriptions/intervals in `useEffect` without a cleanup return — leaks per
   mount; visible by navigating back and forth 20 times with the Memory tab open.
3. **Python pipeline:** accumulating all records in a list when the flow could stream;
   `output/raw` files read fully then retained. Fix shape: generators end-to-end, write
   summaries incrementally (`python-engineering`).
4. A dependency (rare) — prove with heap snapshots: Chrome DevTools > Memory (attach to Node
   via `node --inspect`), take snapshot → apply load → snapshot, "Comparison" view; the
   growing constructor names the owner.

**Fixed when:** the same synthetic load that showed the staircase now shows a plateau over
at least 3x the interval that previously showed growth. See `performance-optimization` for
load-generation recipes.

---

## 5. Hanging processes

**Meaning:** no crash, no result — a request that never responds, a script that never exits,
a test runner stuck. Hangs are the bug class where instrumentation matters most: something is
waiting; find out *what*.

**Evidence first — find where it's stuck:**
```bash
# Python: dump the stack of a stuck process
pip install py-spy && py-spy dump --pid <PID>
# Node: SIGQUIT-style inspection — start with an open inspector
kill -USR1 <PID>   # then chrome://inspect > pause; or run with node --inspect from the start
# Either: what is it waiting on at the OS level?
lsof -p <PID> | tail -20      # open sockets/files
```

**Ranked causes:**
1. **Express request hangs:** a code path that never calls `res.send/json/end` (an `if`
   branch with no response; an async handler that threw before responding in Express 4 —
   see playbook 1 cause 3); or an upstream call (Mongo, external API) with **no timeout** —
   the default for many clients is to wait forever. Every external call gets a timeout:
   `fetch(url, { signal: AbortSignal.timeout(10000) })`; Mongoose
   `serverSelectionTimeoutMS`; requests `requests.get(url, timeout=10)`.
2. **Script never exits (Node):** an open handle — a live DB connection, server, or
   interval. `mongoose.disconnect()` at pipeline end; find leftovers with
   `node --trace-exit` or `why-is-node-running` (dev dependency, as of mid-2026).
3. **Deadlock/serialization:** two operations each waiting for the other (transaction lock +
   second query on the same doc; awaiting a promise that resolves inside the same blocked
   handler).
4. **Boto3/pagination stall:** an audit script "hangs" that is actually iterating 200k
   CloudTrail events without output. Not a hang — missing progress logging. Print a counter
   every N pages before concluding deadlock.

**Fixed when:** the operation completes or fails *fast with an error* under the previous
trigger. A hang converted into a clear timeout error is a successful fix — silence is the
enemy, not the error.

---

## 6. Env-var drift

**Meaning:** configuration differs between where it works and where it doesn't. This is the
root cause behind a large share of "works locally, fails in prod" — check it *early*, it's
cheap to rule out.

**Evidence first — diff the environments:**
```bash
# 1. What the code READS (the source of truth for what must exist):
grep -rhoE "process\.env\.[A-Z_]+" --include="*.js" . | grep -v node_modules | sort -u
grep -rhoE "os\.(environ\[|getenv\()[\"'][A-Z_]+" --include="*.py" . | sort -u
# 2. What each environment HAS:
#    local: cat .env      Render: Dashboard > Environment      Vercel: Settings > Environment Variables
#    GitHub Actions: the workflow's env: blocks and repo Settings > Secrets
# 3. Diff (1) against each environment's list, name by name.
```

**Ranked causes:**
1. Variable set locally, never added to Render/Vercel/Actions — the classic. Especially
   after adding a new var mid-project.
2. **Set but stale** — points at the old cluster/URL/key. Compare values (lengths and
   prefixes, don't paste secrets into chat/logs): `echo -n "$MONGODB_URI" | wc -c` locally
   vs. checking the first characters in the dashboard.
3. Vercel env **scope** — a var set for Production but not Preview (or vice versa); preview
   deploys then differ from prod. Set all applicable scopes deliberately.
4. `VITE_*` build-time baking — changing the var in Vercel does nothing until the next
   **build**; redeploy without cache to pick it up.
5. Loading-order surprises: `dotenv` not loaded before first read (`import "dotenv/config"`
   must be the first import); a shell-exported var silently overriding `.env`.

**Prevention (part of the fix, per `debugging` DoD):** every var the code reads is in
`.env.example` the same PR that introduces it; the deploy checklist in `deployment-cicd`
includes "diff .env.example against the dashboard"; a `/api/health` endpoint that reports
which config groups are present (`db: up`) so drift is visible in one request.

**Fixed when:** the read-list from step 1 is a subset of every environment's set-list, and
the failing environment now passes the original reproduction.
