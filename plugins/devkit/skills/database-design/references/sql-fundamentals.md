# SQL Fundamentals — for when Mongo is the wrong call

Companion to `database-design` SKILL.md §1. Read this before your first relational
schema. Examples are Postgres (the default SQL choice as of 2026; SQLite for
single-process/local tools).

## 1. When you're here

You chose SQL because: entities reference each other and you query across them; you
need invariants spanning multiple records (money, inventory, bookings); reporting is a
first-class need; or multiple apps share the data. If none of those are true, go back
to Mongo or SQLite — don't do SQL for résumé reasons either.

## 2. Normalization, pragmatically

Third normal form in one sentence: **every fact is stored exactly once, keyed by the
thing it's a fact about.**

```sql
-- Wrong: order rows repeat customer facts; updating an email means updating N rows,
-- and the same customer can drift into two spellings.
CREATE TABLE orders (
  id SERIAL PRIMARY KEY,
  customer_email TEXT,
  customer_name  TEXT,
  total_cents    INTEGER
);

-- Right: one fact, one place.
CREATE TABLE customers (
  id    SERIAL PRIMARY KEY,
  email TEXT NOT NULL UNIQUE,
  name  TEXT NOT NULL
);
CREATE TABLE orders (
  id          SERIAL PRIMARY KEY,
  customer_id INTEGER NOT NULL REFERENCES customers(id),
  total_cents INTEGER NOT NULL CHECK (total_cents >= 0),
  created_at  TIMESTAMPTZ NOT NULL DEFAULT now()
);
```

Denormalize (copy a fact) only deliberately, for a measured read-path win, with a note
on how it's kept in sync. Price-at-time-of-order is not denormalization — it's a
historical fact and *belongs* on the order row.

## 3. Constraints are the schema's tests

Let the database enforce what must always be true — it's the only component that sees
every write:

- `NOT NULL` on everything that isn't genuinely optional.
- `UNIQUE` for natural keys (email, slug) — never app-level check-then-insert (races).
- `REFERENCES` (foreign keys) always; decide deletion behavior explicitly:
  `ON DELETE CASCADE` (children die with parent) vs `RESTRICT` (block deletion) —
  choose per relation, don't default silently.
- `CHECK` for domain rules (`quantity > 0`, `status IN (...)` or better, an enum type).

## 4. Joins — the reason you're here

```sql
-- Each customer's order count and lifetime value, biggest spenders first
SELECT c.id, c.email,
       COUNT(o.id)                       AS order_count,
       COALESCE(SUM(o.total_cents), 0)   AS lifetime_cents
FROM customers c
LEFT JOIN orders o ON o.customer_id = c.id
GROUP BY c.id, c.email
ORDER BY lifetime_cents DESC
LIMIT 20;
```

`LEFT JOIN` keeps customers with zero orders; `INNER JOIN` would drop them — the most
common silent-wrong-result bug in reporting queries. When a query misbehaves, run
`EXPLAIN ANALYZE` (the SQL sibling of Mongo's `explain()`): sequential scans on big
tables → index the join/filter columns (`CREATE INDEX ON orders (customer_id);` —
Postgres does not auto-index FK columns).

## 5. Transactions

Multi-statement invariants get a transaction — all-or-nothing:

```sql
BEGIN;
UPDATE accounts SET balance_cents = balance_cents - 5000 WHERE id = 1;
UPDATE accounts SET balance_cents = balance_cents + 5000 WHERE id = 2;
COMMIT;   -- crash before COMMIT = neither happened
```

In application code, use the driver's transaction API and keep transactions short —
no network calls to third parties inside a transaction (locks are held the whole time).

## 6. Parameterized queries — no exceptions

```js
// Node 'pg'. NEVER template user input into SQL — that is SQL injection.
const { rows } = await pool.query(
  "SELECT * FROM customers WHERE email = $1", [req.body.email]
);
```

Same rule as Mongo query-object injection (`security-baseline`): user input is data,
never query text. This rule has no "but I sanitized it" escape hatch.

## 7. Migrations

Same expand → backfill → contract phasing as SKILL.md §4, with a migration tool that
numbers and records applied migrations (e.g., `node-pg-migrate`, `dbmate`, Prisma
Migrate — pick one, as of 2026 all are fine; the discipline matters, the tool doesn't).
Rules: migrations are append-only files in git, run automatically before deploy in CI
(`deployment-cicd`), never edited after they've run anywhere shared, and every
destructive migration states its rollback in a comment.

## 8. The mapping cheat-sheet (Mongo brain → SQL brain)

| Mongo | SQL |
|---|---|
| Collection | Table |
| Document | Row |
| Embedded array | Child table + FK (or `jsonb` column if truly opaque) |
| `populate()` | `JOIN` |
| Unique index | `UNIQUE` constraint |
| `explain("executionStats")` | `EXPLAIN ANALYZE` |
| Aggregation pipeline | `GROUP BY` / window functions |
| Multi-doc transaction (rare) | `BEGIN…COMMIT` (routine) |

`jsonb` columns are the pressure valve: genuinely schemaless payloads (webhook bodies,
audit blobs) can live in a `jsonb` column inside a relational schema — you rarely need
a second database for them.
