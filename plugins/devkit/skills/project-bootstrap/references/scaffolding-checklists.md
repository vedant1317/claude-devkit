# Scaffolding Checklists

Read this during `project-bootstrap` steps 3–4. One section per house stack. Every file
content block is complete — copy it, don't reconstruct it from memory.

## Universal (every project, any stack)

Create these BEFORE the first code commit, in this order:

1. `README.md` — with the v1 scope block and stack rationale (templates in
   `project-bootstrap` SKILL.md and `documentation`).
2. `.gitignore` — stack-specific contents below.
3. `.env.example` — one line per env var, placeholder values, a comment per non-obvious var.
4. `git init` and commit these three files as the first commit.

Rules that apply everywhere:

- `.env.example` is committed; `.env` never is. Placeholder values must be obviously fake
  (`MONGODB_URI=mongodb+srv://<user>:<password>@<cluster>/<db>`) so a grep for real
  credential patterns stays clean.
- Every env var read anywhere in the code appears in `.env.example`. Enforce by convention:
  adding `process.env.X` / `os.environ["X"]` without updating `.env.example` is a review
  reject (see `code-review-standards`).
- Pin dependency versions: `package-lock.json` is committed; `requirements.txt` comes from
  `pip freeze`, not hand-written loose ranges.

## MERN app

### Layout

```
project/
├── client/                  # Vite React app
│   ├── src/
│   │   ├── components/
│   │   ├── pages/
│   │   ├── api.js           # single fetch wrapper reading VITE_API_URL
│   │   ├── App.jsx
│   │   └── main.jsx
│   ├── .env.example         # VITE_API_URL=http://localhost:3000
│   └── package.json
├── server/                  # Express API
│   ├── src/
│   │   ├── routes/          # one file per resource: expenses.js
│   │   ├── models/          # one file per Mongoose model: Expense.js
│   │   ├── middleware/
│   │   └── index.js         # app setup, mounts routes, starts listener
│   ├── .env.example
│   └── package.json
├── .github/workflows/ci.yml
├── .gitignore
└── README.md
```

Monorepo (client + server in one repo) is the house default for one-team apps: one PR
changes both sides, one README. Split repos only when deploy cadences must differ.

### Commands (as of mid-2026)

```bash
npm create vite@latest client -- --template react
cd client && npm install && npm install tailwindcss @tailwindcss/vite framer-motion
cd .. && mkdir -p server/src/{routes,models,middleware}
cd server && npm init -y && npm install express mongoose cors dotenv && npm install --save-dev nodemon
```

In `client/vite.config.js`, add the Tailwind plugin (`@tailwindcss/vite`) per its README, and
add `@import "tailwindcss";` to `src/index.css`. Do not install the old PostCSS toolchain —
Tailwind v4 (current as of mid-2026) uses the Vite plugin.

### Root `.gitignore`

```gitignore
node_modules/
dist/
build/
.env
.env.*
!.env.example
.DS_Store
*.log
coverage/
.vercel/
```

### `server/.env.example`

```bash
# MongoDB Atlas connection string — Database > Connect > Drivers
MONGODB_URI=mongodb+srv://<user>:<password>@<cluster>.mongodb.net/<dbname>
PORT=3000
# Comma-separated origins allowed by CORS; the deployed Vercel URL goes here in prod
CORS_ORIGINS=http://localhost:5173
```

### Walking-skeleton `server/src/index.js`

```javascript
import express from "express";
import mongoose from "mongoose";
import cors from "cors";
import "dotenv/config";

const app = express();
app.use(cors({ origin: process.env.CORS_ORIGINS.split(",") }));
app.use(express.json());

app.get("/api/health", async (_req, res) => {
  const dbState = mongoose.connection.readyState === 1 ? "up" : "down";
  res.json({ status: "ok", db: dbState });
});

await mongoose.connect(process.env.MONGODB_URI);
app.listen(process.env.PORT || 3000, () =>
  console.log(`API on :${process.env.PORT || 3000}`)
);
```

