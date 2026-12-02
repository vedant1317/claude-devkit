# Stack Selection — Decision Tables

Read this during `project-bootstrap` step 2. The house stacks are the default because the
rest of this handbook supports them deeply — but every table below includes the exits. Choose
by the project's scope block, then write one sentence of rationale per layer into the README.

## How to use these tables

For each layer, find the row matching your project's facts (from the v1 scope block). If two
rows match, the more specific one wins. If no row matches, you have an unusual project —
write down why and pick the closest, or ask the owner.

## Frontend

| Project fact | Choose | Why |
|---|---|---|
| Interactive UI: forms, dashboards, state that changes without reload | React 19 + Vite + Tailwind (house) | Handbook depth (`react-frontend`), fast dev loop, free Vercel hosting |
| Animations/transitions are a stated requirement | Add Framer Motion to the above | House library; don't hand-roll CSS keyframe systems |
| Mostly static content (docs, landing page, blog) with a few dynamic islands | Astro or plain HTML + a static host | A React SPA ships ~50–200KB of JS to render text; static sites are faster and cheaper to maintain |
| SEO-critical public pages with dynamic data (as of mid-2026) | Next.js or server-rendered templates | Client-only Vite SPAs render after JS loads; crawlers and link previews see an empty shell |
| No UI at all (pipeline, audit tool, cron job) | None. Do not build a UI "for later" | Terminal output + a summary file/email is v1; a UI is a separate scoped project |
| Internal tool, 1–3 users, tabular data | Still React+Vite, but consider one page, no router | Routing/state libraries for a single screen is scaffolding you'll maintain forever |

**When NOT house:** if the "does NOT" list includes interactivity, don't pay the SPA tax.

## API / backend

| Project fact | Choose | Why |
|---|---|---|
| JSON API for a React frontend, CRUD-shaped, I/O-bound | Node.js + Express (house) | Handbook depth (`node-api`), Render free tier, same language as frontend |
| Backend's main job is AWS calls, file processing, or data transformation | Python 3.11+ scripts/pipeline (house) | boto3 is the first-class AWS SDK; pipeline shape (fetch→parse→summarize) matches the work |
| Both a web API and heavy AWS work | Express API + a separate Python pipeline repo/dir | Mixing them couples deploy cadence; the API calls S3/queues for results instead |
| CPU-bound work (image processing, large parsing) inside a request path | Move it out of the request: queue + worker, or precompute | Node's event loop and Render's small instances both degrade badly under CPU load; see `performance-optimization` |
| LLM calls in the product | Either house backend + Anthropic SDK | Never call the Claude API from the browser (leaks the key); see `ai-llm-apps` |
| Realtime (chat, live collaboration) is core to v1 | Express + WebSockets is workable, but flag it | Render free tier sleeps and drops connections; this needs a hosting decision up front, see `deployment-cicd` |

## Database

| Project fact | Choose | Why |
|---|---|---|
| Document-shaped data: records read/written whole, few cross-entity joins | MongoDB Atlas + Mongoose (house) | Free tier, house depth (`database-design`), schema evolves with the app |
| Relational data: many-to-many, reporting queries joining 3+ entities, money/ledgers | Postgres (e.g., Neon/Supabase free tier as of mid-2026) | Faking joins with `$lookup` chains and app-side aggregation is the top source of MERN performance bugs |
| Data is append-only logs/metrics from a pipeline | Flat files (JSON/CSV) in S3 or the repo's `output/`, promoted to a DB only when queried repeatedly | A database you must host, secure, and migrate is a cost; a pipeline that writes files is restartable and diffable |
| Strict multi-document transactions are a core requirement | Postgres | Mongo has transactions, but if your design *centers* on them, the data is relational |
| Small config/lookup data (<100 rows, rarely changes) | A checked-in JSON file | Not everything needs a database |

**The test:** sketch the 3 most frequent queries from the scope block. If ≥2 of them join
across entities, that is relational data regardless of preference. See `database-design`.

## Hosting / deploy

| Project fact | Choose | Why |
|---|---|---|
| React static build | Vercel (house) | Free, git-push deploys, preview URLs per PR |
| Express API | Render (house) | Free tier acceptable for uat; note free instances sleep (~50s cold start as of mid-2026) — say so in the README |
| Prod API where cold starts are unacceptable | Render paid instance, or re-evaluate | Don't discover this at launch; it's in the scope conversation ("who uses it?") |
| Scheduled pipeline (audits, reports) | GitHub Actions cron (house) | Free, config lives in the repo, logs retained; see `deployment-cicd` |
| Pipeline needing >6h runtime or >2GB memory | EC2/ECS on AWS | GitHub Actions job limits; see `aws-cloud-ops` |
| Anything touching prod AWS | Named IAM role/profile with least privilege, never a personal key in CI | See `security-baseline` and `aws-cloud-ops` |

## Python vs. Node for tooling — the tiebreaker

For CLIs and automation where either would work:

- AWS involved at all → **Python + boto3**. Full stop; it is the house pattern and
  `aws-cloud-ops` assumes it.
- Tool exists to support a specific Node/React repo (codegen, build helper) → **Node**, so it
  shares the repo's toolchain and `package.json`.
- Data wrangling, text parsing, report generation → **Python**; stdlib (`csv`, `json`,
  `argparse`, `pathlib`) covers most of it with zero dependencies.

## When the answer is "no new project"

Before scaffolding anything, check:

- **A one-off task** (run once, keep the output): a single script in an existing repo's
  `scripts/` dir or even a documented shell one-liner. No venv ceremony, no new repo.
- **An extension of an existing system**: if the feature attaches to a project that already
  exists, that is `feature-extension`, not bootstrap. Creating a second repo that shares a
  database with the first is almost always wrong.
- **A SaaS already does it**: uptime checks, form collection, simple dashboards. Buying
  (often free tier) beats maintaining, unless the scope block says otherwise.

## Rationale template (copy into README)

```markdown
## Stack
- Frontend: React 19 + Vite + Tailwind — interactive dashboard, Vercel free tier, house stack.
- API: Express on Render — CRUD JSON API, I/O-bound, same language as frontend.
- DB: MongoDB Atlas — document-shaped (expenses read/written whole), top queries are single-entity.
- CI/Deploy: GitHub Actions → Vercel + Render on push to main.
- Rejected: Postgres (no multi-entity reporting in v1 scope); Next.js (no SEO requirement).
```

The "Rejected" line is not optional — it is what lets a successor re-open the decision when
the facts change, instead of cargo-culting it.
