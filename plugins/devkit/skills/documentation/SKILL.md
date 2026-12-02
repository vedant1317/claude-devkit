---
name: documentation
description: Write docs that survive their author — READMEs that get a stranger running in 10
  minutes, one-page ADRs that preserve why decisions were made, runbooks for operational tasks,
  and CLAUDE.md files that make AI sessions effective. Use when writing or updating any README,
  architecture notes, setup guide, runbook, CLAUDE.md/agent context file, or when finishing a
  feature that changed setup/behavior (docs update is part of the change), or when a project is
  being handed off, open-sourced, or "documented properly".
---

# Documentation

## Purpose

Documentation is the only part of a project that talks to the successor directly. This
skill produces the four documents that actually get read, keeps them honest, and stops
you writing the ones nobody reads. The test for every document: *a competent stranger
with zero context can act on it without asking anyone.*

## The standard

- **Four documents matter.** README (get running + what is this), ADRs (why it's built
  this way), runbooks (how to operate it), CLAUDE.md (context for AI sessions). Anything
  else must justify its maintenance cost.
- **Docs are part of the change.** A PR that alters setup, env vars, endpoints, or
  operational behavior updates the affected doc *in the same PR* — that is the only
  mechanism that keeps docs true. A doc that lies is worse than no doc: readers trust
  it, act on it, and fail in confusing ways.
- **Write for zero context.** No "as usual", no "the standard way", no unexplained
  internal names. Every command copy-pasteable, every path real.
- **Code explains how; docs explain why and how-to-operate.** If you're documenting
  what a function does line-by-line, the fix is clearer code (`refactoring-and-quality`),
  not more prose.

## Workflow

### 1. README — the front door

Test it by following it, literally, on a machine (or clean clone) that hasn't run the
project. Every failed step is a bug in the README. Skeleton:

```markdown
# Project Name
One or two sentences: what it is and who/what it's for.

## Stack
Bullets: runtime + framework + DB + where it's deployed. (Orientation, not a full inventory.)

## Local development
### Prerequisites        ← versions: "Node 18+", "Python 3.11+", "a MongoDB Atlas URI"
### Setup                ← numbered, copy-pasteable, includes `cp .env.example .env` and
                           what each env var is / where to get it
### Run                  ← the command(s), the ports, what "working" looks like
                           ("open http://localhost:5173, you should see …")

## Deployment
Where each piece runs and how a deploy happens ("push to main → Vercel deploys client,
Render deploys server"). Link the runbook for anything multi-step.

## Project structure     ← only the top level, only if it isn't obvious
```

The portfolio README's live-data table (`/api/github` → GitHub repos, cached 1h) is a
good house example: it documents the *behavioral surface* — the things a maintainer
would otherwise discover by surprise.

### 2. ADRs — why it's built this way

One page per significant decision, in `docs/adr/NNN-title.md`. Write one whenever you
chose between real alternatives and the reasons aren't visible in the code: picking
Render over Railway, embedding vs referencing a Mongo relation, in-memory cache vs Redis.

```markdown
# ADR 003: In-memory cache for external API responses
Date: 2026-07-07    Status: accepted

## Context
GitHub/LeetCode APIs rate-limit; portfolio traffic is tiny; Render free tier = 1 instance.

## Decision
Cache in-process (Map + TTL 1h). No Redis.

## Consequences
+ Zero infra, zero cost, restarts clear cache (acceptable: data is decorative).
- Breaks silently if we ever scale to 2+ instances — revisit then.

## Rejected
Redis (infra + cost for no current benefit), no cache (rate-limit errors on traffic spikes).
```

The **Rejected** section is the payload: it's what stops a successor from "improving"
the system into a previously-rejected design, and what lets them re-open the decision
legitimately when the context line stops being true. ADRs are append-only — a reversed
decision gets a new ADR that supersedes the old one (mark old as `superseded by 007`),
preserving the history of thought.

### 3. Runbooks — how to operate it

