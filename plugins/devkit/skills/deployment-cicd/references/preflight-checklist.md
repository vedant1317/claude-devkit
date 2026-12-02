# Deploy Preflight Checklist

Run verbatim on every production deploy. Copy the three blocks into the PR description
and check them off there — the checklist you didn't write down didn't happen.

## Before (preflight)

- [ ] CI green on the exact commit being deployed (not "green earlier today").
- [ ] Self-review pass done (`code-review-standards`); diff contains only the intended
      change (`git diff origin/main --stat` scanned).
- [ ] Every new/changed env var: documented in `.env.example`, set on the platform for
      **Production** scope (and Preview if applicable), value verified (not the dev value).
- [ ] DB shape changing? Migration is expand-first (`database-design` §4), backfill
      tested on uat, fresh backup taken/confirmed for contract-phase steps.
- [ ] Rollback identified and written in the PR: previous Vercel deployment / Render
      deploy / git tag to redeploy. If the change can't be rolled back (data
      migration, external side effects), say so and state the mitigation instead.
- [ ] External dependencies of the change (new API, new key) verified reachable from
      the platform, not just from your laptop.
- [ ] Timing sane: not deploying into peak traffic or right before walking away —
      you own the deploy until it's verified.

## During

- [ ] Tag pushed: `git tag -a vX.Y.Z -m "..." && git push --tags`.
- [ ] Build/deploy logs watched to completion on the platform — not assumed.
- [ ] Health check passing on the new instance before/at cutover.

## After (verification — "deployed" ≠ "working")

- [ ] `curl -fsS https://<host>/api/health` → 200 with expected body.
- [ ] One real user flow exercised end-to-end (the flow this deploy touched, plus the
      most valuable flow: e.g., page loads with live data + contact form submits).
- [ ] Logs tailed for the first minutes: no new error signatures, no restart loop.
- [ ] Error rate/uptime monitor (if configured — `observability-and-incidents`) quiet
      after 10–15 min.
- [ ] PR/report updated with verification evidence (curl output, screenshot) and the
      deployed tag.

## If any After-item fails

Roll back **first** (the plan you wrote in preflight), verify prod is healthy on the
old version, then diagnose on your own time (`observability-and-incidents` triage:
mitigate before root-cause). A rolled-back deploy is a non-event; a debugged-live
outage is an incident.
