---
name: deployment-cicd
description: Ship it and keep it shipped — environment strategy (local/preview/prod, env vars
  per platform), Vercel and Render deploys, GitHub Actions CI, MongoDB Atlas setup, split
  frontend/backend deployments with rewrites, deploy checklists and rollback plans. Use
  whenever deploying anything, setting up CI, adding a GitHub Actions workflow, configuring
  vercel.json/render.yaml, wiring env vars on a platform, connecting a domain, fixing
  "works locally but not deployed", or when a project has no CI/deploy story yet.
---

# Deployment & CI/CD

## Purpose

A feature that isn't deployed doesn't exist, and a deploy you can't repeat or undo is a
liability. This skill covers the house deployment shape (Vercel client + Render API +
Atlas + GitHub Actions), the environment discipline that prevents
"works-locally-fails-in-prod", and the rule that every deploy has a rollback.

## The standard

- **Deploys are reproducible**: one documented path (push to main / one command), no
  hand-assembled artifacts, no "I also clicked something in the dashboard" steps that
  aren't written down.
- **Environments are explicit**: local, preview, prod each have their own env vars and
  their own database. Code reads configuration only from the environment — zero
  hardcoded URLs, ports, or keys (`security-baseline`).
- **CI gates the merge**: lint + tests run on every PR; a red pipeline blocks merge.
  What isn't gated will regress.
- **Every deploy has a rollback plan** that was decided *before* deploying, and prod is
  verified *after* every deploy (health endpoint + one real flow), because "deployed"
  and "working" are different claims.

## Workflow

### 1. Environment strategy (do this before any platform setup)

Three tiers, each fully isolated:

| Tier | Frontend | API | DB | Env vars live in |
|---|---|---|---|---|
| local | `npm run dev` :5173 | :5001 | local Mongo or Atlas dev cluster | `.env` (gitignored) |
| preview | Vercel preview URL per PR | Render (same instance or a staging service) | dev/staging DB — **never prod** | platform dashboard |
| prod | Vercel production | Render production | prod cluster | platform dashboard |

Rules that make this work:
- The frontend learns the API origin from `import.meta.env.VITE_API_URL` (or same-origin
  rewrites — see §3); the API learns everything from `process.env`, validated at boot
  (`node-api`).
- `.env.example` in git lists every variable with a comment and no values; a missing
  var fails the boot with a named error, not a mystery crash an hour later.
- Preview deploys pointing at the prod DB is the classic self-inflicted incident:
  a PR's half-tested code mutating real data. Check this explicitly when setting up.

### 2. CI — GitHub Actions

Minimum professional pipeline, on every PR and push to main:

```yaml
# .github/workflows/ci.yml
name: CI
on:
  pull_request:
  push: { branches: [main] }
jobs:
  ci:
    runs-on: ubuntu-latest
    steps:
      - uses: actions/checkout@v4
      - uses: actions/setup-node@v4
        with: { node-version: 20, cache: npm }
      - run: npm ci                      # ci, not install — respects the lockfile exactly
      - run: npx eslint .
      - run: npm test
      - run: npm run build --if-present  # a build that only breaks on the platform is found here
```

- Secrets used by CI go in repo **Settings → Secrets and variables → Actions**, never
  in the YAML. For AWS access from Actions, use OIDC role assumption, not long-lived
  keys (`aws-cloud-ops`).
- Scheduled jobs (cron audits, keepalive) are the same file shape with
  `on: schedule: [{cron: "*/10 * * * *"}]` — see `references/platform-recipes.md`.
- Python projects: same skeleton with `setup-python`, `pip install -r requirements.txt`,
  `ruff check`, `pytest` (`python-engineering`).

### 3. The house deploy — worked example (portfolio shape)

Client on Vercel, API on Render, DB on Atlas, stitched with rewrites so the browser
sees one origin (which also sidesteps CORS for first-party calls):

`client/vercel.json` — SPA fallback + proxy `/api/*` to Render (JSON — no comments allowed in this file):

```json
{
  "rewrites": [
    { "source": "/api/:path*", "destination": "https://vedant-portfolio-api.onrender.com/api/:path*" },
    { "source": "/:path*",     "destination": "/index.html" }
  ]
}
```

```yaml
# render.yaml — Blueprint: connect the repo once, infra is in git thereafter
services:
  - type: web
    name: vedant-portfolio-api
    runtime: node      # formerly "env"; the old key still works but is deprecated
    plan: free
    buildCommand: npm ci --prefix server
    startCommand: node server/index.js
    healthCheckPath: /api/health
    envVars:
      - key: MONGODB_URI
        sync: false        # set in dashboard, never in the file
```

Free-tier realities (as of early 2026) to design around, not discover:
- **Render free services sleep** after ~15 min idle; first request pays a ~30–60s cold
  start. The house workaround is a GitHub Actions keepalive pinging `/api/health` every
  10 min (recipe in references). The honest alternative is paying for always-on —
  keepalive is a documented hack, not a secret.
