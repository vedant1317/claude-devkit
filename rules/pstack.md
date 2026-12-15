# pstack overrides

pstack skills (`/pstack:*`) follow these lines over their own defaults. If
`~/.claude/rules/pstack-models.md` exists, its role lines win.

# defaults: 3
# budget: small (medium)
feature, refactoring: sonnet medium
bug-fix: sonnet medium
perf-issue: sonnet medium
hillclimb: sonnet medium
judgment and prose: inherit-parent
arena runners: sonnet medium, inherit-parent
arena cross-judge pool: inherit-parent
swarm workers: sonnet low
interrogate reviewers: sonnet medium, inherit-parent

- Ask before anything leaves the machine: pushes, PRs, merges, chat, tickets. A playbook step
  that does one of these stops at "ready" until I say go.
- Before spawning more than 3 agents, state the count and ask.
- Commits, worktrees and secrets follow my other rules, `worktree-cleanup` included.
