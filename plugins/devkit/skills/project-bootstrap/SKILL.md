---
name: project-bootstrap
description: Start any new project from zero — clarify vague requirements into a scoped v1,
  choose a stack with explicit decision criteria, scaffold the repo, and get a "walking
  skeleton" deployed on day one. Use this whenever the user says "build me an app", "start a
  new project", "create a tool that...", "I have an idea for...", "set up a repo", "greenfield",
  or hands you requirements with no existing code. Also use it when an existing prototype has
  no README, no .gitignore, no .env.example, or has never been deployed — bootstrap hygiene is
  retrofittable. Do NOT use for adding features to an existing codebase (see
  `feature-extension`) or for learning an unfamiliar repo (see `codebase-onboarding`).
---

# Project Bootstrap

## Purpose

Take a project from "an idea in a sentence" to a deployed, running skeleton with clean repo
hygiene, in a way that survives handoff. The outcome this skill guarantees: a scoped v1
written down, a stack chosen for stated reasons, and a URL (or runnable command) that proves
the end-to-end path works before any real feature is built.

## The standard

A professionally bootstrapped project has all of the following, checkable on day one:

- **A written v1 scope** (in the README or a `docs/scope.md`) listing what v1 does, what it
  explicitly does NOT do, and who uses it. If you cannot write the "does NOT do" list, the
  scope conversation is not finished.
- **A stack decision with reasons.** One paragraph in the README: what was chosen and why the
  obvious alternatives were rejected. "We always use MERN" is not a reason; "single-form CRUD
  app, team knows React, free-tier hosting required" is.
- **Repo hygiene from commit one:** `.gitignore` before the first commit, `.env.example`
  before the first secret exists, `README.md` before the first collaborator (human or AI)
  arrives. Never retrofit these "later" — later is when the secret is already in git history.
- **A walking skeleton deployed early** — ideally day one, no later than the first working
  session. A walking skeleton is the thinnest possible end-to-end slice: frontend renders one
  page that calls one API route that touches the database once, deployed to real hosting.
  Why: deployment problems (CORS, env vars, build config, network rules) are the most
  expensive to discover late, because they invalidate assumptions everything else was built on.
- **Secrets never in git.** Verify with `git log --all --diff-filter=A -- .env` returning
  nothing, and `grep -rE "(sk-|AKIA|mongodb\+srv://[^<])" --include="*.js" --include="*.py" .`
  returning nothing outside `.env.example` placeholders.

## Workflow

### 1. Clarify requirements into a scoped v1

Ask (or decide, if working autonomously, and write your decisions down as assumptions):

- Who uses this, and what is the one action they must be able to complete in v1?
- What data does it store? Roughly how much, and does it need to survive restarts?
- Who else sees it? (Only me / my team / the public internet — this drives auth and hosting.)
- What is the deadline and what happens after v1? (Throwaway demo vs. foundation.)

Convert answers into a scope block in the README:

```markdown
## v1 Scope
- Users can: submit an expense with amount + category; see a monthly total.
- v1 does NOT: support multiple users, edit/delete, export, or auth.
- Assumption: single user, <1k records/month. Revisit if wrong.
```

**Verify:** every feature request you received maps to either the "does" list or the "does
NOT" list. Anything unmapped means you have not finished scoping — go back.

### 2. Choose the stack — criteria, not habit

Default to the house stacks (MERN web apps; Python 3.11+ script-pipelines for AWS/data work)
because the handbook's other skills (`react-frontend`, `node-api`, `python-engineering`,
`deployment-cicd`) give you deep support there. But run the decision, don't skip it:

- Web UI with interactivity → React 19 + Vite + Tailwind; Express API; MongoDB Atlas.
- Automation, AWS auditing, data processing → Python 3.11+ + venv + boto3, fetch→parse→summarize pipeline shape.
- LLM features anywhere → Claude API via Anthropic SDK; see `ai-llm-apps` before designing.

