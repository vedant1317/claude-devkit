# Ship: GitHub + deploy + live verification

Load `devkit:deployment-cicd` before this phase; it has the platform recipes (Vercel, Render,
keepalive workflow, MongoDB Atlas, env vars per platform). This file is the order of operations
and the gates.

## 0. Preconditions

- Phase 3 passed: every command green on `base_branch`, reviewer final PASS, auditor clean,
  acceptance PASS locally, ui-qa without high/medium findings.
- Every task is `done` or `cancelled`, `cleanup` reported no problems, `git -C <root> status
  --porcelain` is empty, and `git -C <root> worktree list` shows no `autopilot/*` worktrees.
- Tools present: `gh auth status` succeeds; for Vercel `npx vercel whoami` succeeds. If a login
  is missing, ask the user to run it themselves in their terminal (`gh auth login`,
  `npx vercel login`); never handle their credentials.

## 1. Gate 2 (skip only if the run started with `--ship`)

One message, one question. Show:
- **GitHub**: new project → private repo `vedant1317/<project>` via `/devkit:ship-repo`;
  existing project → push `base_branch` and open a PR against the original branch (no merge).
- **Deploy**: target and what goes where (from PLAN.md's Deploy section).
- **Env vars the user must set**, by name and platform. Values never pass through you.
- Anything that costs money or is public. Default is private and free tier.

## 2. Publish the code

- **New project:** invoke the `devkit:ship-repo` skill with the project name. It scans the tree
  and history for secrets and AI attribution, creates the private repo and pushes. If it stops
  on a finding, fix it through a fix task, never by rewriting history without the user's
  explicit consent.
- **Existing project:** run the `devkit:preflight` skill against the original branch, then
  `git -C <root> push -u origin <base_branch>` and
  `gh pr create --base <original branch> --head <base_branch>` with a body summarizing PLAN.md's
  requirements, tasks merged, and verification results. No AI attribution in the body. Do not
  merge the PR.
- Wait for CI on the pushed commit (`gh run watch <id> --exit-status`, run in the background).
  Red CI is a fix task, then push again.

## 3. Deploy

| Target | Steps |
|---|---|
| Vercel (static/Vite or Next) | From `<root>` (or the frontend dir): `npx vercel link --yes --project <project>`, then ask the user to add env vars (`npx vercel env add <NAME> production` in their terminal, or the dashboard), then `npx vercel deploy --prod --yes`. Record the production URL. Set the SPA rewrite (`vercel.json`) through a task if deep links 404. |
| Render (Express / Python API) | Needs `render.yaml` in the repo (an infra task). If the devkit-cloud Render MCP tools are available and gate 2 covered it, create the service from the blueprint with them; otherwise give the user the exact dashboard steps (New → Blueprint → this repo) and wait for their confirmation. The user sets secret env vars in the dashboard. Add the GitHub Actions keepalive workflow per `deployment-cicd` if the free tier sleeps. |
| Vercel + Render | Deploy the API first, then set the frontend's API base URL env var on Vercel to the Render URL, then deploy the frontend. Check CORS allows the Vercel domain. |
| PythonAnywhere / GitHub Pages / other | Follow `deployment-cicd`; any step that needs the user's account UI is listed for them precisely, then you wait. |

## 4. Verify live

1. `curl -sS -o /dev/null -w '%{http_code}' <url>` (and the API health route) must be 200.
2. Spawn `devkit:acceptance-tester` with the live brief, then `devkit:ui-qa` on the live URL.
3. Any failure: spawn `devkit:deploy-doctor` with the symptom, turn its root cause into a fix
   task (or a user action if it is platform config), merge it through the normal loop, push,
   redeploy, re-verify. At most 3 rounds, then escalate with the doctor's report.

## 5. Record

Add the live URL to README.md and PLAN.md's Deploy section, update PROGRESS.md, commit
(`docs: add live URL`), push. Then Phase 5 of the skill.
