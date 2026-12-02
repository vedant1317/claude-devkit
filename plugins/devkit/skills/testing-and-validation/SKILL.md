---
name: testing-and-validation
description: >
  Test strategy and verification standard for this handbook's projects: what to test at which
  layer (unit / integration / e2e), when NOT to write a test, designing tests that catch
  regressions instead of mirroring the implementation, fixtures and test data, mocking
  boundaries (mock I/O, never logic), coverage as a signal not a target, and the mandatory
  manual-verification pass before declaring anything done. Use this skill whenever you: are
  about to say "done", "fixed", "implemented", or "should work now"; wrote or changed any
  Express route, React component, Python pipeline stage, or boto3 call; were asked to "add
  tests", "write tests", "increase coverage", or "make sure it works"; fixed a bug (a
  regression test is required); are unsure whether something needs a test at all; or need a
  ready-made test setup for vitest/jest + supertest, React Testing Library, pytest, or
  moto/Stubber. If code changed and no test ran, this skill applies.
---

# Testing and Validation

## Purpose

This skill defines what "verified" means in this handbook. Following it guarantees two things:
(1) every behavior you claim works has been exercised by an automated test or an explicit
manual check you can describe, and (2) the tests you leave behind will fail when someone
breaks the behavior later — which is their only job.

## The standard

A senior signs off on a change when all of these hold:

- **Every bug fix ships with a regression test** that fails on the pre-fix code. No
  exceptions. If you cannot write one, say so explicitly in the PR and explain why.
- **Tests assert behavior, not implementation.** A test that breaks when you rename a private
  helper, reorder internal calls, or swap `map` for a loop is a liability. Test through the
  public surface: the HTTP response, the rendered DOM, the function's return value, the file
  it wrote.
- **The mocking line sits at I/O.** Mock the network, the database, the filesystem, the clock,
  AWS. Never mock your own business logic to make a test pass — if logic is hard to reach,
  that is a design problem (see `refactoring-and-quality`), not a mocking problem.
- **The test pyramid is respected**: many fast unit tests on logic, a band of integration
  tests on seams (route → handler → mocked DB; component → user event → DOM), very few e2e
  tests on the 1-3 money paths (signup, checkout, the pipeline's happy path end to end).
- **Coverage is read, not chased.** An uncovered branch in error handling is a finding; 100%
  coverage of getters is noise. Never add a test whose only purpose is to move the number.
- **Nothing is "done" without a manual pass**: run the actual app, hit the actual endpoint
  with curl, click the actual button, run the pipeline against one real (sanitized) input.
  Automated green + never actually ran it = not done.
- **Tests are deterministic.** No real network, no real time (`vi.useFakeTimers()`,
  `freezegun`), no shared mutable state between tests, no order dependence. A test that
  flakes gets fixed or deleted the day it flakes — a flaky suite trains everyone to ignore red.

## When NOT to write a test

Skipping a test is a decision, not an omission. Legitimate skips — state the reason in the PR:

- **Glue with no branching**: a route that only calls one service function and returns it,
  a component that only renders props. Test the thing it delegates to instead.
- **Third-party behavior**: do not test that Mongoose validates `required: true` or that
  Express parses JSON. Test *your* configuration only where you customized it.
- **Throwaway scripts**: one-off migration or audit scripts run once under supervision get a
  manual verification transcript (input, command, output) instead of a suite.
- **Pure UI cosmetics**: Tailwind class changes, copy edits, spacing. Eyeball in the browser.

Everything else — branching logic, parsing, money/auth/permissions, data transformation,
anything that already broke once — gets a test.

## Workflow

1. **Classify the change before writing any test.**
   Pure logic → unit test. A seam between two parts you own (route + handler, component +
   hook, fetch + parse) → integration test. A user-visible flow crossing deploy boundaries →
   e2e (rare; only money paths). Bug fix → regression test at the *lowest* layer that can
   reproduce the bug. Verify: you can say in one sentence which layer and why.

2. **Write the failing test first when fixing a bug.**
   Reproduce the bug in a test, watch it fail with the bug's actual symptom (wrong value, 500,
   crash), then fix. If your new test passes before the fix, it does not capture the bug —
   rewrite it. This ordering is the only proof the test guards anything.

3. **Set up the harness from a recipe, not from memory.**
   Open `references/test-recipes.md` and copy the block matching your target: Express API
   (vitest + supertest + mongodb-memory-server), React component (vitest + React Testing
   Library), Python pipeline module (pytest + tmp_path + monkeypatch), boto3 code (moto or
   botocore Stubber). Verify: the recipe's smoke test passes before you write your own.

4. **Name the test after the behavior, write assertions against the contract.**
   `it("returns 404 when the audit run id does not exist")`, not `it("test getRun")`.
   Assert status code + response shape, rendered text + accessibility role, returned dict
   keys + values. Do not assert call counts on your own internals unless the call *is* the
   contract (e.g., "sends exactly one email").

5. **Feed it realistic fixtures.**
   Fixtures live next to the tests (`tests/fixtures/`). Base them on a real, sanitized
   payload — a real CloudTrail event JSON, a real Mongo document — trimmed to the fields the
   code reads plus a couple it does not (proves the code tolerates extras). One builder
   function per entity (`makeUser(overrides)`) beats ten hand-copied literals: when the
   schema changes you fix one place. Never commit real credentials, ARNs of live resources,
   emails, or tokens inside fixtures (see `security-baseline`).