Read `references/stack-selection.md` for the full decision tables — including the cases where
the house stacks are the wrong answer (static content sites, relational data with heavy joins,
high-concurrency CPU-bound work, single-file scripts that don't need a repo).

**Verify:** you can state, in one sentence per layer (frontend/API/DB/hosting), why this
choice fits *this* project's scope block. Write those sentences into the README.

### 3. Scaffold

Use the generator for the stack; do not hand-roll config. As of mid-2026:

```bash
# MERN frontend
npm create vite@latest client -- --template react
cd client && npm install && npm install tailwindcss @tailwindcss/vite framer-motion

# Express API
mkdir server && cd server && npm init -y && npm install express mongoose cors dotenv

# Python pipeline
mkdir my-tool && cd my-tool
python3 -m venv .venv && source .venv/bin/activate
pip install boto3 requests && pip freeze > requirements.txt
```

Then apply the full checklist in `references/scaffolding-checklists.md` for your stack —
directory layout, config files, and the exact `.gitignore` / `.env.example` contents.

**Verify:** `npm run dev` (or `python -m my_tool --help`) runs cleanly on a fresh clone with
only the steps written in the README. Test this literally: clone into a temp dir and follow
your own README. If you had to do anything not in the README, the README is wrong.

### 4. Repo hygiene before the first real commit

Order matters — hygiene files first, code second:

```bash
git init
# create .gitignore, .env.example, README.md FIRST (contents: see scaffolding-checklists.md)
git add .gitignore .env.example README.md
git commit -m "chore: repo scaffolding and hygiene"
```

Follow `git-workflow` for branch and commit conventions from this point on.

**Verify:** `git status` shows `.env`, `node_modules/`, `.venv/`, `__pycache__/` as untracked
and ignored (they do not appear at all). If `.env` appears as untracked-but-listed, your
`.gitignore` is wrong — fix before committing anything else.

### 5. Deploy the walking skeleton

Build the thinnest end-to-end slice and ship it before writing features:

- **MERN:** one React page fetching `GET /api/health` from Express, which does one
  `db.command({ ping: 1 })` against Atlas. Deploy client to Vercel, API to Render, wire the
  Vercel env var `VITE_API_URL` to the Render URL. Full steps: `deployment-cicd`.
- **Python pipeline:** one `fetch` step that pulls a single real record (e.g., one CloudTrail
  event via boto3), one `parse` that extracts one field, one `summarize` that prints it.
  Runs from a clean venv via a single documented command. If it runs on a schedule, get the
  GitHub Actions workflow running now, not later.

Add a GitHub Actions workflow that runs lint + tests on push even if tests are just one smoke
test — see `testing-and-validation` for what that smoke test should assert.

**Verify:** open the production URL (or run the pipeline against the real account) and see the
skeleton respond. A skeleton that only works locally has not been bootstrapped.

### 6. Record the decisions

Update the README with: scope block, stack rationale, setup steps, deploy targets, and env
vars (names only, never values). If AI agents will work in this repo, add a `CLAUDE.md` with
the same facts compressed. See `documentation` for the house README template.

## Worked examples (abbreviated)

**MERN expense tracker.** Scope: single user logs expenses, sees monthly total; no auth in
v1. Stack: house MERN (interactive UI, free tier, team knowledge). Skeleton: Vite page →
`GET /api/health` → Atlas ping, deployed Vercel + Render, day one. First feature (POST
/api/expenses) starts only after the skeleton URL works. Env vars: `MONGODB_URI`, `PORT` on
Render; `VITE_API_URL` on Vercel; all listed in `.env.example` files with placeholder values.

**Python EIP audit CLI.** Scope: list unattached Elastic IPs across uat/prod, print monthly
cost; does NOT release them automatically in v1 (destructive — needs human sign-off, see
`security-baseline`). Stack: Python 3.11 + boto3, pipeline shape `fetch_eips.py` →
`parse_eips.py` → `summarize.py`, profiles `--env uat|prod` mapping to named AWS profiles
(never hardcoded keys — see `aws-cloud-ops`). Skeleton: fetch one region's EIPs for uat and
print the count, from a clean venv, before writing cost math.

## Definition of done

- [ ] README contains: v1 scope with an explicit "does NOT" list, stack rationale, setup
      steps, deploy targets, env var names.
- [ ] Fresh-clone test passed: project runs following only the README, in a clean directory.
- [ ] `.gitignore` and `.env.example` existed before the first code commit (check
      `git log --oneline --reverse | head -3`).
- [ ] No secrets in the repo or its history (run the grep from "The standard").
- [ ] Walking skeleton is deployed and responding at a real URL, or the pipeline runs against
      the real environment with one documented command.
- [ ] CI runs on push and is green (`deployment-cicd`).
- [ ] Stack choice cross-checked against `references/stack-selection.md`, including the
      "when NOT to" table.

## Failure modes

- **Building features before deploying anything.** Symptom: two weeks of local progress, then
  a day lost to CORS, env vars, and build errors in prod — and design rework because prod
  constraints differ. Correction: skeleton deploys first; no feature work until the prod URL
  responds. This is the single highest-leverage rule in this skill.
- **Scope by enumeration of everything the stakeholder mentioned.** Symptom: v1 list with 14
  features, none finished. Correction: v1 is the one action the primary user must complete;
  everything else goes on the "does NOT (yet)" list. See `feature-extension` for how deferred
  items come back later.
- **Committing `.env`, then deleting it in a later commit.** Symptom: secret absent from the
  working tree but present in `git log -p`. Correction: the secret is compromised — rotate it
  (Atlas password, AWS key) immediately; deleting the file does nothing. Then fix
  `.gitignore`. See `security-baseline`.
- **Hand-rolled build config.** Symptom: custom webpack/babel/tsconfig assembled from blog
  posts; breaks on the next dependency update. Correction: use the official generator
  (`npm create vite@latest`) and change only what the scope requires.
- **"We'll write the README at the end."** Symptom: three weeks in, nobody (including the
  author) can run the project from scratch; onboarding an AI agent takes a full session of
  archaeology. Correction: README is written in step 1 and updated in step 6 — it is the
  scope document, not an afterthought.
- **Choosing the house stack for a problem it doesn't fit.** Symptom: a MongoDB schema that
  is 90% cross-document joins, or a React SPA serving purely static content. Correction: run
  the decision tables in `references/stack-selection.md`; the house stack is the default
  example, not a mandate. For data-shape questions, see `database-design`.

## References

- `references/stack-selection.md` — read during step 2. Decision tables per layer, and the
  explicit "when NOT to use the house stack" cases.
- `references/scaffolding-checklists.md` — read during steps 3–4. Exact directory layouts,
  `.gitignore` / `.env.example` contents, and per-stack setup checklists for MERN and Python.

Related skills: `codebase-onboarding` (joining instead of starting), `feature-extension`
(what happens after v1), `deployment-cicd` (full deploy runbooks), `git-workflow`,
`documentation`, `security-baseline`, `database-design`, `ai-llm-apps`, and `handbook` for
the index of everything else.
