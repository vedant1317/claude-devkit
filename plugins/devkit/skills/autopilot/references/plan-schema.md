# `.autopilot/plan.json` — schema and decomposition rules

The architect writes this file; afterwards only the orchestrator changes it, and only through
`taskgraph.py`. `taskgraph.py check` is the source of truth: a plan that fails `check` is not a plan.

## Example

```json
{
  "version": 1,
  "project": "campus-lost-found",
  "base_branch": "main",
  "phase": "plan",
  "commands": {
    "install": "npm ci && npm --prefix frontend ci && npm --prefix backend ci",
    "test": "npm --prefix frontend run test -- --run && npm --prefix backend test",
    "lint": "npm --prefix frontend run lint && npm --prefix backend run lint",
    "typecheck": "npm --prefix frontend run typecheck",
    "build": "npm --prefix frontend run build",
    "dev": "npm run dev",
    "e2e": null
  },
  "dev_url": "http://localhost:5173",
  "shared": ["package.json", "package-lock.json", "frontend/package.json", "frontend/package-lock.json",
             "backend/package.json", "backend/package-lock.json", ".env.example"],
  "deploy": { "target": "vercel+render", "notes": "frontend on Vercel, API on Render free tier" },
  "settings": { "mode": "lean", "max_fix_rounds": 2, "max_parallel": 4 },
  "tasks": [
    {
      "id": "T0",
      "title": "Walking skeleton: Vite+React frontend, Express API, health route, CI, launch.json",
      "kind": "scaffold",
      "depends_on": [],
      "owns": ["frontend/index.html", "frontend/vite.config.ts", "frontend/src/main.tsx", "frontend/src/App.tsx",
               "frontend/src/features/", "backend/src/app.js", "backend/src/server.js", "backend/src/routes/index.js",
               "shared/contracts/", ".github/", ".claude/launch.json", ".gitignore", "README.md"],
      "acceptance": [
        "`commands.install`, `commands.test`, `commands.lint` and `commands.build` all exit 0 from a clean clone",
        "GET /api/health returns 200 {\"ok\":true} and the frontend renders it on the home page",
        "shared/contracts/items.ts exports the Item type and the request/response types every later task uses",
        "each feature route in App.tsx renders a stub component from frontend/src/features/<feature>/index.tsx"
      ],
      "verify": "npm --prefix backend test && npm --prefix frontend run test -- --run",
      "ui": true,
      "status": "pending",
      "attempts": 0
    },
    {
      "id": "T1",
      "title": "Items API: create/list/search lost items with Mongo persistence and validation",
      "kind": "backend",
      "depends_on": ["T0"],
      "owns": ["backend/src/items/", "backend/tests/items/"],
      "acceptance": [
        "POST /api/items with a valid body returns 201 and the stored item; invalid bodies return 400 with field errors",
        "GET /api/items?q=<text> returns only items whose title or description contains <text>, newest first",
        "tests run against mongodb-memory-server, never a real cluster"
      ],
      "verify": "npm --prefix backend test -- items",
      "ui": false
    }
  ]
}
```

## Fields

| Field | Required | Meaning |
|---|---|---|
| `version` | yes | Always `1`. |
| `project` | yes | Short kebab-case name; becomes the repo name. |
| `base_branch` | for `start`/`merge` | Integration branch in the main checkout, usually `main`. |
| `phase` | no | `intake` `plan` `approved` `scaffold` `build` `verify` `ship` `done`. Set with `taskgraph.py phase`. |
| `commands.test` | yes | Runs the whole suite from the repo root, non-interactive, exits non-zero on failure. Never a watch mode. |
| `commands.*` | no | `install`, `lint`, `typecheck`, `build`, `dev`, `e2e`; `null` when not applicable. All run from the repo root. `install` respects lockfiles (`npm ci`, `uv sync --frozen`) and no command may leave tracked files modified or untracked files behind. |
| `dev_url` | if there is a UI or HTTP API | URL the dev server serves; must match `.claude/launch.json`. |
| `shared` | no | Files any task may edit (manifests, lockfiles, `.env.example`). Nobody owns them. Keep the list short. |
| `deploy.target` | no | `vercel`, `render`, `vercel+render`, `pythonanywhere`, `github-pages`, `none`, or another platform name. |
| `settings.mode` | no | `lean` (default) or `thorough`; see the cost table in SKILL.md. |
| `settings.max_fix_rounds` | no | Fix rounds per task before it fails (lean 2, thorough 3; script default 3). |
| `settings.max_parallel` | no | Builders running at once (default 4). |

