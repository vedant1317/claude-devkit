# Production-Down Runbook (Vercel + Render + MongoDB Atlas)

For the house deployment: React frontend on Vercel, Express API on Render, database
on MongoDB Atlas. Follow top to bottom; each step is ≤ 2 minutes. Write down the time
you started — you'll need it for the postmortem timeline.

## 0. One-minute status sweep

Open in parallel (bookmark these now, not during the incident):

- Your uptime monitor dashboard — what exactly is failing, since when?
- `curl -s -o /dev/null -w "%{http_code} %{time_total}s\n" https://your-api.onrender.com/api/health`
- The frontend URL in a browser, DevTools Network tab open.
- Platform status pages: https://www.vercel-status.com , https://status.render.com ,
  https://status.mongodb.com

**If a platform status page shows an active incident**: it's them. Mitigate what you
can (nothing, usually), post a notice if you have users, monitor their status page.
Do NOT redeploy repeatedly into a platform outage — it queues garbage and can leave
you in a worse state when the platform recovers.

## 1. Classify from the sweep

| Symptom | Likely layer | Go to |
|---|---|---|
| Frontend 404/blank, API health 200 | Vercel / frontend build | §2 |
| Frontend loads, API calls fail (5xx/timeout/CORS in console) | Render / API | §3 |
| API health returns 503 `{db:"down"}` or logs show Mongo errors | Atlas / DB | §4 |
| Everything 200 but one feature broken | App bug | §5 |
| Slow but up | perf, not incident | see `performance-optimization` |

## 2. Frontend down (Vercel)

1. Vercel dashboard → project → Deployments. Is the latest deployment "Error" or
   recent (< 1h)?
2. **Recent deploy?** → previous deployment → "…" → **Promote to Production**. This
   is the mitigation; done in under a minute. Verify the site loads.
3. Build failing? Read the build log — usually an env var missing in Vercel settings
   or a broken import. Fix later, calmly; the promote already restored service.
4. Not deploy-related, site blank: DevTools console. A blank React page with a JS
   error is a runtime crash — promote the last-known-good deployment anyway.

## 3. API down (Render)

1. Render dashboard → service → **Logs**. Read the last 50 lines. Three patterns:
   - **Crash loop** (start, stack trace, restart, repeat): note the top stack frame.
   - **Deploy event just before the errors began**: it's the deploy.
   - **No logs at all / "service unavailable"**: instance suspended (billing/quota)
     or Render incident (re-check status page).
2. **Deploy correlated?** → Events tab → previous successful deploy → **Rollback**.
   Wait for "Live", re-curl `/api/health`.
3. **Crash loop, no recent deploy?** → likely env/dependency change: was an env var
   edited? Did Atlas credentials rotate? Check the stack trace for `MongooseError`,
   `ECONNREFUSED`, or a missing env (`undefined` errors at startup config).
   - Env var wrong → fix in Environment tab → Manual Deploy → "Clear build cache &
     deploy" only if the fix doesn't take.
4. **Suspended / out of free hours** → upgrade or resume; this is the whole cause.
5. **Restart as a shot in the dark**: Manual Deploy → "Deploy latest commit" or the
   Restart action — acceptable once, after logs are captured. If it recurs within the
   hour, restarting is masking a leak/crash; go to diagnosis with the logs you saved.

## 4. Database down/degraded (Atlas)

1. Atlas → cluster. Look for a banner: paused cluster (M0 free clusters pause after
   ~60 days idle as of 2026 — resume it), maintenance, or an alert.
2. Atlas → Network Access: did the IP allowlist change? Render's outbound IPs rotate
   unless you use static outbound IPs — if the allowlist was recently "tightened",
   that's the incident. Mitigation: re-add `0.0.0.0/0` temporarily, note it as an
   action item to do properly (static IPs or Atlas PrivateLink).
3. Atlas → Database Access: was the DB user's password rotated without updating
   Render's `MONGODB_URI`? Symptom in Render logs: `AuthenticationFailed`. Fix the
   env var, redeploy.
4. Connection-limit hit (M0 caps at 500 as of 2026): Atlas Metrics → Connections
   pinned at max. Mitigation: restart the Render service (drops leaked connections).
   Root cause is usually creating a new Mongoose connection per request — fix later:
   one `mongoose.connect` at startup, reused everywhere.
5. Genuine Atlas outage: status.mongodb.com. Wait; API should return 503 via the
   health check (degraded, honestly) rather than hanging — verify your Mongoose
   `serverSelectionTimeoutMS` is set (5000, not the 30s default).

## 5. One feature broken (app-level)

Service is up; scope is contained. This is urgent-bug territory, not down-territory:

1. Reproduce it yourself; capture the exact request + response from DevTools.
2. Did a deploy in the last day touch this path? `git log --oneline -10` on the repo.
   If yes and users are affected: platform rollback (§2/§3) is still the fastest
   mitigation even for one feature.
3. Otherwise treat as a bug through `debugging`, ship the fix via normal review.
   Common house-stack culprits: an expired third-party token (GitHub API rate limit
   or revoked key on the portfolio widgets), email provider blocking the contact
   form, a JWT secret rotated without redeploying both sides.

## 6. Third-party dependencies

- **GitHub API** (portfolio stats): rate-limited (403 with `X-RateLimit-Remaining: 0`)
  or down. The 1h cache (`performance-optimization` §3.4) should be absorbing this —
  if users see errors, make the endpoint serve stale cache on upstream failure
  (catch → return last-good) rather than propagating a 502.
- **Email/contact form**: provider dashboards show bounces/blocks. Mitigation: queue
  or log submissions server-side so nothing is lost while sending is broken.

## 7. After mitigation — always

1. Confirm recovery: health endpoint 200, monitor green, one real user flow clicked
   through by hand.
2. Save evidence NOW: copy the Render/Vercel log excerpts to the postmortem draft —
   free-tier log retention is short (days, as of 2026); they will be gone when you
   write the postmortem "tomorrow".
3. Timeline entry: detected HH:MM, mitigated HH:MM, action taken.
4. Postmortem within 48h (SKILL.md §5), root-cause fix as a reviewed PR.