### Checklist

- [ ] `package.json` scripts: client `dev`/`build`; server `dev` (`nodemon src/index.js`),
      `start` (`node src/index.js`). Server `package.json` has `"type": "module"`.
- [ ] `client/src/api.js` is the ONLY place `VITE_API_URL` is read — one seam for the base URL.
- [ ] `/api/health` returns `{"status":"ok","db":"up"}` locally: `curl -s localhost:3000/api/health`.
- [ ] Atlas: dedicated DB user per environment; network access does NOT use 0.0.0.0/0 for
      prod (see `security-baseline`).
- [ ] Deployed per `deployment-cicd`: Vercel (root `client/`), Render (root `server/`,
      build `npm install`, start `npm start`), env vars set in both dashboards.
- [ ] CI workflow runs `npm ci && npm run build` for client and at least one smoke test for
      server on push (see `testing-and-validation`).

## Python CLI / pipeline

### Layout

```
my-tool/
├── my_tool/
│   ├── __init__.py
│   ├── __main__.py          # argparse entry: python -m my_tool
│   ├── config.py            # ALL env/profile/region reading lives here
│   ├── fetch.py             # talks to the outside world (boto3, requests)
│   ├── parse.py             # pure functions: raw dict in, clean records out
│   └── summarize.py         # pure functions: records in, report out
├── output/                  # gitignored; artifacts land here
├── tests/
│   └── test_parse.py        # parse/summarize are pure — test them first
├── .env.example
├── .gitignore
├── requirements.txt
└── README.md
```

Why this shape: `fetch` is the only module with side effects, so `parse` and `summarize`
are testable without AWS credentials, and a failed run can be resumed from saved raw output.
See `python-engineering` for the full pattern.

### Commands

```bash
mkdir -p my-tool/{my_tool,tests,output} && cd my-tool
python3 -m venv .venv && source .venv/bin/activate
pip install boto3 requests && pip freeze > requirements.txt
touch my_tool/__init__.py
```

### `.gitignore`

```gitignore
.venv/
__pycache__/
*.pyc
.env
!.env.example
output/
.DS_Store
*.log
.pytest_cache/
```

### `.env.example`

```bash
# Named AWS profile from ~/.aws/config — never raw keys in env files
AWS_PROFILE=uat-audit
AWS_REGION=ap-south-1
```

### Environment handling (uat/prod)

```python
# my_tool/config.py
import argparse, boto3

PROFILES = {"uat": "uat-audit", "prod": "prod-audit"}

def build_parser() -> argparse.ArgumentParser:
    p = argparse.ArgumentParser(prog="my-tool")
    p.add_argument("--env", choices=PROFILES, required=True)
    p.add_argument("--region", default="ap-south-1")
    return p

def session_for(env: str, region: str) -> boto3.Session:
    return boto3.Session(profile_name=PROFILES[env], region_name=region)
```

`--env` is required, not defaulted — a tool that silently defaults to prod is how audit
scripts cause incidents. See `aws-cloud-ops` for profile setup and least-privilege policies.

### Checklist

- [ ] Runs as `python -m my_tool --env uat` from a fresh venv built only from
      `requirements.txt`.
- [ ] `--help` output describes every flag (argparse gives this free — check it reads well).
- [ ] `fetch` writes raw responses to `output/raw-<date>.json` before parsing, so parse bugs
      don't force re-fetching (and re-paying API/rate-limit costs).
- [ ] `parse`/`summarize` import cleanly without AWS credentials present
      (`AWS_PROFILE= python -c "from my_tool import parse, summarize"`).
- [ ] One pytest exists and passes: `python -m pytest tests/ -q`.
- [ ] If scheduled: GitHub Actions cron workflow with OIDC role assumption, not long-lived
      keys in repo secrets (see `deployment-cicd` and `security-baseline`).
