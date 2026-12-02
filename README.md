# claude-devkit

My personal Claude Code setup as a plugin marketplace: engineering handbook skills, safety hooks, agents, slash commands, rules and MCP servers, installable on any machine.

## Install

```bash
claude plugin marketplace add vedant1317/claude-devkit
claude plugin install devkit@claude-devkit
```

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

### Skills (20, `plugins/devkit/skills/`)

Namespaced as `devkit:<name>`.

|  |  |  |  |
|---|---|---|---|
| `handbook` (router) | `project-bootstrap` | `codebase-onboarding` | `feature-extension` |
| `debugging` | `code-review-standards` | `testing-and-validation` | `security-baseline` |
| `git-workflow` | `deployment-cicd` | `node-api` | `react-frontend` |
| `python-engineering` | `database-design` | `aws-cloud-ops` | `ai-llm-apps` |
| `performance-optimization` | `refactoring-and-quality` | `observability-and-incidents` | `documentation` |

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

### Commands (`plugins/devkit/commands/`)

| Command | What it does |
|---|---|
| `/devkit:preflight [base]` | Self-review the diff, scan for secrets, run tests, give a push verdict. |
| `/devkit:audit [path] [--write]` | Audit a project's real status via `project-auditor`. |
| `/devkit:apply <JD> [question]` | Match a job description to your best 2 projects; answer or draft an email via `career-writer`. |
| `/devkit:ship-repo [name] [--public]` | Create a private GitHub repo and push, with secret scan and no attribution. |
| `/devkit:kickoff <problem>` | Clarify a hackathon/college/internship task, then write `PLAN.md`. |
| `/devkit:handoff` | Write `PROGRESS.md` so the next session can resume. |
| `/devkit:study-notes <syllabus> [paper] [marks]` | Turn a syllabus and past papers into exam notes. |

### Rules (7, `rules/`)

| File | Covers |
|---|---|
| `git-attribution.md` | No AI attribution in commits/PRs. |
| `handoff.md` | Read `PROGRESS.md` for context at start; resume only if asked; keep it current. |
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
