# Worked Review — a small flawed diff, reviewed end to end

The PR: "Add endpoint to deactivate a user". Express + Mongoose app (house stack). The
description says: *"Adds POST /api/users/:id/deactivate. Deactivated users can't log in.
Fixes #142."* Diff is 46 lines — reviewable in one sitting.

## The diff under review

```diff
--- a/src/routes/users.js
+++ b/src/routes/users.js
@@ -1,8 +1,9 @@
 import { Router } from "express";
 import { User } from "../models/user.js";
+import { sendMail } from "../lib/mailer.js";
 const router = Router();

@@ -22,4 +23,21 @@ router.get("/:id", requireAuth, async (req, res) => {
 });

+router.post("/:id/deactivate", async (req, res) => {
+  const user = await User.findById(req.params.id);
+  user.active = false;
+  user.deactivatedAt = Date.now();
+  user.save();
+  sendMail(user.email, "Account deactivated",
+    `Your account was deactivated. Reason: ${req.body.reason}`);
+  res.json({ ok: true, user });
+});
+
 export default router;

--- a/src/middleware/auth.js
+++ b/src/middleware/auth.js
@@ -10,6 +10,7 @@ export async function requireAuth(req, res, next) {
   const payload = jwt.verify(token, process.env.JWT_SECRET);
   const user = await User.findById(payload.sub);
+  if (!user.active) return res.status(403).json({ error: "Account deactivated" });
   if (!user) return res.status(401).json({ error: "Unauthorized" });
   req.user = user;
   next();
```

```diff
--- a/tests/users.test.js
+++ b/tests/users.test.js
@@ -40,3 +40,10 @@
+describe("POST /:id/deactivate", () => {
+  it("deactivates a user", async () => {
+    const user = await User.create({ email: "a@b.com", active: true });
+    const res = await request(app).post(`/api/users/${user._id}/deactivate`).send({});
+    expect(res.status).toBe(200);
+  });
+});
```

## Pass 1 — correctness

Reviewer's reasoning, hunk by hunk:

- `auth.js`: the new line reads `user.active` **before** the `!user` null check. Any request
  with a valid token for a since-deleted user now throws `TypeError: Cannot read properties
  of null` → 500 on *every authenticated route in the app*. This is the classic
  inserted-a-line-in-the-wrong-place bug; the surrounding code made it visible, the diff
  alone did not. (This is why you read context, not just green/red lines.)
- `users.js`: `user.save()` is not awaited. The response returns before the write commits;
  under test the in-memory DB is fast enough that it usually works — in production a crash
  or race loses the write. Also unhandled rejection if save fails.
- `User.findById` result is not null-checked: POST with an unknown id → TypeError → 500,
  should be 404.
- `sendMail` not awaited *and* not error-handled — acceptable to fire-and-forget email, but
  then it must be wrapped so a mailer outage can't produce an unhandled rejection.

Reviewer ran it (step-3 rule: run what you're unsure about):

```bash
curl -i -X POST http://localhost:3000/api/users/000000000000000000000000/deactivate
# HTTP/1.1 500 — confirms the missing 404 path
```

## Pass 2 — security and data safety

- **No `requireAuth` on the new route.** Every other route in this file has it; this one
  doesn't. Anyone on the internet can deactivate any user by id. This alone rejects the PR.
- Even with auth: no *authorization* — should a regular user be able to deactivate someone
  else? Issue #142 says "admins can deactivate users". Missing `requireRole("admin")` (or
  equivalent check).
- `req.body.reason` is interpolated raw into an email — content injection into mail sent
  from our domain (and stored nowhere, so no audit trail either). Validate/limit it.
- Response returns the **full user document** — Mongoose docs include `passwordHash` unless
  the schema strips it. Verify the schema's `toJSON` transform; if absent, this leaks hashes.
- Data safety: fields written without schema check — confirm `deactivatedAt` exists in the
  schema; `Date.now()` stores a number where the schema likely wants a Date (works via cast,
  but be deliberate).

## Pass 3 — contract, readability, style

- Contract: new endpoint returns `200`; the codebase's other mutations return `200` with
  `{ ok, resource }` — consistent, fine. `403` for deactivated login is a *new* contract the
  frontend must handle: flag it so the frontend PR is queued (see `react-frontend`).
- Test quality: the one test asserts only status 200 — it passes even if `active` never
  flips (and given the missing `await`, that is nearly what happens). Per
  `testing-and-validation`: assert through the seam — reload the user and check
  `active === false`; add the 404 case and the no-auth 401 case.
- Readability: handler does fetch + mutate + email + respond inline; at this size that's
  acceptable — no finding. (Resist inventing a service layer for one route; see
  `refactoring-and-quality` on speculative structure.)
- Style: nothing the linter didn't already allow. No comments.

## The review as posted

> **Request changes — 4 blockers.** The feature shape is right and putting the `active`
> check in `requireAuth` is the correct central place for it — nice. Findings in severity
> order:
>
> 1. `[blocker]` `middleware/auth.js` — `user.active` is read before the `!user` check.
>    A valid token for a deleted user now 500s every authed route. Move the new line below
>    the null check. Repro: delete a user, replay their token.
> 2. `[blocker]` `routes/users.js` — the new route has no `requireAuth` (every sibling
>    route has it), and #142 scopes this to admins. Add `requireAuth` + an admin check, and
>    a test that a non-admin gets 403.
> 3. `[blocker]` `routes/users.js` — `user.save()` isn't awaited: the 200 can be sent
>    before the write lands, and a save failure is an unhandled rejection. `await` it;
>    wrap `sendMail` in `.catch(log)` if fire-and-forget is intended.
> 4. `[blocker]` `res.json({ user })` returns the raw doc — confirm the schema strips
>    `passwordHash` in `toJSON`; if not, this leaks hashes. Either way, prefer returning
>    the fields the client needs.
> 5. `[should]` Unknown `:id` → 500. Null-check `findById` and return 404 (curl transcript
>    attached). Add the test.
> 6. `[should]` The test only asserts status 200 — it stays green even if `active` never
>    changes. Reload the user in the test and assert `active === false`; add 404 and 401
>    cases.
> 7. `[should]` `req.body.reason` goes into outbound email unvalidated — cap length,
>    strip newlines, and consider persisting it for audit.
> 8. `[nit]` `Date.now()` for `deactivatedAt` — `new Date()` matches the schema type
>    directly. Author's call.
>
> Could not judge: whether the frontend handles the new 403 on login — flagging for the
> frontend queue.

## What to copy from this example

- The order of discovery: the worst bugs (auth bypass, null-deref in shared middleware)
  were found in passes 1-2, before a single word about style.
- Reading *surrounding* code caught bug #1; the diff alone looked fine.
- Running the endpoint produced evidence (`curl` transcript) instead of speculation.
- Every finding: label + file + why + way out. One good decision acknowledged. One
  explicitly-not-judged item named. Verdict unambiguous.
