---
name: codebase-onboarding
description: Safely start work on an existing or unfamiliar codebase — map entry points, data
  flow, config, and deploy surface BEFORE changing anything. Use this whenever the user says
  "here's the repo", "can you look at this project", "fix/add X in <existing project>",
  "I inherited this code", "why does this codebase...", or whenever you are about to modify a
  project you have not worked in during this session. Also use it when a task seems simple but
  the repo is unknown — the 20-minute recon below is cheaper than one wrong assumption. Do NOT
  use for brand-new projects (see `project-bootstrap`); for the actual change itself, hand off
  to `feature-extension` or `debugging` once recon is done.
---

# Codebase Onboarding

## Purpose

Build a correct working model of an unfamiliar codebase with targeted reading — not by
reading everything — and verify that model by running the project, before making any change.
The outcome this skill guarantees: you know the entry points, the data flow, the config
surface, the deploy surface, and the load-bearing walls, and you have written it down for the
next person.

## The standard

Professionally onboarded means, before your first edit:

- You can state the project's **runtime story** in three sentences: what starts it, what it
  talks to, what it produces. If you can't, you're not done with recon.
- You have **run the project** (or its tests) locally and seen it work — a mental model that
  has never been executed is a guess. Exception: if it cannot run locally (prod-only AWS
  access, missing secrets), you have written down exactly *why* and what you verified instead.
- You know the **load-bearing walls**: the 3–5 files that most changes flow through, and the
  hot files that change most often. You found these with evidence (git history, imports), not
  by filename vibes.
- Every assumption you could not verify is **written down as an assumption**, not silently
  believed. Assumptions are cheap to write and expensive to discover wrong later.
- What you learned is **captured** in the README or `CLAUDE.md` — onboarding that lives only
  in your head evaporates at session end. This is how the handbook compounds.

Time-box: recon is 20–40 minutes for a typical repo. If it's taking hours, you are reading
instead of probing — return to the sequence below.

## Workflow

### 1. Survey the terrain (5 minutes, no code reading yet)

```bash
# What is this? Read the README first — but treat it as claims to verify, not truth.
cat README.md

# Shape and size
ls -la
find . -type f -name "*.py" -not -path "./.venv/*" | wc -l        # or *.js/*.jsx
git log --oneline | wc -l                                          # project age in commits
git log -1 --format="%ci %an"                                      # is it alive or a fossil?

# The manifest tells you the stack and the entry points
cat package.json          # scripts block = how it runs; dependencies = what it talks to
cat requirements.txt pyproject.toml 2>/dev/null
```

From `package.json` scripts (or a `Makefile`, or `__main__.py`), write down the candidate
entry points. **Verify:** you can name the stack and the run command(s) without opening a
single source file yet.

### 2. Mine git history for the load-bearing walls

The repo's history tells you what matters better than its directory tree does:

```bash
# Hot files: most-changed files are where behavior lives (and where bugs live)
git log --format= --name-only | grep -v '^$' | sort | uniq -c | sort -rn | head -15

# Recent activity: what has the team actually been working on?
git log --oneline -20

# Who knows this code (for humans to ask; for AI, whose commits to read)
git shortlog -sn | head -5

# When a specific area matters, its story:
git log --oneline --follow -- server/src/routes/orders.js | head -10
```

Cross-check hot files against imports: a file that is both frequently changed *and* widely
imported is a load-bearing wall — changes there ripple.

```bash
# Who imports this module? (JS)
grep -rn "from ['\"].*models/Order" --include="*.js" --include="*.jsx" . | grep -v node_modules
# (Python)
grep -rn "from my_tool.parse import\|import my_tool.parse" --include="*.py" .
```

**Verify:** you have a written list of 3–5 load-bearing files with one line each on why.

### 3. Trace one request/execution end to end

