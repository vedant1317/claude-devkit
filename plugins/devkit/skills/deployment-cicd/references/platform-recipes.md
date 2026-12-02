# Platform Recipes — Vercel, Render, Atlas, GitHub Actions, DNS

Step-by-step setup for the house platforms. Written as of early 2026 — dashboard
labels drift, so each recipe states the *goal* alongside the clicks; when the UI
disagrees with the clicks, pursue the goal.

## Contents
1. [Vercel — frontend](#1-vercel)
2. [Render — Node API](#2-render)
3. [MongoDB Atlas](#3-mongodb-atlas)
4. [GitHub Actions recipes](#4-github-actions)
5. [Domains & DNS](#5-domains--dns)
6. [Symptom table: works locally, broken deployed](#6-symptom-table)

## 1. Vercel

Goal: the Vite client builds on every push; PRs get preview URLs; SPA routes and `/api`
proxying work.

1. `npm i -g vercel && vercel login`, then from the client directory: `vercel` (link
   project) → `vercel --prod` once to confirm, thereafter deploy via git pushes
   (connect the GitHub repo in the dashboard: Project → Settings → Git).
2. If the client lives in a subdirectory (`client/`), set **Root Directory** to
   `client` in Project Settings — the most-missed step in monorepos.
3. Build settings: framework "Vite" is auto-detected (`vite build`, output `dist`).
4. `vercel.json` in the client root:
   ```json
   {
     "rewrites": [
       { "source": "/api/:path*", "destination": "https://<api>.onrender.com/api/:path*" },
       { "source": "/:path*",     "destination": "/index.html" }
     ]
   }
   ```
   Order matters: `/api` proxy before the SPA fallback, or API calls return index.html
   (symptom: "SyntaxError: Unexpected token '<'" parsing JSON).
5. Env vars: Settings → Environment Variables, set per-environment (Production /
   Preview / Development). Vite exposes only `VITE_`-prefixed vars, **baked at build
   time** — after changing one, redeploy.
6. Preview flow: every PR gets its own URL — that's the free staging tier. Make sure
   preview env vars point at a staging API/DB, not prod.

## 2. Render

Goal: Express API deploys from git via Blueprint, with health checks, without secret
values in the repo.

1. `render.yaml` at repo root (see SKILL.md §3 for the canonical example). Dashboard →
   New → Blueprint → select repo. Render provisions from the file; future infra changes
   are PRs, not clicks.
2. `healthCheckPath: /api/health` — Render restarts the service when it fails, and
   deploys only cut over when the new instance passes it (zero-downtime-ish).
3. Secrets: `sync: false` in the yaml, values entered in Dashboard → Environment.
   Never a real value in `render.yaml`.
4. Logs: Dashboard → Logs (live tail). First stop for any API incident
   (`observability-and-incidents`).
5. Free-tier sleep: ~15 min idle → sleep → 30–60s cold start. Options, honestly ranked:
   pay for always-on (correct for anything user-facing that matters); keepalive cron
   (below) — fine for a portfolio; accept the cold start (fine for internal tools).
6. Rollback: Dashboard → Deploys → previous deploy → "Rollback to this deploy" — the
   free tier offers only the two most recent deploys (as of early 2026); anything older,
   redeploy the git tag instead. Know where this button is *before* you need it.

## 3. MongoDB Atlas

Goal: a free M0 cluster the deployed API can reach, with least-privilege credentials.

1. Create org → project → M0 cluster in the region closest to the API host.
2. Database Access → Add user: username + strong generated password, privileges
   scoped to the app's database ("Specific Privileges" → `readWrite@<dbname>`) — the
   built-in **readWriteAnyDatabase** role grants more than the app needs. One user per
   app/tier; the uat app cannot have prod credentials (`security-baseline`).
3. Network Access: for Render/Vercel (dynamic egress IPs) the practical M0 setting is
   `0.0.0.0/0` — compensate with strong per-tier credentials + TLS (Atlas enforces TLS).
   Record this trade-off in an ADR; revisit if the data becomes sensitive.
4. Connection string: Database → Connect → Drivers → copy the `mongodb+srv://` URI,
   substitute user/password, set as `MONGODB_URI` on the platform. URL-encode special
   characters in passwords (`@` → `%40`) — the classic "works with password A, fails
   with password B" mystery.
5. Backups: **M0 has no automated backups** (as of early 2026). Either a scheduled
   `mongodump` workflow (below) or a paid tier. Decide explicitly; see `database-design` §5.

## 4. GitHub Actions

**CI gate** — see SKILL.md §2 for the canonical `ci.yml`.

**Keepalive** (Render free-tier sleep workaround):
```yaml
# .github/workflows/keepalive.yml
name: keepalive
on:
  schedule: [{ cron: "*/10 * * * *" }]
  workflow_dispatch:            # manual trigger for testing
jobs:
  ping:
    runs-on: ubuntu-latest
    steps:
      - run: curl -fsS https://<api>.onrender.com/api/health
```
Note: GitHub pauses scheduled workflows on public repos with no activity for 60 days — a
commit or manual re-enable revives them. Check this when "the site got slow again".

**Scheduled job with AWS via OIDC** (audit pipelines — no long-lived keys in secrets):
```yaml
name: nightly-audit
on:
  schedule: [{ cron: "30 1 * * *" }]   # 07:00 IST
permissions: { id-token: write, contents: read }
jobs:
  audit:
    runs-on: ubuntu-latest
    steps:
      - uses: actions/checkout@v4
      - uses: aws-actions/configure-aws-credentials@v4
        with:
          role-to-assume: arn:aws:iam::<account>:role/github-audit-role
          aws-region: ap-south-1
      - uses: actions/setup-python@v5
        with: { python-version: "3.12" }
      - run: pip install -r requirements.txt && python -m cloudtrail.fetch --env uat
```
One-time AWS setup: IAM → Identity providers → add `token.actions.githubusercontent.com`,
then a role whose trust policy limits `sub` to `repo:<owner>/<repo>:ref:refs/heads/main`,
with a read-only audit policy attached (`aws-cloud-ops` has the policy shape).

**Scheduled Atlas dump** (M0 backup stopgap): same cron shape; `mongodump
--uri="${{ secrets.MONGODB_URI }}" --archive=dump-$(date +%F).gz --gzip` then upload to
S3 (OIDC role above) or as a workflow artifact (90-day retention — fine as a stopgap,
note it in the runbook).

## 5. Domains & DNS

1. Buy the domain anywhere; manage DNS at the registrar or move NS to Vercel.
2. Vercel: Project → Settings → Domains → add `example.com` and `www.example.com` —
   it tells you the exact records: apex `A` → Vercel's IP, `www` `CNAME` → the target
   it displays (classically `cname.vercel-dns.com`; newer projects get a per-project
   host like `xyz.vercel-dns-016.com` — the dashboard value wins). TLS is automatic
   after verification.
3. API subdomain on Render: add `api.example.com` in Render → Custom Domains, create
   the `CNAME` it specifies. Then switch the Vercel rewrite destination to
   `https://api.example.com/...` so the API host can change without a client rebuild.
4. Propagation: minutes to hours. Verify with `dig +short example.com` /
   `dig +short www.example.com CNAME` rather than a browser (caches lie).

## 6. Symptom table

| Symptom (deployed only) | Likely cause | Check/fix |
|---|---|---|
| Blank page, JS console 404s on assets | Wrong root directory or output dir | Vercel Root Directory = `client`; build output `dist` |
| Deep link/refresh → 404 | Missing SPA fallback rewrite | `vercel.json` fallback to `/index.html` |
| API calls return HTML ("Unexpected token '<'") | Rewrite order / missing `/api` proxy | `/api` rewrite listed before fallback; destination URL exact |
| CORS error in prod only | Calling the Render origin directly instead of same-origin `/api` | Use the rewrite path, or set CORS allowlist to the Vercel domain (`node-api`) |
| First request after idle takes ~45s | Free-tier sleep | Keepalive workflow (check it wasn't auto-paused) or paid tier |
| Env var change had no effect (frontend) | Vite vars baked at build | Redeploy after changing `VITE_*` |
| `MongooseServerSelectionError` on platform only | Atlas network access / bad URI encoding | Allowlist `0.0.0.0/0`; URL-encode password |
| Works on PR preview, fails on prod | Env vars set only for Preview scope | Set for Production scope too; diff the two lists |
| Build passes locally, fails in CI | Node version / lockfile drift | Pin Node in workflow + `engines`; use `npm ci` |
| Scheduled workflow silently stopped | 60-day inactivity pause | Actions tab → re-enable; add to runbook checks |