6. **Mock at the I/O line and assert through it.**
   Express: real router via supertest, in-memory Mongo, mock only outbound HTTP (`msw` or
   `vi.mock` on the client module). React: real component tree, mock `fetch`/API module,
   drive with `userEvent` not `fireEvent`. Python: real parse/summarize logic,
   `monkeypatch`/`responses` for `requests`, `tmp_path` for files. boto3: moto for whole-
   service flows, Stubber when you must pin exact request params and paginated/error
   responses. Verify: grep your test for mocks of files in your own `src/` that contain
   logic — each hit is a smell.

7. **Run the suite and read the failure output quality.**
   `npx vitest run` / `pytest -q`. Then deliberately break the code (flip a comparison) and
   run again: the failure message must point at the behavior ("expected 404, got 200"), not
   at a mock internals stack trace. A test you can't diagnose from its failure output is
   half-finished.

8. **Do the manual verification pass — always, last.**
   - API: start the server (`npm run dev`), hit the changed endpoint with real curl including
     one bad input: `curl -i -X POST http://localhost:3000/api/audits -H 'Content-Type:
     application/json' -d '{"region":"ap-south-1"}'` — read the status, headers, and body.
   - Frontend: `npm run dev`, open the browser, perform the user action, check the DevTools
     console for errors and the Network tab for the request you expect.
   - Pipeline: run the entry point against one known input with `--dry-run` if it mutates
     AWS; diff the output against expectation. For audit tooling, run read-only calls against
     the real account and destructive ones only against moto or with dry-run flags.
   - Record what you did in the PR ("manually verified: POST /api/audits with valid + invalid
     body, checked Mongo doc created"). If you cannot write that sentence, you are not done.

9. **Read coverage as a map of risk, not a score.**
   `npx vitest run --coverage` / `pytest --cov=src --cov-report=term-missing`. Scan the
   *uncovered lines* column for branches in error handling, auth checks, and parsing — cover
   those. Ignore the percentage. Never write a test whose assertion is trivially true just to
   color a line green.

## Definition of done

- [ ] Bug fixes: the new test fails on pre-fix code (you actually ran it against the old code
      or stashed the fix to check).
- [ ] Every new branch in business logic (auth, money, parsing, permissions, data transform)
      has a test naming its behavior.
- [ ] No test mocks a module in your own codebase that contains logic.
- [ ] Full suite passes locally with zero skipped-without-comment tests: `npx vitest run`
      and/or `pytest -q` exit 0.
- [ ] Suite passes twice in a row (catches order-dependence and leaked state).
- [ ] Manual pass done and described in one concrete sentence in the PR (endpoint hit /
      button clicked / pipeline run — with what input).
- [ ] Fixtures contain no real secrets, tokens, live ARNs, or personal emails.
- [ ] CI is green on the branch (see `deployment-cicd`), not just your machine.

## Failure modes

- **Symptom:** Test asserts `expect(mockDb.save).toHaveBeenCalledWith(...)` and nothing else.
  **Correction:** That test passes even if `save` writes garbage. Assert the observable
  result — read the record back from the in-memory DB, or assert the HTTP response the caller
  sees. Call-count assertions are only valid when the call itself is the contract.

- **Symptom:** After a refactor with identical behavior, 14 tests break.
  **Correction:** The tests mirrored the implementation. Rewrite the broken ones against the
  public surface before continuing the refactor (see `refactoring-and-quality` on
  characterization tests) — do not "fix" them by copying the new internals into the mocks.

- **Symptom:** Suite is green but the endpoint 500s when curled.
  **Correction:** The manual pass was skipped, and mocks hid a wiring problem (bad import
  path, missing env var, middleware order). Step 8 exists precisely for this class of bug.
  Add one supertest integration test that boots the real app object.

- **Symptom:** boto3 tests hit the real AWS account (charges, throttling, or worse —
  mutations in ap-south-1).
  **Correction:** Set fake credentials in test setup *before* any client is created
  (`AWS_ACCESS_KEY_ID=testing`, etc. — the moto recipe does this) and use `@mock_aws`.
  Verify by unplugging the network expectation: tests must pass offline.

- **Symptom:** React test uses `getByTestId` for everything and passes even when the button
  is invisible or disabled.
  **Correction:** Query as a user would: `getByRole("button", { name: /run audit/i })`.
  Test IDs are a last resort for elements with no accessible role.

- **Symptom:** "Coverage went from 71% to 90%" but the new tests assert `toBeDefined()` or
  snapshot entire components.
  **Correction:** Delete assertion-free tests; they are worse than nothing because they
  create false confidence and maintenance load. One test with a sharp assertion on a risky
  branch beats twenty snapshots.

- **Symptom:** Test passes locally, fails in CI at a different time of day, or fails only
  when run with the full suite.
  **Correction:** Hunt the nondeterminism: real clock (`new Date()` → fake timers /
  `freezegun`), shared DB state (reset per test in `beforeEach`), test order (run with
  `--sequence.shuffle` in vitest or `pytest -p no:randomly` off to confirm). Fix same day.

- **Symptom:** An e2e test exists for every screen and the suite takes 25 minutes.
  **Correction:** e2e is for the 1-3 flows whose breakage costs users money or data. Demote
  the rest to integration tests. Slow suites stop being run, and unrun suites protect nothing.

## References

- `references/test-recipes.md` — copy-pasteable, known-good setups: Express API with
  vitest + supertest + mongodb-memory-server, React 19 component with React Testing Library,
  Python pipeline module with pytest, boto3 with moto and with botocore Stubber. Open it at
  Workflow step 3; do not reconstruct configs from memory.

Related skills: `debugging` (reproduce before you fix), `code-review-standards` (tests are
reviewed at the same bar as code), `refactoring-and-quality` (characterization tests),
`deployment-cicd` (running these suites in GitHub Actions), `security-baseline` (secrets in
fixtures), `node-api` / `react-frontend` / `python-engineering` / `aws-cloud-ops` (what the
code under test should look like in the first place).
