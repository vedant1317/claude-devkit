# Shared repo safety

- Never discard, stash, reset, or commit changes made by another session or teammate. Work the user asks you to commit is fine to commit.
- Never use bare `git stash`; the stash is shared across worktrees and sessions.
- If another session or teammate may be active, work in a git worktree.
- Ask before touching any file with uncommitted changes you did not author.
- Prefer staging files explicitly by name. When the user asks to commit or publish everything, show `git status --short` first, then `git add -A` is fine.
