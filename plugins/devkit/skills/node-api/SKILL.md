---
name: node-api
description: "Node and Express APIs: endpoints and routes, middleware, auth and JWT, input validation, CORS, 500s and crashes, backend setup, backend PR review."
---

# Node/Express API Engineering

## Purpose

This skill produces Express APIs that fail loudly at boot, validate at the boundary, handle
errors in exactly one place, and never leak internals to clients. Follow it for any new
endpoint, middleware change, or auth work; the result is an API a mid-level engineer can
extend without breaking its guarantees.

## The standard

- **Env is validated at boot.** The process refuses to start with a clear message if a
  required variable is missing. Discovering a missing `JWT_SECRET` at first login is
  unprofessional; discovering it in the deploy logs at boot is the standard.
- **Validation happens at the boundary, once.** Every route that accepts input (body, query,
  params) validates it before any handler logic runs, and returns 400 with field-level
  messages. Handlers may assume validated data.
- **Errors are handled in one place.** One central error middleware formats every error.
  Route handlers `throw` or `next(err)`; they never build their own 500 responses.
  Stack traces appear in server logs, never in responses when `NODE_ENV=production`.
- **Every response uses the same envelope**:
  `{ "data": ... }` on success, `{ "error": { "code": "STRING_CODE", "message": "..." } }`
  on failure. No endpoint invents its own shape.
- **Status codes mean what HTTP says they mean**: 200 read/update, 201 created, 204 deleted,
  400 invalid input, 401 not authenticated, 403 authenticated but not allowed, 404 not found,
  409 conflict (duplicate), 429 rate limited, 500 our bug. Never 200 with `{ success: false }`.
- **Auth middleware runs before the handler and after rate limiting.** Order is load-bearing
  (see step 5).
- **Layers stay separated**: routes (URL → controller wiring), controllers (HTTP in/out),
  services (business logic, no `req`/`res`), models (schemas). A service must be callable
  from a test without an HTTP request (see `testing-and-validation`).
- **The process shuts down gracefully**: on SIGTERM, stop accepting connections, finish
  in-flight requests, close the DB pool, exit 0. Render sends SIGTERM on every deploy —
  without this, deploys drop live requests.

## Workflow

### 1. Lay out (or respect) the structure

When creating the API or adding a module, read [`references/layout.md`](references/layout.md).

### 2. Validate env at boot

When adding an env var or changing boot config, read [`references/env-validation.md`](references/env-validation.md).

### 3. Validate every input at the boundary

When a route takes input (body, params, query or headers), read [`references/input-validation.md`](references/input-validation.md).

### 4. Handle errors once

When adding error handling or a route that can fail, read [`references/error-handling.md`](references/error-handling.md).

### 5. Auth: JWT issue, verify, refresh — and middleware order

When touching login, JWT, sessions or auth middleware, read [`references/auth.md`](references/auth.md).

### 6. CORS, rate limiting, and the third-party-proxy pattern

- **CORS:** allow only your real origins from env
  (`CORS_ORIGIN=https://yoursite.vercel.app,http://localhost:5173`). `origin: "*"` is only
  acceptable for a fully public read-only API, and never with `credentials: true` (browsers
  reject that combination anyway).
- **Rate limiting:** `express-rate-limit`; general `/api` limiter (e.g. 100 req/15 min/IP)
  plus a strict one on auth and contact-form routes (e.g. 5/15 min) — those are the abuse
  magnets. On Render (behind a proxy) set `app.set("trust proxy", 1)` or every client shares
  one IP and one bucket.
- **Proxy/cache pattern** (portfolio: GitHub/LeetCode/Letterboxd): the API calls upstream with
  server-side keys, caches in memory with a TTL (1h house default), and serves the cache.
  On upstream failure, serve stale data if present rather than erroring — a dead LeetCode API
  must not blank the portfolio. Full worked code in `references/express-skeleton.md` §7.