- **Vercel SPA rewrites** are why deep links (`/projects`) don't 404 — if a fresh
  deploy 404s on refresh, the fallback rewrite is missing.
- **Atlas network access**: Render/Vercel egress IPs vary → Atlas allowlist is
  `0.0.0.0/0` + strong credentials + TLS (accepted trade-off at this tier — note it in
  an ADR), or upgrade to static-IP/peering when the data warrants it.

Full step-by-step platform setup (Vercel, Render, Atlas, Actions, domains/DNS):
`references/platform-recipes.md`.

### 4. The deploy itself

Every prod deploy, no matter how small:

1. **Preflight**: run `references/preflight-checklist.md` (CI green, migration plan if
   DB shape changes — expand-first per `database-design`, env vars present on the
   platform, rollback identified).
2. **Tag**: `git tag -a v1.4.0 -m "..." && git push --tags` (`git-workflow`) — this is
   what "roll back to last version" means later.
3. **Deploy**: push to main (auto-deploy) or promote via dashboard. Watch the build
   logs to completion — a deploy you walked away from isn't done.
4. **Verify prod**: `curl https://…/api/health`, then one real user flow (submit the
   contact form, load the page that hits the DB). Platform "Deployed ✓" only means the
   process started.
5. **Rollback if wrong**: Vercel → promote the previous deployment (instant); Render →
   "Rollback" to the previous deploy or redeploy the previous tag; DB → this is why
   migrations are expand-first, so old code runs against new schema. Practice the
   rollback once when the stakes are low.

### 5. When deployed behavior differs from local

Work the checklist in order (it's ~90% of cases): env var missing/different on the
platform → build-time vs runtime vars confused (Vite vars are baked at build; changing
them requires a rebuild, not a restart) → rewrites/CORS (browser devtools network tab:
what origin was actually called?) → cold start/timeout (free-tier sleep) → Node version
differs from local (pin engines/platform setting). The systematic loop lives in
`debugging`; the platform-specific symptoms table is in `references/platform-recipes.md`.

## Definition of done

- [ ] Fresh clone + README + platform dashboards contain *everything* needed to deploy;
      no undocumented dashboard clicks.
- [ ] CI runs lint + test + build on every PR; merge is blocked when red.
- [ ] Preview/staging cannot reach the prod database (checked, not assumed).
- [ ] Prod deploy verified with health endpoint + one real flow, and the check's output
      is in the PR/report.
- [ ] Rollback path stated in the PR ("promote previous Vercel deploy / redeploy v1.3.2");
      annotated tag pushed.
- [ ] All env vars documented in `.env.example` and present on each platform tier.

## Failure modes

- **Dashboard drift.** Symptom: prod works because of a setting someone clicked eight
  months ago; the redeploy-from-scratch during an incident fails. Correction: settings
  live in `vercel.json`/`render.yaml`/workflow files in git; anything that can only be
  set in a dashboard gets written into the runbook (`documentation`).
- **Deploy-and-walk-away.** Symptom: "deployed ✓" at 6pm; users find the 500s at 9am
  because the health check was never hit. Correction: step 4 verification is part of
  the deploy, not optional follow-up.
- **Baked-var confusion.** Symptom: changed `VITE_API_URL` in Vercel settings, nothing
  changed in prod. Vite env vars are compiled into the bundle at build time — trigger a
  rebuild. Runtime vars only exist server-side.
- **Preview against prod data.** Symptom: a PR's buggy migration script wipes real
  contact messages. Correction: §1 isolation; preview tiers get their own DB, enforced
  by different env values per tier.
- **CI that lies.** Symptom: pipeline green but it never ran the tests (`npm test`
  script missing, `|| true` swallowing failures, tests skipped on CI). Correction:
  make CI fail deliberately once (commit a failing test) to prove the gate actually
  gates — the same "test the alarm" discipline as `observability-and-incidents`.
- **No rollback thought until needed.** Symptom: bad deploy at peak, twenty minutes of
  improvising while down. Correction: the rollback line in every deploy PR (step 1);
  rollback is a decision made calm, executed panicked.

## References

- `references/platform-recipes.md` — step-by-step setup for Vercel, Render, Atlas,
  GitHub Actions (CI, cron, keepalive, OIDC to AWS), domains/DNS, plus the
  "works locally, broken deployed" symptom table. Open when touching a platform.
- `references/preflight-checklist.md` — the before/during/after deploy checklist to
  run verbatim on every prod deploy.

Closest companions: `git-workflow` (tags, deploy-from-main), `observability-and-incidents`
(health checks, what to watch post-deploy, incident response), `database-design`
(expand-first migrations that make rollback safe), `security-baseline` (secrets on
platforms, Atlas access), `node-api`/`react-frontend` (boot validation, env var usage).
