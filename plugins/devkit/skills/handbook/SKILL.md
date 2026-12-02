---
name: handbook
description: The master index and quality charter for this engineering handbook. Use this skill FIRST at the start of any engineering session — before starting a new project, picking up an existing one, debugging, adding a feature, reviewing, or deploying — to route to the right specialized skill(s) and to know the quality bar the work must meet. Also use it whenever you are unsure which skill applies, when a task spans multiple domains, or when asked "how should I approach X" for any software task.
---

# Handbook — Start Here

## Purpose

This handbook replaces a retiring senior architect. Every skill in it transfers a piece of
that architect's judgment. This skill is the router: given any task, it tells you which
skills to load, in what order, and what standard the finished work must meet. Load the
routed skills before doing the work, not after it goes wrong.

## The standard (applies to every task, no exceptions)

Work is done when all of these hold — not when the code "seems to work":

1. **It runs.** You executed the code path you changed, in the closest available
   environment to where it will actually run, and observed the correct behavior.
2. **It's tested.** Regressions in the changed behavior would be caught by an automated
   test or, where that's not feasible, a written manual check (see `testing-and-validation`).
3. **It's reviewed.** You made a self-review pass with the `code-review-standards`
   severity order: correctness → security → data safety → contracts → readability.
4. **It's safe.** No secrets in code or git, inputs validated at boundaries, destructive
   operations guarded (see `security-baseline`).
5. **It's honest.** Commit messages, docs, and your report to the user state what was
   actually done and verified — including what wasn't.
6. **It's scoped.** You built what was asked. Adjacent problems you noticed are written
   down, not silently "fixed".

If a smaller model or junior engineer cannot check one of these boxes, the correct output
is to say so explicitly — a flagged gap is professional; a silent one is not.

## Workflow

1. Name the situation (table below) and the domain(s) the work touches.
2. Load the matched skills — 2–3 at most — and follow their workflows.
3. Before reporting done, run this skill's Definition of done.

### Route by situation

| You are about to… | Load these skills, in order |
|---|---|
| Start a brand-new project | `project-bootstrap`, then the domain skill(s) for the stack |
| Work on a codebase you don't know | `codebase-onboarding` first, always |
| Fix a bug | `debugging`, plus the domain skill where the bug lives |
| Add/change a feature | `feature-extension`, plus domain skill(s) |
| Write or improve tests | `testing-and-validation` |
| Review code (yours or others') | `code-review-standards` |
| Clean up / restructure code | `refactoring-and-quality` |
| Commit, branch, PR, undo a git mistake | `git-workflow` |
| Ship to production / set up CI | `deployment-cicd`, then `observability-and-incidents` |
| Respond to "production is down" | `observability-and-incidents` (triage section) immediately |
| Harden or audit security | `security-baseline` |
| Make something faster | `performance-optimization` |
| Write README/ADR/runbook/CLAUDE.md | `documentation` |
| Take an existing project "to perfection" | See the maturity ladder below |

### Route by domain

| The work touches… | Domain skill |
|---|---|
| React / Vite / Tailwind / UI | `react-frontend` |
| Express / Node APIs | `node-api` |
| MongoDB, SQL, schemas, migrations | `database-design` |
| Python scripts, pipelines, CLIs | `python-engineering` |
| AWS, boto3, IAM, CloudTrail, cloud cost | `aws-cloud-ops` |
| Vercel, Render, GitHub Actions, Atlas setup | `deployment-cicd` |
| LLM features, agents, RAG, MCP, Claude API | `ai-llm-apps` |

Load at most 2–3 skills for a task. The process skill tells you *how* to proceed; the
domain skill tells you *what good looks like* in that stack. If a task matches nothing,
apply the standard above plus the nearest domain skill, and note the gap so a new skill
can be authored (see CONTRIBUTING.md in this repo).

## The maturity ladder ("take this project to perfection")

When asked to raise an existing project to professional standard, do these in order —
each level is worthless without the ones before it:

1. **Runs from a clean clone** — README steps work on a fresh machine (`documentation`,
   `project-bootstrap` repo-hygiene checklist).
2. **Secrets and safety** — nothing sensitive in git, boundaries validated
   (`security-baseline`).
3. **Verification exists** — core paths covered by tests + CI runs them
   (`testing-and-validation`, `deployment-cicd`).
4. **Deploys reproducibly** — one documented command/pipeline, rollback known
   (`deployment-cicd`).
5. **Observable** — you can tell from logs/health checks whether prod is healthy
   (`observability-and-incidents`).
6. **Maintainable** — structure follows the domain skill's layout, no known
   load-bearing hacks without a written note (`refactoring-and-quality`).

Assess all six first, report the gaps, then fix in order. Do not polish level 6 while
level 2 is failing.

## Definition of done

Before any task is reported complete, whichever skills were loaded:

- [ ] The right skills were routed and actually read (not just matched).
- [ ] All six criteria in "The standard" above hold — ran it, tested it, self-reviewed
      it, safe, honest, scoped.
- [ ] Anything that could NOT be verified is named explicitly in the report.
- [ ] Gaps this handbook didn't cover are noted (so a new skill can be authored).

## Failure modes

- **Skipping the router.** Diving into code with no skill loaded reproduces exactly the
  junior behavior this handbook exists to prevent. The 30 seconds of routing is the point.
- **Loading everything.** Ten skills in context helps nothing; pick the 2–3 that match.
- **Treating the standard as aspirational.** The six done-criteria are the merge bar,
  not extra credit. When time forces a cut, cut scope, not verification — and say so.
- **Silent scope creep.** "While I was in there I also…" is how working systems break.
  Note it, don't do it.

## References

None — this skill is intentionally self-contained. The repo's CONTRIBUTING.md defines
how to author new skills when a gap is found.