Pick the most representative flow (the main API route; the pipeline's default command) and
read ONLY the files on its path. This is targeted reading — you are following one thread
through the maze, not mapping the maze.

```bash
# Find where routes are mounted (Express)
grep -rn "app.use\|router\." --include="*.js" server/src | grep -v node_modules | head -20

# Find the CLI dispatch (Python)
grep -rn "add_argument\|add_parser\|def main" --include="*.py" . | grep -v .venv
```

Follow the thread: entry point → handler → model/service → external call (DB, boto3, HTTP)
→ response/output. Sketch it as 5–8 lines of text. Where the code surprises you (a
middleware you didn't expect, a cache, a queue), note it — surprises are where your future
bugs are.

**Verify:** your sketch names concrete files and functions, not layers ("the controller").

### 4. Map the config and deploy surface

Config is where local behavior and prod behavior diverge — map it before running anything:

```bash
# Every env var the code reads
grep -rn "process.env\." --include="*.js" --include="*.jsx" . | grep -v node_modules | sort -t: -k3 | uniq
grep -rn "os.environ\|os.getenv" --include="*.py" . | grep -v .venv

# Compare against what's documented
cat .env.example 2>/dev/null || echo "NO .env.example — flag this"

# Deploy surface: how does this reach prod?
ls .github/workflows/ 2>/dev/null && cat .github/workflows/*.yml
cat vercel.json render.yaml Dockerfile Procfile 2>/dev/null
```

Env vars read in code but missing from `.env.example` are drift — record them (and see the
env-var-drift playbook in `debugging` for why this bites). Note which branch deploys where,
and whether pushing to `main` auto-deploys — **you must know this before your first push**
(see `git-workflow` and `deployment-cicd`).

**Verify:** you can answer: "If I merge to main right now, what happens, and where?"

### 5. Run it — verify the model against reality

```bash
# JS
npm ci && npm run dev          # or the scripts you found in step 1
curl -s localhost:3000/api/health || curl -s localhost:3000/

# Python
python3 -m venv .venv && source .venv/bin/activate && pip install -r requirements.txt
python -m my_tool --help
python -m pytest tests/ -q 2>/dev/null    # a green suite is a free correctness oracle
```

Exercise the flow you traced in step 3 and confirm it behaves as your sketch predicts. If it
doesn't run: missing env vars → copy `.env.example` to `.env` and fill from a teammate/secret
store, never invent values; missing service (Atlas, AWS) → note it as an unverified
assumption and test what you can (pure functions, `--help`, builds). For AWS tooling, run
against **uat only** (`--env uat` / uat profile) during onboarding — see `aws-cloud-ops`.

**Verify:** either the project ran and matched your sketch, or you have a written list of
exactly what you could not verify and why.

### 6. Write down what you learned

Spend 10 minutes making the next onboarding (human or AI) faster. Update `CLAUDE.md`
(create it if absent) or the README with:

```markdown
## Architecture notes (updated 2026-07-07)
- Entry: server/src/index.js mounts routes from src/routes/*; auth middleware runs on all /api/*.
- Data flow: routes → src/services/* → Mongoose models in src/models/*. Services own validation.
- Load-bearing: src/services/billing.js (imported by 9 files, 40+ commits — change with care).
- Config: env vars listed in .env.example EXCEPT STRIPE_WEBHOOK_SECRET (read in webhooks.js, undocumented).
- Deploy: push to main → GitHub Actions → Render (API) + Vercel (client). No staging gate.
- Unverified assumptions: never ran the Stripe webhook path locally (no test key available).
```

Fix trivially wrong docs (dead commands, wrong ports) now; queue bigger gaps per
`documentation`. **Verify:** a reader with zero context could start the project and name the
load-bearing files using only your notes.

## Definition of done

- [ ] Three-sentence runtime story written (starts how, talks to what, produces what).
- [ ] Load-bearing files listed with evidence (churn count or import count).
- [ ] One end-to-end flow traced and sketched with concrete file/function names.
- [ ] Env vars mapped; drift between code and `.env.example` recorded.
- [ ] Deploy surface known: which branch deploys where, automatically or not.
- [ ] Project ran locally and matched the sketch — or unverifiable items are written down
      with reasons.
- [ ] `CLAUDE.md`/README updated with the architecture-notes block.
- [ ] No source files were modified during onboarding (`git status` is clean apart from
      docs/notes).

## Failure modes

- **Reading everything before running anything.** Symptom: hours in, dozens of files read,
  still no executed code; the mental model is elaborate and wrong. Correction: run the
  project by step 5 at the latest; reality-check beats coverage. Reading is O(repo size),
  probing is O(your task).
- **Trusting the README.** Symptom: following setup docs that reference a database that was
  swapped out a year ago; confusion compounds. Correction: the README is a set of claims —
  verify each one you rely on, and fix the ones you catch (step 6).
- **Editing during recon.** Symptom: "while I'm here" cleanups mixed into the onboarding
  session; when something breaks you can't tell if it was you. Correction: recon is
  read-only. Queue cleanups for `refactoring-and-quality`; keep `git status` clean.
- **Judging importance by filename.** Symptom: assuming `utils.js` is trivial and `core.py`
  is central. Correction: evidence only — churn (`git log --name-only` frequency) and import
  fan-in (grep). In real repos the load-bearing wall is often named `helpers.js`.
- **Running unknown code against prod on day one.** Symptom: an "audit" script mutates prod
  state, or hammers a rate limit, because you didn't know what it did yet. Correction: uat
  first, always; read the `fetch`/write paths for destructive calls (`delete`, `release`,
  `terminate`, `update`) before any prod run. See `security-baseline`.
- **Keeping the map in your head.** Symptom: next session (or the next model) repeats the
  entire recon. Correction: step 6 is not optional — it is the deliverable. The handbook
  exists because heads are lossy.
- **Assuming instead of flagging.** Symptom: "this webhook is probably unused" believed
  silently, then deleted in a later change; it was prod-critical. Correction: unverified
  beliefs get written down as assumptions with the word "ASSUMPTION" so they are findable.

## References

This skill is self-contained — the recon sequence above is the depth material.

Related skills: `project-bootstrap` (greenfield instead of inherited), `feature-extension`
(the change you'll make after recon), `debugging` (when you onboard because something is
broken), `git-workflow` (branch/PR conventions before your first push), `documentation`
(house format for the notes you write in step 6), `testing-and-validation` (using the test
suite as a correctness oracle), `observability-and-incidents` (finding logs/metrics for a
deployed system), `aws-cloud-ops` (uat/prod profile discipline), `react-frontend` /
`node-api` / `python-engineering` (house conventions to recognize while reading), and
`handbook` for the full index.
