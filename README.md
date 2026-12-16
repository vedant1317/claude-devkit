# claude-devkit

My personal Claude Code setup as a plugin marketplace: engineering handbook skills, safety hooks, agents, slash commands, rules and MCP servers, installable on any machine.

## Install

```bash
claude plugin marketplace add vedant1317/claude-devkit
claude plugin install devkit@claude-devkit
```

Optional, Lauren Tan's pstack: `claude plugin install pstack@claude-devkit` (then re-run `scripts/install-rules.sh`).

Local checkout instead of GitHub: `claude plugin marketplace add ~/claude-devkit`.
Update after pushing: `claude plugin marketplace update claude-devkit && claude plugin update devkit@claude-devkit`.

Prerequisite for PDF rendering checks (career-writer, compiled resume pages): `brew install poppler`.

After installing, move `~/.claude/skills` aside (e.g. `mv ~/.claude/skills ~/.claude/skills.bak`) so the same skills don't load twice.

**Optional cloud MCPs:** `claude plugin install devkit-cloud@claude-devkit`. Set these in your shell profile (never in the repo). The config uses `${VAR:-}` defaults, so an unset variable does not break the other servers; that server just fails to authenticate:

| Variable | Used by |
|---|---|
| `RENDER_API_KEY` | render |
| `MDB_MCP_CONNECTION_STRING` | mongodb |

