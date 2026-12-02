---
name: security-baseline
description: >-
  The security floor every project must meet before shipping. Use BEFORE any
  deploy to prod, when adding auth/login/JWT, when handling a leaked or committed secret
  ("I pushed my .env", "my AWS key is on GitHub"), when writing Mongo queries that take
  user input, when configuring CORS ("CORS error" fixes), when npm audit or pip-audit
  reports vulnerabilities, when creating IAM users/keys or S3 buckets, and during any
  code review that touches passwords, tokens, headers, or user input. Also use when the
  user asks "is this secure?", "how do I store the API key?", or "can I just use
  origin: *?". Defensive guidance for the owner's own MERN and Python/AWS projects.
---

# Security Baseline

## Purpose

Defines the minimum security bar every project in this handbook must clear before it
ships or is exposed to the internet. Covers secrets, authentication, input handling,
CORS, dependencies, rate limiting, headers, and the AWS side. Outcome: a project that
passes the Definition of Done checklist here is safe to deploy without a senior
review of its security posture.

## The standard

Professionally done means all of the following are true, and each is checkable:

- **No secret ever appears in git history, client bundles, or logs.** Not "we removed
  it later" — a secret that touched any of those is considered leaked and gets rotated.
- **Every secret is loaded from environment variables**, with a committed `.env.example`
  listing names (never values) and `.env` in `.gitignore` before the first commit.
- **Passwords are hashed with bcrypt (cost ≥ 10) or argon2id.** Never MD5/SHA-anything,
  never reversible encryption, never plaintext.
- **JWTs are signed HS256 or RS256 with the algorithm pinned at verification**, expire
  in ≤ 24h (15m–1h for sensitive apps), and the secret is ≥ 32 random bytes.
- **Every request field that reaches a Mongo query or a shell/eval is validated first**
  — type-checked at minimum, schema-validated (zod/joi/express-validator) preferably.
- **CORS lists exact origins.** `origin: '*'` is only acceptable for a truly public,
  credential-free, read-only API — and you must be able to say why.
- **`npm audit` / `pip-audit` run in CI**, and every high/critical finding is either
  fixed or has a written reason it doesn't apply.