One file per operational task in `docs/runbooks/`: deploy, rollback, rotate a secret,
restore a DB backup, respond to the site being down. Format: preconditions → numbered
steps with exact commands → how to verify success → what to do if a step fails.
A runbook is due whenever you find yourself doing (or explaining) an operational task
the second time. `observability-and-incidents` owns the incident-specific ones;
`deployment-cicd` the deploy/rollback ones — this skill owns the format.

The runbook test: could it be followed **at 2am, by someone panicking**? Short
sentences, exact commands, no decisions left to the reader that the author could have
made for them.

### 4. CLAUDE.md — context for AI sessions

The highest-leverage doc for this handbook's purpose (cheaper sessions carrying the
project). Keep it in the repo root. Contents, in order of value:

```markdown
# CLAUDE.md
## What this is
One paragraph: purpose, stack, deploy targets.

## Commands
dev: `npm run dev` (client :5173, server :5001)    test: `npm test`
lint: `npx eslint .`                                deploy: push to main (auto)

## Architecture notes
- The 3–6 facts a session would otherwise burn tokens rediscovering:
  "server/ proxies+caches external APIs (1h TTL, in-memory — single instance only)",
  "contact form falls back to in-memory storage when MONGODB_URI unset".

## Conventions
- Errors: route handlers call next(err); central middleware responds.
- New features: one route file per resource under server/routes/.

## Boundaries
- Never commit .env; uat/prod split matters (audit scripts default to uat);
  don't run the eip cleanup script with --apply without human confirmation.
```

Keep it under ~100 lines: it's loaded into every session, so every line taxes every
future prompt. Facts that change often don't belong (they'll rot); pointers do.

### 5. Keeping docs honest

- In every PR self-review (`code-review-standards`), ask: *does this diff invalidate
  any doc?* Changed an env var → README. Changed deploy → runbook. Changed a
  convention → CLAUDE.md.
- When you catch a doc lying, fixing it is in-scope for any task, always — a false doc
  is a live hazard, not a nice-to-have. (This is the one standing exception to
  `feature-extension`'s scope rule.)
- Delete docs that no longer pay rent. A stale doc's maintenance cost is other
  people's misplaced trust.

## Definition of done

- [ ] README followed top-to-bottom on a clean clone; every step worked.
- [ ] Every non-obvious decision made in this change has an ADR (or extends one).
- [ ] Any operational procedure introduced/changed has a runbook with exact commands.
- [ ] CLAUDE.md still true after this change; still under ~100 lines.
- [ ] No doc anywhere in the repo now contradicts this change.

## Failure modes

- **The aspirational README.** Symptom: documents the setup the author *meant* to have
  ("just run docker compose up" — there is no compose file). Correction: the clean-clone
  test; docs describe what is, not what's planned (plans go in ADRs as `proposed`).
- **Novel-length architecture doc, empty README.** Symptom: 3000 words on layered
  architecture; the setup section says "TODO". Correction: the four-docs priority is
  strict — README first, always.
- **Comments as documentation.** Symptom: `// increment counter` above `count++`, while
  the *reason* the counter exists is written nowhere. Correction: code comments carry
  constraints the code can't show ("GitHub API silently caps at 100/page"); everything
  else goes in ADRs or clearer code.
- **The unversioned doc dump.** Symptom: setup notes in Notion/Google Docs, drifting
  freely from the repo. Correction: docs that describe the code live in the repo, in
  the PR, in review — same lifecycle or they diverge.
- **CLAUDE.md as junk drawer.** Symptom: 400 lines of pasted session transcripts and
  stale TODOs; sessions get slower and *worse*. Correction: it's a curated index of
  load-bearing facts, pruned like code.

## References

None bundled — the templates above are the deliverable. Closest companions:
`project-bootstrap` (README exists from day one), `codebase-onboarding` (write down
what you learned — that's this skill), `observability-and-incidents` (postmortem and
incident runbook formats), `deployment-cicd` (deploy/rollback runbooks),
`code-review-standards` (docs check in self-review).
