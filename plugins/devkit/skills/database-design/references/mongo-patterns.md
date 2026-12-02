# MongoDB Patterns — Worked Examples

Companion to `database-design` SKILL.md. Everything here is Mongoose (house stack),
Node 18+, and copy-adaptable.

## 1. The same data, embedded vs referenced

Scenario: a site has `users` and each user has `notes`.

**Embedded — right when notes are few, private to the user, read with the user:**

```js
const userSchema = new mongoose.Schema({
  email:    { type: String, required: true, unique: true, trim: true, lowercase: true },
  name:     { type: String, required: true, trim: true, maxlength: 120 },
  notes: [{
    text:      { type: String, required: true, maxlength: 2000 },
    createdAt: { type: Date, default: Date.now },
  }],
  schemaVersion: { type: Number, default: 1 },
}, { timestamps: true });
```

One read gets everything. But: `notes` must stay bounded (profile notes: yes;
activity log: no).

**Referenced — right when notes are unbounded, queried on their own, or listed
newest-first across time:**

```js
const noteSchema = new mongoose.Schema({
  user:      { type: mongoose.Schema.Types.ObjectId, ref: "User", required: true },
  text:      { type: String, required: true, maxlength: 2000 },
  schemaVersion: { type: Number, default: 1 },
}, { timestamps: true });
noteSchema.index({ user: 1, createdAt: -1 });   // the "user's notes, newest first" query;
// its { user: 1 } prefix also covers user-only queries — no separate index on `user` needed
```

Decision recap: unbounded growth, independent querying, or sharing across parents →
reference. Otherwise embed.

## 2. Pagination — never skip/limit on big collections

`skip(10000)` walks and discards 10,000 documents on every request. Use a cursor on an
indexed sort key:

```js
// GET /api/notes?before=2026-07-01T00:00:00Z&limit=20
const query = { user: userId };
if (req.query.before) query.createdAt = { $lt: new Date(req.query.before) };

const notes = await Note.find(query)
  .sort({ createdAt: -1 })
  .limit(Math.min(Number(req.query.limit) || 20, 100));   // cap what clients can ask for

// Client passes the last item's createdAt as ?before= for the next page.
// Ties on createdAt can skip/duplicate a doc across pages — where that matters,
// cursor on (createdAt, _id) with _id as tiebreaker, or a bare _id cursor
// (the pattern `performance-optimization` uses).
```

skip/limit is fine for small, admin-only collections (< a few thousand docs). Public,
growing endpoints get cursors.

## 3. Schema versioning + read-repair

Add `schemaVersion` on day one. When shape changes (say v1 stored `name`, v2 stores
`firstName`/`lastName`), tolerate both at read time and upgrade lazily:

```js
function normalizeUser(doc) {
  if (doc.schemaVersion >= 2) return doc;
  const [firstName, ...rest] = (doc.name || "").split(" ");
  return { ...doc.toObject(), firstName, lastName: rest.join(" "), schemaVersion: 2 };
}
```

Lazy read-repair (write the upgraded shape back on read) is optional; the backfill
script (SKILL.md §4) is the reliable path. The point of `normalizeUser` is that the
app never crashes on an old document while the backfill is in flight.

## 4. The backfill script shape

```js
// scripts/backfill-name-split.js  — idempotent, logged, dry-run by default
const APPLY = process.argv.includes("--apply");
let scanned = 0, changed = 0;

const cursor = User.find({ schemaVersion: { $lt: 2 } }).cursor();
for await (const doc of cursor) {
  scanned++;
  const [firstName, ...rest] = (doc.name || "").split(" ");
  if (APPLY) {
    const res = await User.updateOne(
      { _id: doc._id, schemaVersion: { $lt: 2 } },   // guard: idempotent under re-runs/races
      { $set: { firstName, lastName: rest.join(" "), schemaVersion: 2 } }
    );
    if (res.modifiedCount === 1) changed++;          // count real writes, not intentions
  } else {
    changed++;                                       // dry run: count what would change
  }
  if (scanned % 500 === 0) console.log(`scanned=${scanned} changed=${changed}`);
}
console.log(`DONE scanned=${scanned} changed=${changed} apply=${APPLY}`);
```

Run without `--apply` first, compare `changed` against `db.users.countDocuments({schemaVersion:{$lt:2}})`,
run on uat, then prod with a fresh `mongodump` taken. Past ~100k docs, buffer the
updates into `bulkWrite()` batches of ~500 (same guard in each op) — one round-trip
per batch instead of per document.

## 5. Aggregation, the 20% you need

```js
// Messages per day, last 30 days (dashboard-style rollup)
await Message.aggregate([
  { $match: { createdAt: { $gte: new Date(Date.now() - 30*864e5) } } },
  { $group: { _id: { $dateToString: { format: "%Y-%m-%d", date: "$createdAt" } },
              count: { $sum: 1 } } },
  { $sort: { _id: 1 } },
]);
```

`$match` first (uses indexes), then `$group`. If an aggregation runs on every page
load, precompute it on write or cache it (`performance-optimization`) — aggregations
are for rollups, not hot paths.

## 6. Connection boilerplate (boot-time, fail-fast)

```js
// db.js
const mongoose = require("mongoose");

async function connectDB() {
  if (!process.env.MONGODB_URI) throw new Error("MONGODB_URI is not set");
  await mongoose.connect(process.env.MONGODB_URI, {
    serverSelectionTimeoutMS: 5000,   // dead DB = clear error in 5s, not a 30s hang
    maxPoolSize: 10,                  // Atlas M0 allows 500 total (early 2026) — leave headroom
  });
  console.log(`Mongo connected: ${mongoose.connection.host}`);
}
module.exports = { connectDB };
```

Call once at boot before `app.listen`. If the app should run degraded without a DB
(portfolio contact-form pattern), catch this specific failure, log loudly, and set an
explicit `dbAvailable = false` flag the routes check — degradation is a designed state,
never an accident.
