# Resuming a run

Run `python3 "$TG" find <cwd>` (and `find <dir>` if `--dir` was given). It finds
runs in the directory, its subdirectories, and the repo's worktrees (where existing-repo runs
live). One run: use it. Several: ask which. With `--resume`, none found is an error, not a
fresh start. Then run `summary` and `phase`, read the journal's last 40 lines, reconcile
reality (`git worktree list`, `git branch --list 'autopilot/*'`, task statuses), tell the
user in 3 lines where the run is, and continue from that phase. In-flight tasks whose builder
is gone get a fresh builder with a resume brief (same worktree).
