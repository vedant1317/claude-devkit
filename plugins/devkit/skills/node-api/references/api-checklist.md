# API Pre-Merge / Pre-Deploy Checklist

Run top to bottom on every API change. Each item is checkable — if you can't demonstrate it
with a command or a request, it isn't done. Commands assume the server runs on
`localhost:3000`; adjust as needed.

## Contract

- [ ] Every new/changed endpoint returns the house envelope: `{ data }` or
      `{ error: { code, message } }`. Spot-check: `curl -s localhost:3000/api/<route> | head -c 200`.
- [ ] Status codes audited: 201 for creates, 204 for deletes, 400/401/403/404/409 used per
      their meaning, no `200 {success:false}` anywhere:
      `git grep -n "success: false" src/` returns nothing.
- [ ] Breaking response-shape changes either versioned (`/api/v2/...`) or coordinated with
      the frontend deploy (see `deployment-cicd` for ordering the two deploys).

## Validation & security (deeper pass: `security-baseline`)

- [ ] Empty body → 400 with field details on every mutating endpoint:
      `curl -s -X POST localhost:3000/api/<route> -H 'content-type: application/json' -d '{}'`.
- [ ] Oversized body rejected: `express.json({ limit })` present in app.js.
- [ ] Object-injection rejected where strings expected:
      `-d '{"email": {"$gt": ""}}'` → 400, not 500 or (worse) 200.
- [ ] No secrets in code: `git grep -nE "(api[_-]?key|secret|password|token) *[:=] *['\"][A-Za-z0-9]{8,}" -- src/` is empty.
- [ ] `.env` gitignored; `.env.example` updated with any NEW variable names (blank values).
- [ ] helmet applied; response headers include `x-content-type-options: nosniff`
      (`curl -sI localhost:3000/api/health | grep -i x-content`).

## Errors

- [ ] Async route throwing → JSON error envelope, not a hung request (test with a temporary
      throw, then remove it).
- [ ] `NODE_ENV=production npm start` locally: forced 500 shows generic message, no stack in
      the body; full stack appears in stdout.
- [ ] Error middleware is the last `app.use` in app.js (read the file; order regressions are
      the most common review miss).

## Auth (skip for fully public APIs)

- [ ] Protected route, no token → 401 `NO_TOKEN`.
- [ ] Expired token → 401 `TOKEN_EXPIRED` (generate one with `expiresIn: "1s"`, wait, send).
- [ ] Wrong-role access → 403, not 404 or 500.
- [ ] Login/refresh routes NOT behind `requireAuth`; contact/auth routes behind the strict
      rate limiter.
- [ ] No password/hash in any response: create a user, fetch it, inspect the JSON.

## Operations

- [ ] Env validation: `MONGODB_URI= npm start` (or unset any required var) exits non-zero
      naming the variable.
- [ ] `/api/health` returns 200 in <100ms with no DB dependency.
- [ ] SIGTERM drain: start server, `kill -TERM <pid>`, confirm clean "shutting down" log and
      exit code 0 (`echo $?` after `wait`).
- [ ] `trust proxy` set if deploying behind Render/Vercel (rate limiting correctness).
- [ ] New env vars added to the Render dashboard BEFORE the deploy that needs them
      (see `deployment-cicd` — deploys read env at boot).

## Quality gates (other skills own the depth)

- [ ] Tests pass and new logic is covered — `testing-and-validation`.
- [ ] Lint clean; PR follows `code-review-standards`; commits per `git-workflow`.
- [ ] New indexes or schema changes reviewed against `database-design` (query-driven indexes,
      additive-first migrations).
- [ ] If latency-sensitive, a before/after timing noted in the PR — `performance-optimization`.
