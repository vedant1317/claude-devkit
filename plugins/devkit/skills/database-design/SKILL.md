---
name: database-design
description: Data modeling and safe data operations — MongoDB schema design (embed vs
  reference, indexes from real queries), when SQL is the right call and its fundamentals,
  migrations that don't strand old data, backups that restore, and connection handling.
  Use whenever creating or changing a schema/model/collection/table, adding a field,
  writing a Mongoose schema, choosing a database, fixing slow queries, planning a
  migration, or doing anything that touches stored production data — even "just add a
  field to the user model".
---

# Database Design

## Purpose

The database outlives every rewrite of the code around it — data mistakes are the
hardest to undo. This skill covers modeling data from query patterns, changing schemas
without stranding old records, and the operational floor (indexes, backups, connections)
below which production apps break in slow motion.

## The standard

- Schemas are designed **from the queries the app actually runs**, not from an
  entity-relationship diagram of the real world.
- Every schema change is **additive-first**: old documents/rows remain readable at
  every deploy step. Destructive changes (drop, rename, retype) happen only after the
  code no longer reads the old shape — and after a verified backup.
- Indexes exist **because a real query needed one** (proven with `explain()`/`EXPLAIN`),
  not speculatively. Unused indexes cost every write.
- A backup that has **never been restored is not a backup** — it's a hope.
- Production data is never used for testing, and never mutated by hand without a
  runbook and a just-taken backup.

## Workflow

### 1. Choosing the database (new project / new component)

Default honestly, not fashionably:

- **MongoDB (house default)** when: document-shaped data read mostly whole (a portfolio
  message, an audit report), schema still evolving fast, single-app ownership of the
  data, and relations are shallow. The free Atlas M0 + Mongoose is the house pattern.
- **SQL (Postgres)** when any of these are true: multiple entities reference each other
  and you query across them (joins), you need multi-record invariants (transactions
  beyond a single document — orders/payments/inventory), reporting/aggregation is a
  primary use, or several apps/teams share the data. Fighting Mongo to fake joins and
  transactions is strictly worse than learning SQL — see `references/sql-fundamentals.md`.
- **Neither** when: the data is a config file (< a few thousand records, single writer)
  — a JSON file or SQLite beats a network database. The arcon pipeline's JSON-files-per-
  stage is correct design, not a missing database (`python-engineering`).

Record the choice and rejected options as an ADR (`documentation`).

### 2. Model from queries (MongoDB)

Write the top 5 queries/screens first ("load a page of messages newest-first",
"count unread", "show one user with their settings"). Then shape documents so each
hot query is one round-trip:

- **Embed** when the child is read with the parent, bounded in count, and owned by it
  (message.replies, user.preferences).
- **Reference** when the child is queried independently, unbounded, or shared
  (user → posts at scale; anything append-forever).
- The killer question for embedding: *can this array grow without limit?* Unbounded
  arrays hit the 16MB document cap and slow every read of the parent. If yes → reference.

Mongoose schemas carry the validation the DB won't: `required`, `enum`, `trim`,
`maxlength`, and a `schemaVersion` field from day one (it costs nothing now and makes
future migrations tractable). Patterns and worked examples: `references/mongo-patterns.md`.

### 3. Indexes — from evidence

```js
// In mongosh / a script, on the real (or realistic) dataset:
db.messages.find({ read: false }).sort({ createdAt: -1 }).explain("executionStats")
// COLLSCAN + docsExamined >> nReturned  → you need an index
db.messages.createIndex({ read: 1, createdAt: -1 })   // equality field first, then sort field
```

Rules that cover most cases: compound index fields ordered equality → sort → range
("ESR"); an index on `{a: 1, b: 1}` also serves queries on `{a}` alone (drop the
redundant single-field index); `unique: true` for natural keys (email) — enforced by
the DB, not by application checks, because two concurrent requests will race any
app-level check.

### 4. Migrations — additive first, always

Every schema change ships in phases so that at no moment does deployed code meet data
it can't read:

1. **Expand**: add the new field/collection alongside the old. New code writes both
   (or defaults on read: `doc.status ?? "active"`). Old documents untouched, old code
   still works — deploy is risk-free and instantly revertable.