Task fields: `id` (letters/digits/`-`/`_`, starts with a letter), `title`, `kind` (`scaffold`, `backend`,
`frontend`, `fullstack`, `data`, `infra`, `docs`, `fix`), `depends_on`, `owns`, `acceptance`, `verify`
(the narrowest command that proves this task), `ui` (true if it changes anything a user sees).
`status`, `attempts`, `branch`, `worktree`, `base_commit`, `merged_commit`, `notes`, `updated_at`
are written by `taskgraph.py`; the architect leaves them out (defaults: `pending`, `0`).

## Ownership rules (enforced by `check`)

- `owns` entries are repo-relative paths or globs. A path without wildcards also covers everything
  beneath it, so `backend/src/items/` and `backend/src/items` both mean the whole directory.
  `*` stays within one path segment, `**` spans segments. Brackets and parentheses are literal,
  so `app/items/[id]/` and `app/(marketing)/` work as written. Patterns that start with `**`
  or are a bare `*` are rejected as too broad.
- Every file a task creates must be in its `owns`, **including its tests** (`src/App.test.tsx`
  is not covered by `src/App.tsx`). Two tasks that run in sequence may both own the same file.
- **Two tasks that can run at the same time must not own overlapping paths.** If they need the
  same file, either make one depend on the other or redesign the seam (below).
- A task may edit only files matching its `owns` or the top-level `shared` list. `merge` refuses a
  branch that touches anything else.
- Nothing may own `.git/`, `.autopilot/` or `.claude/worktrees/`.

## How to decompose (quality rules for the architect)

1. **T0 is a walking skeleton**, not a pile of empty folders. It installs, builds, lints, runs one
   real end-to-end path (UI → API → storage if there is one) and has passing tests. It sets up
   CI (`.github/workflows/ci.yml` running install/lint/test/build), `.gitignore` (with `.env*`,
   `!.env.example`, `node_modules/`, `.venv/`, build output, coverage and test caches, so running
   any command leaves `git status` clean), `.env.example`, `.claude/launch.json` for the
   dev server, and `.autopilot/` in `.gitignore` (some tools read `.gitignore` but not
   `.git/info/exclude`). Task worktrees live outside the repo, so no tool needs to ignore them.
   Tests and dev servers must use ephemeral or configurable ports: several worktrees run test
   suites at the same time.
2. **Contracts before parallelism.** Anything two parallel tasks must agree on is written by an
   earlier task, usually T0, in a file nobody else owns, with exact names and signatures in
   PLAN.md's Contracts. Later tasks import it; they never redefine it. That includes:
   - API request/response shapes, DB schemas, shared types, event names, design tokens;
   - shared logic more than one task needs (a stats or formatting function), so it is not
     written twice in parallel;
   - **test infrastructure**: test setup (cleanup, timers, polyfills, animation handling),
     render/fixture helpers and their signatures. Parallel tasks cannot edit the setup, so it
     must decide every strategy up front ("use X", never "X or Y");
   - **the UI contract that tests query**: accessible names, roles, labels and headings that
     stubs and real components both honor, so a test written against a stub keeps passing
     when the real component replaces it.
3. **Pre-cut the seams.** Files every feature would touch (router, nav, app shell, route index,
   DI container) belong to T0, which registers a stub per feature in that feature's own directory.
   Each feature task then owns its directory and replaces its stub. A final wiring task that
   depends on all features is the fallback when stubs are impossible.
4. **Vertical over horizontal.** Prefer "search items (API + UI)" over "all APIs" then "all UIs"
   when one builder can hold it. Split a slice by layer only when it is too big for one builder.
5. **Size.** One task is one focused builder session: roughly 3–12 files and one coherent behavior.
   Fewer, solid tasks beat many thin ones; each task costs a full review cycle.
6. **Acceptance criteria are observable and testable**: inputs, outputs, status codes, what the
   user sees. "Works well", "is clean", "handles errors" are not criteria; "returns 400 with
   `{errors:{title}}` when title is empty" is. Every requirement in the problem statement maps to
   at least one criterion (PLAN.md's traceability table proves it).
7. **No placeholders by design.** If a feature needs an external service or secret, the task says
   how it is tested without one (mocked at the boundary, in-memory DB, recorded fixture) and which
   env var names go in `.env.example`.
8. **Width.** Maximize safe parallelism after T0: most plans should reach 3–5 tasks in the widest
   wave. A plan that is a single chain is a smell; re-cut the seams.
