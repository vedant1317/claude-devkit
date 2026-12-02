---
name: observability-and-incidents
description: Knowing what production is doing, and what to do when it breaks. Use when
  setting up logging for a new service, when someone asks "is the site down?", "the
  API is returning 500s", "users can't log in", "Render/Vercel/Atlas is acting up",
  when adding health checks or uptime monitoring, when deciding what to log (and what
  never to log), after any production incident (rollback, postmortem), and when a
  deploy needs a way to be watched. Includes the production-down runbook for the
  house stacks (Vercel + Render + MongoDB Atlas) and the /api/health + keepalive
  pattern. If production is broken RIGHT NOW, skip to references/production-down-runbook.md.
---

# Observability and Incidents

## Purpose

Two halves of one discipline: instrument systems so you can see what production is
doing (logging, health checks, error tracking, metrics), and respond correctly when
it breaks (triage, mitigate, diagnose, postmortem). Outcome: outages are detected by
your monitoring before users report them, mitigated in minutes, and each one leaves
the system better documented than before.

**Production is down right now?** Go straight to
`references/production-down-runbook.md`.

## The standard

- **Every deployed service has a health endpoint, an external uptime check hitting
  it, and structured logs** — before it has users. A service you cannot observe is
  not "in production"; it is unattended.
- **Logs are structured (JSON), leveled honestly, and never contain secrets or PII.**
  Honestly means: `error` = someone should act, `warn` = degraded but coping,
  `info` = normal notable events, `debug` = off in prod. A log stream where
  everything is `error` (or everything `info`) is unusable during an incident.
- **During an incident, mitigation precedes diagnosis.** Restore service first
  (rollback, restart, failover, feature-off), understand root cause second. The
  reverse order is the most common junior mistake under pressure.
- **Rollback is a first-class, rehearsed action** — you know the exact clicks/commands
  for Render and Vercel before you need them, and the previous deploy is always
  assumed good until proven otherwise.
- **Every user-visible incident gets a blameless postmortem within 48h**, with at
  least one action item that has an owner. No postmortem, no learning; blame, no
  honesty.

## Workflow

### 1. Structured logging

Log JSON lines to stdout — Render and Vercel capture stdout; do not write log files
on ephemeral filesystems.

```js
// logger.js — dependency-free; swap for pino when you need speed/features
const LEVELS = { debug: 10, info: 20, warn: 30, error: 40 };
const MIN = LEVELS[process.env.LOG_LEVEL || 'info'];
function log(level, msg, extra = {}) {
  if (LEVELS[level] < MIN) return;
  console.log(JSON.stringify({ ts: new Date().toISOString(), level, msg, ...extra }));
}
module.exports = { debug: (m,e)=>log('debug',m,e), info: (m,e)=>log('info',m,e),
                   warn: (m,e)=>log('warn',m,e), error: (m,e)=>log('error',m,e) };
```

Python (audit scripts): `logging.basicConfig(level=logging.INFO, format='%(asctime)s
%(levelname)s %(name)s %(message)s')` at entry point; `logger = logging.getLogger(__name__)`
per module; `--verbose` flag flips to DEBUG. Never `print()` for status in a script
others operate.

**What to log**: request method/path/status/duration (the timing middleware in
`performance-optimization`), auth events (login success/failure + user ID), external
call failures (which API, status, retry count), startup config summary (which env,
which DB host — names, not credentials), unhandled errors with stack traces.

**What NEVER to log**: passwords (even failed attempts), tokens/JWTs/API keys,
full `Authorization` or `Cookie` headers, full request bodies on auth routes, email
+ anything sensitive together, Mongo connection strings. Why: logs outlive databases
— they get copied into tickets, dashboards, and third-party log services, with none
of the access control your DB has.

Verify: `grep -rn "req.body\|req.headers" src/ | grep -i "log"` returns nothing on
auth paths.

### 2. Health checks and uptime monitoring

The portfolio pattern — an endpoint that proves the process AND its dependencies:

