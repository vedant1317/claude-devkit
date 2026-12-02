# Worked Refactors — Both House-Stack Cases, End to End

Companion to `refactoring-and-quality` SKILL.md steps 4–5. Each example shows the full
sequence: characterize → small named moves (test + commit after each) → stop. Match
your situation to the closer case and copy its *sequence*, not its code.

## Case A — untangling a fat Express route handler

Starting point (condensed; the real one is ~120 lines): one handler doing validation,
business rules, two DB calls, an external API call, and response shaping inline.

```js
// routes/messages.js — BEFORE
router.post("/", async (req, res) => {
  try {
    if (!req.body.email || !/^\S+@\S+$/.test(req.body.email))
      return res.status(400).json({ error: "bad email" });
    if (!req.body.text || req.body.text.length > 2000)
      return res.status(400).json({ error: "bad text" });
    const banned = await Banlist.findOne({ email: req.body.email });
    if (banned) return res.status(403).json({ error: "banned" });
    const msg = await Message.create({ email: req.body.email, text: req.body.text });
    try { await notifySlack(`New message from ${req.body.email}`); } catch (e) {}
    res.json({ id: msg._id, status: "ok" });
  } catch (err) {
    console.error(err);
    res.status(500).json({ error: "server error" });
  }
});
```

**Step 0 — goal + stopping line.** "Extract validation and the business flow into a
service so the upcoming 'admin reply' feature can reuse the ban-check and notification
logic." In scope: this file plus two new files. Out: other routes, the Slack module.

**Step 1 — characterize.** Supertest cases capturing *today's* behavior, including the
warts (the swallowed Slack error, the exact error strings — see `testing-and-validation`
references/test-recipes.md for setup):

```js
it("400s on missing email", ...);          // asserts {error: "bad email"} verbatim
it("403s a banned email", ...);
it("creates and returns id on valid input", ...);
it("still 200s when Slack fails", ...);    // characterizes the swallow — intentional? note it
```

Commit: `test: characterize POST /messages before refactor`. Verify: green, and
breaking the ban-check makes a test fail.

**Move 1 — extract validation to the boundary.**

```js
// validators/message.js
export function validateNewMessage(body) {
  if (!body.email || !/^\S+@\S+$/.test(body.email)) return "bad email";
  if (!body.text || body.text.length > 2000) return "bad text";
  return null;
}
```

Handler now calls it; identical strings, identical status codes. Tests green.
Commit: `refactor: extract message validation (no behavior change)`.

**Move 2 — extract the service (pure flow, I/O at the edges).**

```js
// services/messageService.js
export async function submitMessage({ email, text }) {
  if (await Banlist.findOne({ email })) throw new ForbiddenError("banned");
  const msg = await Message.create({ email, text });
  try { await notifySlack(`New message from ${email}`); }
  catch (e) { log.warn("slack notify failed", e); }   // swallow kept, now logged + visible
  return msg;
}
```

Commit: `refactor: extract submitMessage service (no behavior change)`.

**Move 3 — thin the handler to transport only.**

```js
router.post("/", async (req, res, next) => {
  const bad = validateNewMessage(req.body);
  if (bad) return res.status(400).json({ error: bad });
  try {
    const msg = await submitMessage(req.body);
    res.json({ id: msg._id, status: "ok" });
  } catch (err) { next(err); }              // central error middleware (see node-api)
});
```

Tests green — including the error-shape tests, because the central middleware maps
`ForbiddenError` to the same 403 body. If it didn't, that's a behavior change: separate
commit, flagged in the PR, never smuggled inside the refactor.

**Stop.** The Slack module is still crude; the regex is still naive. Both are outside
the stopping line — noted in the PR (`feature-extension` §6), not fixed here. Total:
four commits, each independently green and revertable.

## Case B — splitting a Python pipeline god-module (strangler)

Starting point: `audit.py`, 600 lines — CloudTrail fetching, parsing, IAM checks, EIP
checks, report writing, all interleaved; every function touches globals; imported by a
cron entrypoint and two ad-hoc scripts (three callers).

**Step 0 — goal + stopping line.** "Split along fetch→parse→summarize seams
(`python-engineering` pipeline pattern) so the new S3 module can be added as a folder,
not another 200 lines here." In scope: `audit.py` and new module folders. Out: changing
any threshold, report format, or fixing the IAM group-expansion bug found on the way
(filed separately — it's a behavior change).

**Step 1 — characterize at the seams that exist.** The only reliable seam today is
file output. Golden-file tests: run each audit against Stubber-fed fixtures, snapshot
the JSON reports, assert byte-identical output. Commit the fixtures and snapshots.

**Strangler sequence — one slice per commit, all callers working at every commit:**

1. **Create the target shape next to the old code.** `eip/` package with
   `fetch.py` / `check.py` / `report.py`, contents *moved* (not rewritten) from
   `audit.py`. `audit.py` keeps its public function as a one-line delegate:
   `def eip_audit(env): return eip.run(env)` — so all three callers are untouched.
   Golden files identical. Commit: `refactor: move EIP audit into eip/ (delegate kept)`.
2. **Move one caller.** The cron entrypoint imports `eip.run` directly. Ship. Watch one
   scheduled run (`observability-and-incidents`): report diff clean.
3. **Repeat per domain.** `iam/`, then `cloudtrail/` — the biggest, so it goes last,
   after the pattern is proven twice. Each move: golden files identical, commit, ship.
4. **Move the remaining callers, then delete the delegates.** `grep -rn "import audit"`
   returns only the two ad-hoc scripts; update them; delete `audit.py` the same week.
   Commit: `refactor: remove audit.py — all callers on module packages`.

**What made this safe:** the delegates meant there was never a moment with two live
code paths for the same logic drifting apart; golden files meant "no behavior change"
was a byte-comparison, not an opinion; and the found-but-out-of-scope IAM bug went to
an issue instead of widening the diff.

## The moves, named (both cases drew from this list)

| Move | Use when | Verify by |
|---|---|---|
| Extract function | A block has a name-shaped comment above it | Tests green; diff is pure move (`--color-moved`) |
| Extract module/service | Transport and logic share a file | Callers unchanged via delegate or same import path |
| Move I/O to edges | Logic is untestable without mocks everywhere | Middle functions take/return plain data; tests need no mocks |
| Inline needless indirection | A wrapper adds a name but no decision | Grep shows one caller; tests green after inline |
| Replace flag argument | `do_thing(data, is_admin=True)` branches wildly | Two well-named functions; call sites read like prose |
| Strangler | The rewrite can't fit one sitting | Every intermediate commit ships; caller checklist in PR |
