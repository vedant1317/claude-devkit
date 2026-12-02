---
name: node-api
description: Build and modify Express/Node APIs to production standard — project layout,
  request validation, central error handling, JWT auth, response envelopes, CORS, rate
  limiting, graceful shutdown, and env validation at boot. Use this skill whenever you are
  creating an API endpoint or route, adding middleware, touching authentication, proxying or
  caching a third-party API, or when the user says "add an endpoint", "the API returns 500",
  "CORS error", "unauthorized / token expired", "validate this input", "the server crashed",
  or "set up the backend". Load it before reviewing any backend PR and before deploying an
  API (then see deployment-cicd). Applies to the portfolio API (Express proxy/cache for
  GitHub/LeetCode/Letterboxd + MongoDB contact form on Render) and the client-site API
  (Express + MongoDB + JWT), and generalizes to any Node HTTP service.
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

```
src/
├── server.js            # boot only: validate env, connect DB, listen, shutdown hooks
├── app.js               # express app: middleware + routes (importable by tests w/o listening)
├── config/env.js        # env validation — the only file that reads process.env
├── routes/              # projects.routes.js: router wiring + per-route validation
├── controllers/         # projects.controller.js: req/res handling, calls services
├── services/            # projects.service.js: logic; no Express imports allowed
├── models/              # project.model.js: Mongoose schemas (see database-design)
└── middleware/          # errorHandler.js, auth.js, validate.js, rateLimit.js
```

Why the split: controllers are thin adapters, so business logic in services is testable
without HTTP and reusable from scripts/cron. `app.js` vs `server.js` split lets tests import
the app without opening a port. The full annotated skeleton with every file's contents is in
`references/express-skeleton.md` — copy it for new services (`project-bootstrap` covers the
rest of a new repo).

**Verify:** `grep -rl "req\." src/services/` returns nothing.

### 2. Validate env at boot

`src/config/env.js` — the only place `process.env` is read:

```js
const required = ["PORT", "MONGODB_URI", "JWT_SECRET", "CORS_ORIGIN"];
const missing = required.filter((k) => !process.env[k]);
if (missing.length) {
  console.error(`FATAL: missing env vars: ${missing.join(", ")}`);
  process.exit(1);
}
export const env = {
  port: Number(process.env.PORT),
  mongoUri: process.env.MONGODB_URI,
  jwtSecret: process.env.JWT_SECRET,
  corsOrigin: process.env.CORS_ORIGIN.split(","),
  isProd: process.env.NODE_ENV === "production",
};
```

(With zod already installed, prefer a `z.object(...).parse(process.env)` schema — same idea,
better messages.) **Verify:** unset a required var, start the server, confirm it exits
immediately with the variable named.

### 3. Validate every input at the boundary

Use zod (house choice; express-validator is the acceptable alternative — pick one per repo,
never mix). One reusable middleware:

```js
// middleware/validate.js
export const validate = (schema) => (req, res, next) => {
  const result = schema.safeParse({ body: req.body, query: req.query, params: req.params });
  if (!result.success) {
    return res.status(400).json({
      error: {
        code: "VALIDATION_ERROR",
        message: "Invalid request",
        details: result.error.issues.map((i) => ({
          field: i.path.join("."), message: i.message,
        })),
      },
    });
  }
  req.validated = result.data;   // handlers read this, never req.body directly
  next();
};
```

Per-route schema, applied in the route file:

```js
const createContactSchema = z.object({
  body: z.object({
    name: z.string().trim().min(1).max(100),
    email: z.string().email(),
    message: z.string().trim().min(1).max(5000),
  }),
  query: z.object({}).passthrough(),
  params: z.object({}),
});
router.post("/", validate(createContactSchema), contactController.create);
```

