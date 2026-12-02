# Shared repo safety

- Never discard, stash, reset, or commit changes you did not make.
- Never use bare `git stash`; the stash is shared across worktrees and sessions.
- If another session or teammate may be active, work in a git worktree.
- Ask before touching any file with uncommitted changes you did not author.
- Stage files explicitly by name. Avoid `git add -A` and `git add .`.