```js
app.get('/api/health', async (req, res) => {
  const db = mongoose.connection.readyState === 1 ? 'up' : 'down';
  const status = db === 'up' ? 200 : 503;
  res.status(status).json({ status: db === 'up' ? 'ok' : 'degraded',
    db, uptime: Math.round(process.uptime()), version: process.env.RENDER_GIT_COMMIT?.slice(0,7) ?? 'dev' });
});
```

Rules: no auth on it, cheap (no heavy queries), returns 503 when a hard dependency is
down (that's what monitors alert on), includes the deployed commit (turns "what
version is live?" into a curl).

**External monitor**: UptimeRobot (or any equivalent) hitting `/api/health` every 5
minutes, alerting your email on non-200 or timeout. Internal checks can't tell you
the host itself is down — the monitor must live outside your infrastructure.

**Keepalive** (Render free tier spins down after ~15 min idle as of 2026, causing
30–60s cold starts): the 5-minute monitor doubles as the keepalive. If you need one
without a monitor, a GitHub Actions cron works:

```yaml
# .github/workflows/keepalive.yml
on: { schedule: [{ cron: '*/10 * * * *' }] }
jobs:
  ping:
    runs-on: ubuntu-latest
    steps:
      - run: curl -fsS --max-time 30 https://your-api.onrender.com/api/health
```

Know the tradeoff: keepalive consumes free-tier instance hours faster; it trades
quota for latency. Verify the whole loop: stop the service (Render → Suspend),
confirm the alert email arrives, resume.

### 3. Error tracking and metrics

Uncaught errors must be captured, not silently crash-looped:

```js
app.use((err, req, res, next) => {           // last middleware — order matters
  log.error('unhandled', { path: req.path, err: err.message, stack: err.stack });
  res.status(500).json({ error: { code: 'INTERNAL_ERROR', message: 'Something went wrong' } });
  // house envelope (see node-api); never leak the stack to the client
});
process.on('unhandledRejection', (r) => log.error('unhandledRejection', { r: String(r) }));
```

For grouping/alerting beyond logs, Sentry's free tier (as of 2026) is the house
default for both React and Express — one `Sentry.init` each side. Adopt it when the
app has real users; before that, Render's log stream plus the uptime monitor suffice.

**Metrics that matter for small apps** — you need exactly four, all derivable from
the timing-middleware logs and the monitor: request rate, error rate (5xx per
minute — the single best "is it broken" signal), p95 latency, and uptime %. Add a
fifth for the house stack: Atlas connection count (Atlas UI → Metrics; the M0 free
tier caps at 500 connections as of 2026 — connection leaks hit this cliff). Skip
dashboards/Prometheus/Grafana until an actual question goes unanswered by these.

### 4. Incident response: triage → mitigate → diagnose

When something breaks, in this order:

1. **Impact** (2 min): who is affected, how badly? Down for everyone / one feature
   broken / slow / cosmetic? Check `/api/health`, the uptime monitor, and one real
   user flow. This decides urgency — a broken contact form is not a 2am problem.
2. **Mitigate** (minutes, not hours): restore service with the smallest safe action.
   The ladder, cheapest first: rollback the last deploy (if the incident started
   near a deploy, it IS the deploy until proven otherwise) → restart the service →
   disable the failing feature → scale up. Rollback commands per platform are in the
   runbook. Note the time and what you did.
3. **Diagnose** (after service is restored): now read logs around the incident
   window, reproduce in dev, find root cause. Use `debugging` — its hypothesis loop
   applies directly. There is no pressure now; the site is up.
4. **Follow up**: postmortem (step 5), then the real fix as a normal reviewed PR
   (`code-review-standards`), then re-deploy.

Rollback mechanics — rehearse these once before you need them:
- **Render**: Dashboard → service → Events/Deploys → previous deploy → "Rollback".
- **Vercel**: Dashboard → project → Deployments → previous deployment → "…" →
  "Promote to Production" (or `vercel rollback` from the CLI).
- **Git-level** (when the platform can't): `git revert <bad-sha> && git push` — revert,
  never force-push, so history stays honest (`git-workflow`).

### 5. Lightweight postmortem

Within 48h, one page, in the repo (`docs/postmortems/YYYY-MM-DD-slug.md`). Blameless:
name causes and systems, not people — "the deploy lacked a migration check", never
"X forgot to". People who fear blame hide details; hidden details repeat incidents.

Required sections: **Summary** (2 lines), **Impact** (who/what/how long),
**Timeline** (timestamped: detected → mitigated → resolved), **Root cause** (the why
behind the why — keep asking until you hit a process gap, not a person),
**What went well / what didn't**, **Action items** (each with an owner and a date;
"be more careful" is not an action item — "add a health-check gate to the deploy
workflow" is). Template in `documentation` → runbook/postmortem templates.

## Definition of done

- [ ] Service logs JSON to stdout; levels used per the standard; LOG_LEVEL env-driven.
- [ ] Grep confirms no tokens/passwords/auth bodies/connection strings in log calls.
- [ ] `/api/health` exists, checks the DB, returns 503 when degraded, reports commit.
- [ ] External uptime monitor active; alert tested end-to-end (suspend → email → resume).
- [ ] Keepalive decision made consciously (monitor-as-keepalive, cron, or accept cold
      starts) and written down.
- [ ] Express error middleware + unhandledRejection handler in place; clients never
      see stack traces.
- [ ] You have personally performed one rollback on Render and one on Vercel (drill
      counts) and know where the buttons are.
- [ ] Any user-visible incident from this work has a postmortem with owned action items.

## Failure modes

- **Debugging while down.** Symptom: 40 minutes into reading logs, site still 500ing,
  rollback not attempted. Correction: mitigate first — rollback takes 2 minutes and
  needs no understanding of the cause.
- **"It can't be my deploy."** Symptom: incident began 5 minutes after a deploy;
  responder investigates Atlas. Correction: correlation with a deploy is guilt until
  proven otherwise; roll back, then check if the incident clears.
- **Health check that only proves the process is up.** Symptom: `/api/health` returns
  200 while every real endpoint 500s on a dead DB connection. Correction: the health
  check must exercise hard dependencies and return 503 when they fail.
- **Everything logged at error.** Symptom: during a real incident, the error stream
  is 99% noise (validation failures, 404s). Correction: expected client mistakes are
  `info`/`warn`; `error` is reserved for "a human should look".
- **Token in the logs.** Symptom: `Authorization: Bearer eyJ...` in Render logs.
  Correction: this is a leak — rotate per `security-baseline` §2, then fix the log
  call. Logs are the most commonly forgotten secret sink.
- **Monitor pointing at the frontend only.** Symptom: Vercel static page is up
  (200), API dead for hours unnoticed. Correction: monitor the API health endpoint;
  static hosting almost never fails, the API and DB do.
- **Postmortem skipped because "we know what happened".** Symptom: same incident
  recurs in 2 months with a different responder starting from zero. Correction: the
  postmortem is for the NEXT responder; 30 minutes of writing beats a repeat outage.
- **Fix shipped as a hotfix straight to prod, unreviewed.** Symptom: incident #2,
  caused by the fix for incident #1. Correction: mitigation may be fast and unilateral
  (rollback); the root-cause fix goes through normal review and tests
  (`testing-and-validation`).

## References

- `references/production-down-runbook.md` — the step-by-step triage tree for the
  house stacks: Vercel frontend, Render API, MongoDB Atlas, and third-party (GitHub
  API, email) outages. Read it NOW if production is broken; read it once calmly
  before you ever need it.

Related: `security-baseline` (leaked-secret response, what not to log),
`performance-optimization` (timing middleware, cold starts), `deployment-cicd`
(deploy gates, rollback automation), `debugging` (root-cause loop), `documentation`
(runbook and postmortem templates), `aws-cloud-ops` (CloudTrail as the AWS audit log).
