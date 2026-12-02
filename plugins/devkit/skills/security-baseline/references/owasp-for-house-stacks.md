# OWASP Top 10 (2021) for the House Stacks

Each item: what it means, where it bites in MERN and Python/AWS, and a concrete check
you can run. Use during pre-ship review or a security pass in `code-review-standards`.
The 2021 list is the current stable edition as of mid-2026.

## A01 — Broken Access Control

The most common real vuln. Authentication says who you are; access control says what
you may touch. Missing ownership checks = IDOR.

- **MERN**: every route that takes a resource ID must verify the requester owns it or
  has a role that permits it. Middleware that only runs `jwt.verify` is NOT access
  control.
- **Python/AWS**: IAM policies scoped to resources (`Resource: arn:...:table/prod-*`),
  not `Resource: "*"`. S3 bucket policies reviewed for `Principal: "*"`.

**Check**: log in as user A, request user B's resource by ID → expect 403/404.
```bash
curl -s -o /dev/null -w "%{http_code}\n" -H "Authorization: Bearer $TOKEN_A" \
  https://api.example.com/api/notes/$NOTE_ID_OF_B     # want 403 or 404, not 200
```

## A02 — Cryptographic Failures

- **MERN**: bcrypt cost ≥ 10 / argon2id for passwords; JWT secret ≥ 32 random bytes
  (`openssl rand -base64 32`); HTTPS enforced (Render/Vercel do this; verify no
  `http://` API URLs in the frontend).
- **Python/AWS**: S3 default encryption on (SSE-S3 is on by default since Jan 2023);
  never write plaintext credentials to files the script leaves behind.

**Check**: `grep -rn "createHash\|md5\|sha1" --include="*.js" src/` on anything
password-related → must be empty.

## A03 — Injection

- **MERN, NoSQL injection**: operators in JSON bodies (`{"$gt":""}`, `{"$where":...}`).
  Type-check every field used in a query; mount `express-mongo-sanitize`. Never use
  `$where` with interpolated strings.
- **MERN, XSS**: React escapes `{text}`. The unsafe sinks: `dangerouslySetInnerHTML`
  (require DOMPurify), `href`/`src` from user input (allowlist `https?:`/`mailto:`),
  and HTML emails built from contact-form input (escape `<`, `>`, `&` before embedding).
- **Python**: never `subprocess.run(cmd, shell=True)` with any external string; never
  f-string values into SQL — use parameterized queries. boto3 is API-based, so
  injection risk is mostly in what you do with the data afterwards (e.g. writing
  attacker-controlled tag values into shell commands or HTML reports).

**Check** (NoSQL): `curl -X POST .../login -H 'Content-Type: application/json' -d
'{"email":{"$gt":""},"password":{"$gt":""}}'` → expect 400, not a token.

## A04 — Insecure Design

Design-time controls that no code fix retrofits: rate limits on auth flows, account
enumeration (login and password-reset return the same message for unknown vs wrong
password), contact forms that can't be turned into spam relays (rate limit + no
user-controlled recipient).

**Check**: password-reset for a nonexistent email returns the same response body and
timing shape as for a real one.

## A05 — Security Misconfiguration

- **MERN**: helmet mounted; `x-powered-by` absent; stack traces never sent to clients
  in prod (`app.use((err,req,res,next)=>{ log(err); res.sendStatus(500) })`); CORS
  explicit origins; Mongo Atlas network access NOT `0.0.0.0/0` unless the API host
  (Render) has no static IP — if it must be open, compensate with a strong DB password
  and DB-user scoped to one database.
- **AWS**: Block Public Access on; default security groups closed; CloudTrail enabled
  in every region you use (the owner's CloudTrail pipeline assumes this).

**Check**: `curl -sI https://api.example.com | grep -i x-powered-by` → empty.

## A06 — Vulnerable and Outdated Components

`npm audit --omit=dev` and `pip-audit` in CI. Evaluate CVEs by reachability and
deployability (see SKILL.md §6). Pin Python deps in `requirements.txt`; commit
`package-lock.json`.

**Check**: CI has a job that fails on high/critical audit findings.

## A07 — Identification and Authentication Failures

JWT expiry set; algorithms pinned at verify; logout strategy decided (short expiry, or
a token denylist if you need instant revocation); login rate-limited; bcrypt cost high
enough that a hash takes ~100ms (`time node -e "require('bcrypt').hashSync('x',12)"`).

**Check**: decode a live token at the CLI —
`node -e "console.log(JSON.parse(Buffer.from(process.argv[1].split('.')[1],'base64url')))" "$TOKEN"`
→ must contain `exp`.

## A08 — Software and Data Integrity Failures

Lockfiles committed; CI uses `npm ci` (not `npm install`); GitHub Actions pinned to
major versions at minimum (`actions/checkout@v4`), full SHAs for third-party actions;
no `curl | bash` installers in Dockerfiles or CI.

**Check**: `grep -rn "uses:" .github/workflows/ | grep -v "@"` → empty.

## A09 — Security Logging and Monitoring Failures

Log auth events (login success/failure with user ID — never the password), 4xx/5xx
rates, and admin actions. Never log tokens, passwords, or full request bodies of auth
routes. On AWS this is CloudTrail — which the owner's pipeline already ingests.
Details in `observability-and-incidents`.

**Check**: grep your logger calls for `req.body` on `/auth` routes → empty.

## A10 — Server-Side Request Forgery (SSRF)

Any endpoint that fetches a user-supplied URL (link previews, webhooks, "import from
URL") can be pointed at internal targets — on cloud hosts, at metadata services. If
you must fetch user URLs: allowlist schemes (`https:` only), resolve and reject
private/link-local IP ranges (10/8, 172.16/12, 192.168/16, 169.254/16), disable
redirects or re-validate after each one.

**Check**: submit `http://169.254.169.254/latest/meta-data/` to the feature → expect
rejection before any request is made.