- **AWS: no long-lived access keys where a role works**, any key that must exist is
  rotated ≤ 90 days (see the owner's IAM key-age audit tooling), and no S3 bucket is
  public unless it serves a public website on purpose.

## Workflow

Run this top to bottom before first deploy; re-run the relevant step whenever you touch
that area.

### 1. Secrets discipline

Set up before writing any code that uses a credential:

```bash
printf '.env\n.env.*\n!.env.example\n' >> .gitignore
cp .env .env.example 2>/dev/null || touch .env.example
# then blank out every VALUE in .env.example, keep the KEY names
```

Verify: `git check-ignore .env` prints `.env`. In the code, access secrets only via
`process.env.X` (Node) or `os.environ["X"]` (Python) — grep to confirm no literal keys:

```bash
grep -rEn 'AKIA[0-9A-Z]{16}|sk-ant-|mongodb\+srv://[^<]' --exclude-dir=node_modules . || echo "clean"
```

On Vercel/Render, set the same variables in the dashboard (Render: Environment tab;
Vercel: Project Settings → Environment Variables). Frontend note: any Vite variable
prefixed `VITE_` is **compiled into the public bundle** — never put a secret there.
Secrets belong only on the server (Express/Render) side.

### 2. If a key leaks — rotate FIRST

If a secret was committed, pasted in a public place, or logged: assume it is already
harvested (GitHub-scraping bots find AWS keys in minutes). Order matters:

1. **Rotate/revoke the credential at the provider** (AWS console → IAM → deactivate
   key; Atlas → Database Access → edit password; JWT → change the signing secret,
   which logs everyone out — acceptable). Do this before touching git.
2. **Check for abuse**: AWS → CloudTrail event history filtered by the access key ID;
   Atlas → Activity Feed; look for logins/actions you didn't make.
3. **Then clean git history** (`git filter-repo` or GitHub's secret-scanning removal),
   understanding this is cosmetic — the rotation was the fix. See `git-workflow` for
   history rewriting; see `aws-cloud-ops` for the CloudTrail query.

Why this order: deleting the commit does not un-leak the key; only rotation does.

### 3. Authentication and authorization

Password storage (Express example):

```js
const bcrypt = require('bcrypt');
const hash = await bcrypt.hash(password, 12);        // register
const ok   = await bcrypt.compare(password, user.hash); // login
```

JWT issuance and verification — the three pitfalls to avoid are storage, expiry, and
algorithm confusion:

```js
const jwt = require('jsonwebtoken');
const token = jwt.sign({ sub: user.id }, process.env.JWT_SECRET, { expiresIn: '1h' });
// VERIFY with the algorithm pinned — prevents alg:none / RS256→HS256 confusion attacks
const payload = jwt.verify(token, process.env.JWT_SECRET, { algorithms: ['HS256'] });
```

- **Storage**: prefer an `httpOnly`, `Secure`, `SameSite=Lax` cookie (immune to XSS
  theft). If you must use `localStorage` (common in SPA + separate API setups), accept
  that any XSS steals the token — which raises the stakes on step 4, and argues for
  short expiry.
- **Expiry**: always set `expiresIn`. A token without expiry is a permanent credential.
- **Authorization is separate from authentication**: verifying the JWT proves *who*;
  every route must still check *whether that user may touch this resource*
  (`if (doc.ownerId !== req.user.sub) return res.sendStatus(403)`). Missing this is
  IDOR/Broken Access Control — the #1 real-world web vuln.

Verify: hit a protected route with no token (expect 401), an expired token (401), and
another user's resource ID (403). Automate these — see `testing-and-validation`.

### 4. Input validation and injection

**NoSQL injection**: Mongo operators arrive as JSON. If you pass `req.body` straight
into a query, `{"email": {"$gt": ""}}` matches every user:

```js
// VULNERABLE: User.findOne({ email: req.body.email, password: req.body.password })
// SAFE — force types before querying:
if (typeof req.body.email !== 'string') return res.sendStatus(400);
```

Add `app.use(require('express-mongo-sanitize')())` as a backstop (strips `$`/`.` keys),
but type/schema validation is the real defense. Validate shape with zod or
express-validator at the route boundary, not deep in handlers.

**XSS in React**: JSX escapes text content — `{userInput}` is safe. React does NOT
protect you in three places:
1. `dangerouslySetInnerHTML` — only with sanitized HTML (`dompurify`), never raw input.
2. `href={userInput}` — a value of `javascript:alert(1)` executes; allow only
   `http(s):`/`mailto:` schemes.
3. Anything you interpolate into non-React sinks: raw `document.title = input`,
   server-rendered templates, emails built from form input (the contact-form case —
   escape user text before embedding in HTML email bodies).

### 5. CORS done right

CORS is a browser-enforced allowlist of *which origins may read your API's responses*.
It is not authentication and does not protect non-browser clients. Correct setup:

```js
app.use(require('cors')({
  origin: ['https://yourapp.vercel.app', 'http://localhost:5173'],
  credentials: true,   // only if you use cookies; incompatible with origin: '*'
}));
```

Cargo-cult smells: `origin: '*'` added "to fix a CORS error" on an authenticated API;
reflecting the request's Origin header back unconditionally (equivalent to `*` but
worse, since it works with credentials). If you see a CORS error during development,
the fix is adding your dev origin to the list — not opening the list.

### 6. Dependencies, rate limiting, headers

```bash
npm audit --omit=dev            # Node — prod deps only
pip-audit                       # Python (pip install pip-audit)
```

Evaluating a CVE finding: (a) is the vulnerable function actually reachable from your
code? (b) is it exploitable in your deployment (a ReDoS in a build-only tool is not)?
(c) is a non-breaking fix available (`npm audit fix` without `--force`)? Fix
high/critical; for the rest, record a one-line justification in the PR. Never run
`npm audit fix --force` blind — it installs breaking majors. See `deployment-cicd` to
wire audits into GitHub Actions.

Rate limiting (protects login endpoints from credential stuffing and your free-tier
dynos from abuse):

```js
const rateLimit = require('express-rate-limit');
app.use('/api/auth', rateLimit({ windowMs: 15 * 60 * 1000, max: 20 }));
app.use('/api/contact', rateLimit({ windowMs: 60 * 60 * 1000, max: 5 }));
```

Headers: `app.use(require('helmet')())` before routes. Verify with
`curl -sI https://your-api.onrender.com/api/health | grep -iE 'strict-transport|x-content'`.

### 7. AWS side

Full checklist in `references/aws-security-checklist.md`; the floor is:

- **Least privilege**: policies name specific actions and resources. The audit scripts
  need `ReadOnlyAccess`-shaped policies (e.g. `iam:ListUsers`, `iam:ListAccessKeys`,
  `cloudtrail:LookupEvents`, `ec2:DescribeAddresses`) — never `AdministratorAccess`
  "to make it work".
- **No long-lived keys where a role works**: EC2/Lambda/GitHub Actions all support
  roles (Actions via OIDC). Keys only for local dev, rotated ≤ 90 days — the owner's
  IAM credential-hygiene script flags exactly this; run it against uat and prod.
- **S3**: Block Public Access ON at the account level; per-bucket exceptions only for
  intentional static hosting.

Verify with the account's own tooling plus:
`aws iam get-account-summary` and
`aws s3api get-public-access-block --bucket <name>`.

## Definition of done

- [ ] `git log --all -p | grep -cE 'AKIA[0-9A-Z]{16}'` returns 0; `.env` is gitignored;
      `.env.example` exists with names only.
- [ ] No `VITE_`-prefixed variable contains a secret.
- [ ] Passwords hashed with bcrypt(≥10)/argon2id — grep confirms no `md5`/`sha1`/plain
      comparison on passwords.
- [ ] `jwt.verify` calls pin `algorithms`; tokens have `expiresIn`; storage decision
      (cookie vs localStorage) written down with its tradeoff.
- [ ] Protected routes tested for 401 (no/expired token) and 403 (wrong owner).
- [ ] Every route validates input types/schema; `express-mongo-sanitize` mounted.
- [ ] No `dangerouslySetInnerHTML` without DOMPurify; no unvalidated `href`.
- [ ] CORS origin list is explicit; `credentials: true` only with cookies.
- [ ] `npm audit --omit=dev` / `pip-audit` clean of high/critical, or exceptions
      justified in writing; audits run in CI.
- [ ] Rate limits on auth and contact/mail endpoints; helmet mounted.
- [ ] AWS: no key older than 90 days (run the key-age audit), no unintended public
      S3 bucket, no wildcard `Action: *` policy attached to a user.

## Failure modes

- **"I deleted the commit, so the key is fine."** Symptom: force-pushed history, key
  still active. Correction: rotation is the fix; history cleanup is hygiene. Bots
  archive pushes in near-real-time.
- **Secret in the frontend bundle.** Symptom: API key works, then abuse appears;
  `VITE_OPENWEATHER_KEY` visible in DevTools → Sources. Correction: proxy the call
  through your Express API and keep the key server-side.
- **JWT verified without pinning algorithms.** Symptom: nothing — until someone sends
  an `alg: none` or key-confusion token. Correction: always pass
  `{ algorithms: ['HS256'] }` (or `['RS256']`) to `verify`.
- **Auth checked, ownership not.** Symptom: user A can GET/DELETE user B's document by
  changing the ID in the URL. Correction: compare `req.user.sub` to the document's
  owner field on every resource route.
- **`origin: '*'` to silence a CORS error.** Symptom: it "works", and any site on the
  internet can now read your API from a visitor's browser. Correction: add the one
  missing origin instead.
- **Passing `req.body` into `findOne`.** Symptom: login bypass with `{"$gt": ""}`.
  Correction: type-check strings before querying; sanitize as backstop.
- **`npm audit fix --force` in a panic.** Symptom: audit clean, app broken (major
  version bumps). Correction: fix individually; evaluate reachability first.
- **`AdministratorAccess` for a read-only audit script.** Symptom: works instantly,
  and a leaked key now owns the account. Correction: scope to the List/Describe/Lookup
  actions the script calls — the boto3 calls in the script ARE the required action list.

## References

- `references/owasp-for-house-stacks.md` — OWASP Top 10 (2021) mapped to MERN and
  Python/AWS with a concrete check per item. Read when doing a pre-ship review or a
  security-focused code review (see `code-review-standards`).
- `references/aws-security-checklist.md` — account-level AWS checklist with CLI
  verification commands. Read before touching IAM, S3, or creating any access key;
  pairs with `aws-cloud-ops`.

Related: `observability-and-incidents` (detecting abuse, incident response),
`node-api` and `react-frontend` (framework specifics), `python-engineering` (boto3
patterns), `deployment-cicd` (secrets in CI), `project-bootstrap` (day-zero setup).