### 7. Graceful shutdown + health check

When adding graceful shutdown or a health check, read [`references/shutdown-health.md`](references/shutdown-health.md).

### 8. Before you ship

Run `references/api-checklist.md` top to bottom, then `testing-and-validation` for the test
suite, `security-baseline` for the security pass, and `deployment-cicd` to deploy.

## Definition of done

- [ ] Server exits at boot, naming the variable, when any required env var is unset.
- [ ] Every new/changed route has a zod schema; handlers read `req.validated` only.
- [ ] `{}` POSTed to each new endpoint returns 400 with field-level `details`.
- [ ] All async handlers wrapped in `asyncHandler`; a thrown error inside one returns the
      envelope, not a hung request or crash.
- [ ] With `NODE_ENV=production`, no response contains a stack trace or internal message.
- [ ] Every response matches the `{ data }` / `{ error: { code, message } }` envelope.
- [ ] Protected routes return 401 without a token; role-restricted return 403 with the wrong role.
- [ ] `git grep -nE "(api[_-]?key|secret|password) *[:=] *['\"][^'\"]+"` finds no hardcoded secrets.
- [ ] SIGTERM test passes (step 7 verification).
- [ ] `references/api-checklist.md` completed.

## Failure modes

- **Symptom:** request hangs forever, no response, nothing in logs. **Cause:** async handler
  rejected on Express 4 without `asyncHandler`/`next(err)`. **Fix:** wrap it (step 4).
- **Symptom:** browser "blocked by CORS policy", but curl works. **Cause:** CORS middleware
  after routes, origin list missing the deployed frontend URL (or it has a trailing slash —
  origins never do), or preflight OPTIONS blocked by auth. **Fix:** step 5 ordering; compare
  the browser's `Origin` header to `CORS_ORIGIN` character by character.
- **Symptom:** every user gets 429 immediately in prod, fine locally. **Cause:** behind
  Render's proxy all traffic appears as one IP; `trust proxy` unset. **Fix:** step 6.
- **Symptom:** stack traces in production responses. **Cause:** ad-hoc `res.status(500).send(err)`
  in a handler, bypassing the central middleware. **Fix:** delete it; `next(err)`.
- **Symptom:** `jwt.verify` fine locally, `invalid signature` in prod. **Cause:** different
  `JWT_SECRET` per environment (or trailing whitespace/newline in the platform env var UI).
  **Fix:** re-set the var carefully; this is why env validation logs which vars exist.
- **Symptom:** login works, every later request 401. **Cause:** client not sending
  `Authorization: Bearer <token>`, or auth middleware mounted on the login route too.
  **Fix:** check the actual header in the request log; keep `/api/auth` public (step 5).
- **Symptom:** contact form spammed hundreds of times. **Cause:** no strict limiter on the
  route. **Fix:** step 6 strict limiter + validation caps on message length.
- **Symptom:** deploys drop user requests. **Cause:** no SIGTERM handler; Render kills the
  process mid-request. **Fix:** step 7.
- **Symptom:** works locally, instant crash on Render: `MODULE_NOT_FOUND`. **Cause:**
  case-sensitive import path, or a dependency in `devDependencies` that prod install prunes.
  **Fix:** match file case exactly; move runtime deps to `dependencies`.

## References

- `references/express-skeleton.md` — the complete annotated starter (every file from the
  step-1 tree, ready to copy). Open when creating a new API or when unsure what any layer
  should contain.
- `references/api-checklist.md` — pre-merge/pre-deploy checklist. Run it on every API change.

Related skills: `react-frontend` (the consuming client), `database-design` (models, indexes,
connections), `deployment-cicd` (Render, env vars, keepalive), `security-baseline` (secrets,
injection, headers), `testing-and-validation` (service/route tests), `debugging` (systematic
diagnosis), `observability-and-incidents` (logging and alerts beyond this skill's console.error).
