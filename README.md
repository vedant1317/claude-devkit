# claude-devkit

My personal Claude Code setup as a plugin marketplace: one `git clone`-free install that gives any machine my engineering handbook skills, safety hooks, slash commands and MCP servers.

## Install

```bash
claude plugin marketplace add vedant1317/claude-devkit
claude plugin install devkit@claude-devkit
```

Local checkout instead of GitHub: `claude plugin marketplace add ~/claude-devkit`.

Update after pushing changes: `claude plugin marketplace update claude-devkit && claude plugin update devkit@claude-devkit`.

## What's inside (`plugins/devkit/`)

| Part | Path | What it does |
|---|---|---|
| Skills (20) | `skills/` | Engineering handbook: `handbook` (router), `project-bootstrap`, `codebase-onboarding`, `feature-extension`, `debugging`, `code-review-standards`, `testing-and-validation`, `security-baseline`, `git-workflow`, `deployment-cicd`, `node-api`, `react-frontend`, `python-engineering`, `database-design`, `aws-cloud-ops`, `ai-llm-apps`, `performance-optimization`, `refactoring-and-quality`, `observability-and-incidents`, `documentation`. Plugin skills are namespaced, e.g. `devkit:debugging`. |
| Command | `commands/preflight.md` | `/devkit:preflight [base]` — self-review the diff, scan for secrets, run tests, give a push verdict. |
| Hook | `hooks/protect_env.py` | Blocks Read/Edit/Write/Grep/Bash on real `.env*` files (`.env.example`, `.sample`, `.template` stay allowed). |
| MCP | `.mcp.json` | `context7` — up-to-date library docs. |

## Adding things

- **Skill:** `plugins/devkit/skills/<name>/SKILL.md` with `name` + `description` frontmatter. Use `description: >-` for multi-line descriptions — an unquoted `: ` inside breaks the YAML and the description is silently dropped.
- **MCP server:** add an entry to `plugins/devkit/.mcp.json`. Use `${ENV_VAR}` for tokens; never commit secrets.
- **Hook:** add to `plugins/devkit/hooks/hooks.json`; reference scripts via `${CLAUDE_PLUGIN_ROOT}`.
- Bump `version` in `plugin.json` and `marketplace.json`, then check with:

```bash
claude plugin validate plugins/devkit && claude plugin validate .
```

## Testing the hook

```bash
echo '{"tool_name":"Bash","tool_input":{"command":"cat .env"}}' | python3 plugins/devkit/hooks/protect_env.py; echo "exit=$?"   # expect 2
```