**Rules** (plugins can't ship rules, so they are symlinked into `~/.claude/rules/` as `devkit-<name>.md`):

```bash
scripts/install-rules.sh             # install
scripts/install-rules.sh --uninstall # remove
```

Run it from the main checkout (`~/claude-devkit`), not a worktree: the symlinks are absolute.

## What's inside

### Autopilot: problem statement → deployed project

```
/devkit:autopilot <problem statement text | file | URL> [--yes] [--ship] [--thorough] [--dir <path>]
/devkit:autopilot --resume
```

A multi-agent build pipeline. Your main session is the orchestrator; it never writes product code.

```
intake ─► architect ─► reviewer(plan) ─► [you approve] ─► build loop ─► verify ─► [you approve] ─► ship ─► live checks
            PLAN.md + task graph            │                 ▲   │         │                  GitHub + deploy
                                            ▼                 │   ▼         ▼
                          up to 4 builders in parallel ──► reviewer(task) ──► merge     reviewer(final), project-auditor,
                          one git worktree per task      FIX → same builder, ≤3 rounds  acceptance-tester, ui-qa
                                                                                        findings → fix tasks → build loop
```

- **Deterministic state** in `skills/autopilot/scripts/taskgraph.py` (stdlib, tested): validates the plan, proves parallel tasks own disjoint files, schedules ready tasks, creates each task's worktree (outside the repo, in `<project>-worktrees/`) from the local integration branch, syncs it before merge, and refuses merges that are unreviewed, dirty, empty, waiting on dependencies or out of scope (renames included). Only `merge` can mark a task done.
- **Gates**, the only times it stops for you: intake questions, plan approval (`--yes` skips both), batched questions from blocked builders, ship approval (`--ship` pre-approves), secrets you must set yourself, and escalations after repeated failures.
- **Cost: lean by default.** Merges are gated by cheap deterministic checks (file-ownership scope, lint/typecheck/test/build run by the orchestrator). Agents default to Sonnet (architect inherits your model), reviewers run only on the foundation task and tasks the builder flags, fix rounds forward blocking issues only (max 2), and verify is one acceptance pass (+ ui-qa for UI) with one fix cycle. `--thorough` adds a plan review, a reviewer on every task, the project-auditor and final review, Opus agents, and up to 3 verify rounds.
- Run state lives in `<project>/.autopilot/` (git-excluded) with a journal, so `--resume` picks up after a restart. Existing repos are built on a `build/<slug>` worktree and shipped as a PR; your checkout is never touched.

### Writing and checking skills

Skills follow Matt Pocock's `writing-for-agents` method (vendored, MIT, see `THIRD_PARTY_NOTICES.md`): every always-loaded description is a **context pointer** that costs context on every turn, so skills are **user-invoked** (`disable-model-invocation: true`, zero context load) unless the model or another skill must reach them on its own, and bodies push branch-only material into `references/` behind pointers. Agents get skills two ways: `skills:` in the agent file preloads a skill's full content (model-invoked skills only; Claude Code silently skips user-invoked ones, verified with a canary test, and both `name` and `devkit:name` resolve), or the agent body points at a plain knowledge file it reads on the branch that needs it, which costs the main session nothing.

| Skill / command | Invoked by | Use it for |
|---|---|---|
| `devkit:writing-for-agents` | model | The rules: context pointers, the two loads, information hierarchy, completion criteria, leading words, pruning. Read before writing or editing any skill, agent, `CLAUDE.md`. |
| `/devkit:skill-evaluator [name\|path\|--all]` | you | Measure (`skill_stats.py`: invocation, size, pointers, negations, duplicates, always-loaded words) and grade skills against those rules; proposes fixes, changes nothing until you pick. |
| `/devkit:deletion-test <file> [sentences]` | you | Settle suspected no-ops by A/B: run the doc with and without the sentence on a probe task (≤3 suspects per run, Sonnet). |
| `/devkit:skill-climb [misses\|words\|skill]` | you | Hill climb descriptions: 84 fixed prompts score how often the right skill fires first in your real setup, then one change per measurement, kept or reverted. |
| `devkit:grilling` / `/devkit:grill-me` | model / you | Rounds of questions with recommended answers until the decision frontier is empty. |
| `/devkit:kickoff` → `/devkit:plan` | you | Stage 1 grills you on a problem statement and writes `DECISIONS.md`; stage 2 turns it into `PLAN.md`. |

### Skills (27, `plugins/devkit/skills/`)

Namespaced as `devkit:<name>`.

|  |  |  |  |
|---|---|---|---|
| `handbook` (router) | `project-bootstrap` | `codebase-onboarding` | `feature-extension` |
| `debugging` | `code-review-standards` | `testing-and-validation` | `security-baseline` |
| `git-workflow` | `deployment-cicd` | `node-api` | `react-frontend` |
| `python-engineering` | `database-design` | `aws-cloud-ops` | `ai-llm-apps` |
| `performance-optimization` | `refactoring-and-quality` | `observability-and-incidents` | `documentation` |
| `autopilot` (user-invoked only) | | | |

### Hooks (`plugins/devkit/hooks/`)

| Hook | Event | What it does |
|---|---|---|
| `protect_env.py` | PreToolUse (Read/Edit/MultiEdit/Write/Grep/Bash) | Blocks access to real `.env*` files; `.env.example`, `.sample`, `.template` stay allowed. |
| `no_ai_attribution.py` | PreToolUse (Bash) | Blocks git commits and PR text containing `Co-Authored-By` or "Generated with Claude Code" style attribution. |
| `prompt_secret_guard.py` | UserPromptSubmit | Blocks prompts that contain what looks like a secret (e.g. an `AKIA...` key). A blocked prompt is discarded, not sent: re-send it with `#allow-secret` added to send it anyway; rotate the secret if it was shared. |

### Agents (`plugins/devkit/agents/`)

| Agent (invoke as) | Use it for |
|---|---|
| `devkit:ui-qa` | Verify UI changes in the browser at 375/768/1440px, light/dark; read-only. |
| `devkit:project-auditor` | Real implementation status: working vs fake/placeholder vs untested; read-only. |
| `devkit:deploy-doctor` | Diagnose Vercel / Render / PythonAnywhere deploy problems; read-only. |
| `devkit:career-writer` | Tailor a resume or answer application questions from real projects; proposes edits only. |
| `devkit:architect` | Autopilot: problem statement → `PLAN.md` + validated task graph with disjoint file ownership. |
| `devkit:builder` | Autopilot: implement one task test-first in its own worktree; apply fix rounds. |
| `devkit:reviewer` | Autopilot: independent plan / task / final review, PASS or FIX with evidence; read-only. |
| `devkit:acceptance-tester` | Autopilot: run the demo script and acceptance criteria against the running app (local or live); read-only. |

### Commands (`plugins/devkit/commands/`)

| Command | What it does |
|---|---|
| `/devkit:preflight [base]` | Self-review the diff, scan for secrets, run tests, give a push verdict. |
| `/devkit:audit [path] [--write]` | Audit a project's real status via `project-auditor`. |
| `/devkit:apply <JD> [question]` | Match a job description to your best 2 projects; answer or draft an email via `career-writer`. |
| `/devkit:ship-repo [name] [--public]` | Create a private GitHub repo and push, with secret scan and no attribution. |
| `/devkit:kickoff <problem>` | Stage 1: grill me on a hackathon/college/internship task, then write `DECISIONS.md`. |
| `/devkit:plan [DECISIONS.md]` | Stage 2: turn `DECISIONS.md` into `PLAN.md` for approval. |
| `/devkit:handoff` | Write `PROGRESS.md` so the next session can resume. |
| `/devkit:study-notes <syllabus> [paper] [marks]` | Turn a syllabus and past papers into exam notes. |

### pstack (third-party plugin)

[pstack](https://github.com/cursor/plugins/tree/main/pstack) by Lauren Tan (MIT) installs from this marketplace as its own plugin, so its skills keep the paths they use to reach each other and never clash with devkit names. Nothing is copied here: `marketplace.json` pins upstream's Claude Code build to a reviewed commit. Almost every skill is user-invoked (`/pstack:poteto-mode`, `/pstack:interrogate`, …). The handbook's `references/pstack.md` says which to use when; `rules/pstack.md` lowers its model budget and makes it ask before pushing, opening PRs or messaging.

To update: read the upstream diff since the pinned `sha`, move `sha` to a commit with a newer pstack version (installs refresh only when the version changes), push, then `claude plugin marketplace update claude-devkit && claude plugin update pstack@claude-devkit`.

### Rules (8, `rules/`)

| File | Covers |
|---|---|
| `git-attribution.md` | No AI attribution in commits/PRs. |
| `handoff.md` | Read `PROGRESS.md` for context at start; resume only if asked; keep it current. |
| `pstack.md` | pstack's model budget, and asking before pushes, PRs, messages or large fan-outs. |
| `secrets.md` | Never echo, read or commit secrets. |
| `shared-repo.md` | Don't touch others' (other sessions/teammates) changes; no bare `git stash`; use worktrees. |
| `stack-frontend.md` | JS/TS conventions (scoped to `*.js/jsx/ts/tsx`). |
| `stack-python.md` | Python conventions (scoped to `*.py`, `pyproject.toml`). |
| `ui-taste.md` | No AI-looking UI; real hero visuals; purposeful motion. |

### MCP servers

| Plugin | Server | Notes |
|---|---|---|
| devkit | `context7` | Up-to-date library docs. |
| devkit-cloud | `vercel` | OAuth on first use. |
| devkit-cloud | `render` | Needs `RENDER_API_KEY`. |
| devkit-cloud | `mongodb` | `mongodb-mcp-server` pinned to `3.3.0`, `--readOnly`; needs `MDB_MCP_CONNECTION_STRING`. The pin does not auto-update: bump it manually in `plugins/devkit-cloud/.mcp.json`. |

## Adding things

- **Skill:** `plugins/devkit/skills/<name>/SKILL.md` with `name` + `description` frontmatter. Use `description: >-` for multi-line descriptions: an unquoted `: ` inside breaks the YAML and the description is silently dropped.
- **MCP server:** add an entry to the plugin's `.mcp.json`. Use `${ENV_VAR}` for tokens; never commit secrets.
- **Hook:** add to `plugins/devkit/hooks/hooks.json`; reference scripts via `${CLAUDE_PLUGIN_ROOT}`.
- Bump `version` in `plugin.json` and `marketplace.json`, then validate:

```bash
claude plugin validate plugins/devkit && claude plugin validate plugins/devkit-cloud && claude plugin validate .
```

## Testing

```bash
python3 -m unittest discover -s tests -v
```