2. **Backfill**: a script (idempotent, batched, logged, dry-run flag — see
   `aws-cloud-ops` §read-only-by-default for the same discipline) fills the new field
   on old records. Run on uat first; verify counts before prod.
3. **Contract**: only after all code reads the new shape and backfill is verified,
   remove old-field writes; later, drop the old field. This step is weeks after step 1,
   not minutes.

Renames and retypes are always expand+contract, never in-place. In SQL the same
phases apply via `ALTER TABLE ADD COLUMN` (cheap) → backfill → `DROP COLUMN`.

### 5. Backups and restore

- Atlas M0 has **no automated backups** (as of early 2026) — schedule `mongodump` from
  GitHub Actions (cron) to object storage, or upgrade the tier for real point-in-time
  restore. Know which one your project has *before* you need it.
- Quarterly (and before any contract-phase migration): actually restore to a scratch
  cluster/db and run the app against it. `mongorestore --uri "$SCRATCH_URI" dump/`.
  The restore drill is the backup.
- Before any manual prod mutation: `mongodump` first, write the exact commands in a
  runbook, have the rollback command ready (`observability-and-incidents`).

### 6. Connections

- One client/connection pool per process, created at boot, reused everywhere — never
  per-request connections (Atlas M0 caps at 500 connections as of early 2026; serverless platforms that
  spawn per-request will exhaust it — cache the client across invocations).
- Fail fast and loud at boot if the DB is unreachable or the URI is unset — unless a
  degraded mode is a *designed* feature (the portfolio's in-memory contact-form
  fallback is deliberate and documented; an accidental silent fallback is a data-loss
  bug).
- Timeouts set explicitly (`serverSelectionTimeoutMS: 5000`) so a dead DB produces a
  clear error in seconds, not a 30s hang (`debugging`).

## Definition of done

- [ ] Schema decisions trace to written query patterns; embed/reference choice passes
      the unbounded-array question.
- [ ] Every new index justified by an `explain()` before/after; no speculative indexes.
- [ ] Schema change shipped expand-first; old documents verified to still load
      (test with a pre-change document, not just fresh fixtures).
- [ ] Backfill script is idempotent, has a dry-run mode, and was run on uat first.
- [ ] A restore has been performed on this project at least once; the command is in a
      runbook.
- [ ] No credentials in code; URI from env; pool created once at boot with explicit
      timeouts.

## Failure modes

- **Modeling the world instead of the queries.** Symptom: six normalized-style Mongo
  collections and every page does four round-trips with manual joins. Correction:
  step 2 — queries first; embed what's read together.
- **The unbounded embed.** Symptom: `user.loginEvents` array grows forever; a year in,
  loading any user is slow and one hits the 16MB cap. Correction: append-forever data
  is always its own collection.
- **In-place rename.** Symptom: renamed `name` → `fullName` in the schema, deployed;
  every pre-existing document now shows blank names (old field ignored, new field
  absent). Correction: expand/backfill/contract — step 4, no exceptions.
- **App-level uniqueness.** Symptom: "check if email exists, then insert" — two
  concurrent signups both pass the check; duplicate accounts. Correction: unique index;
  the DB is the only serialization point.
- **The untested backup.** Symptom: incident day, the dump exists, `mongorestore` fails
  on an option nobody ever ran, downtime becomes data loss. Correction: step 5's
  restore drill.
- **Testing against prod.** Symptom: "I'll just quickly check on the prod DB" →
  a mistyped `updateMany` with no filter. Correction: prod access is read-only by
  default; mutations go through runbook + backup + review, or better, a script that
  was tested on uat.

## References

- `references/mongo-patterns.md` — worked Mongoose schemas (embed and reference
  versions of the same data), pagination done right, schema-versioning and read-repair
  code, aggregation basics. Read when implementing.
- `references/sql-fundamentals.md` — pragmatic SQL for when Mongo is the wrong call:
  normalization to 3NF without religion, keys/constraints/joins, transactions,
  parameterized queries. Read before your first SQL schema.

Closest companions: `feature-extension` (dual-shape reads during changes), `node-api`
(where models live in the layout), `security-baseline` (injection, least-privilege DB
users), `performance-optimization` (query profiling), `deployment-cicd` (Atlas setup),
`observability-and-incidents` (backup/restore runbooks).