Why boundary validation: everything past the middleware can trust its inputs — no defensive
re-checking in services, and no NoSQL injection via `{"$gt": ""}` objects where strings were
expected (zod's `z.string()` rejects objects; see `security-baseline`).

**Verify:** `curl -X POST localhost:3000/api/contact -H 'content-type: application/json' -d '{}'`
returns 400 with a `details` array naming each missing field.

### 4. Handle errors once

Three pieces (full code in `references/express-skeleton.md`):

1. **`AppError`** — operational errors carry a status and code:
   `throw new AppError(404, "NOT_FOUND", "Project not found")`.
2. **Async wrapper** — Express 4 does not catch rejected promises (Express 5 does, but the
   wrapper is harmless there and the house repos may be on either as of 2026 — check
   `package.json`):
   ```js
   export const asyncHandler = (fn) => (req, res, next) =>
     Promise.resolve(fn(req, res, next)).catch(next);
   ```
   Every async controller is wrapped: `router.get("/", asyncHandler(ctrl.list))`.
3. **Central error middleware** — registered LAST, after all routes:
   ```js
   export function errorHandler(err, req, res, next) {
     const status = err.status ?? 500;
     if (status >= 500) console.error(err);          // full stack to server logs only
     res.status(status).json({
       error: {
         code: err.code ?? "INTERNAL_ERROR",
         message: status >= 500 && env.isProd
           ? "Something went wrong"                   // never leak internals in prod
           : err.message,
       },
     });
   }
   ```

**Verify:** add a temporary route that throws inside an async function; with
`NODE_ENV=production` the response is the generic envelope with no stack, and the stack IS in
the server log. Remove the route after.

### 5. Auth: JWT issue, verify, refresh — and middleware order

- **Issue** on login after `bcrypt.compare`: short-lived access token
  (`jwt.sign({ sub: user.id }, env.jwtSecret, { expiresIn: "15m" })`) plus a long-lived
  refresh token (7d), refresh token stored server-side (DB) so it can be revoked.
- **Verify** middleware reads `Authorization: Bearer <token>`, runs `jwt.verify`, attaches
  `req.user = { id: payload.sub }`, and returns 401 with code `TOKEN_EXPIRED` vs
  `TOKEN_INVALID` — clients need to distinguish "refresh now" from "log in again".
- **Refresh** endpoint: validate the refresh token against the DB, rotate it (delete old,
  issue new pair). Rotation limits the blast radius of a stolen refresh token.
- Passwords: `bcrypt` with cost 10–12, never log them, never return them
  (`select: false` on the schema field — see `database-design`).
- JWT payloads are readable by anyone (base64, not encryption) — put ids and roles in them,
  never secrets or PII.

**Middleware order in `app.js` — this exact order, each line has a reason:**

```js
app.use(helmet());                    // 1. security headers on everything, even errors
app.use(cors({ origin: env.corsOrigin }));   // 2. CORS before routes or preflights fail
app.use(express.json({ limit: "100kb" }));   // 3. body parsing, capped
app.use("/api", apiLimiter);          // 4. rate limit BEFORE auth: don't burn CPU
                                      //    verifying tokens for a flood
app.get("/api/health", healthCheck);  // 5. health check: no auth, no rate limit above it
app.use("/api/auth", authRoutes);     // 6. public routes
app.use("/api/projects", requireAuth, projectRoutes); // 7. protected routes
app.use(notFound);                    // 8. 404 for unmatched routes
app.use(errorHandler);                // 9. LAST — catches everything above
```

**Verify:** protected route without token → 401; with expired token → 401 `TOKEN_EXPIRED`;
with valid token → 200. `errorHandler` moved above the routes silently swallows nothing —
test by re-running the step 4 verification.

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

```js
const server = app.listen(env.port);
async function shutdown(signal) {
  console.log(`${signal} received: closing`);
  server.close(async () => {           // stop new conns, finish in-flight
    await mongoose.connection.close();
    process.exit(0);
  });
  setTimeout(() => process.exit(1), 10_000).unref();  // force-exit backstop
}
process.on("SIGTERM", () => shutdown("SIGTERM"));
process.on("SIGINT", () => shutdown("SIGINT"));
```

Health check returns fast and cheap: `res.json({ data: { status: "ok", uptime: process.uptime() } })`.
It is the target of Render health checks and the GitHub Actions keepalive ping
(see `deployment-cicd`) — keep it free of DB queries so a slow DB doesn't mark the whole
service dead.

**Verify:** start locally, send a request, `kill -TERM <pid>` mid-flight — the in-flight
request completes, then the process exits 0.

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
