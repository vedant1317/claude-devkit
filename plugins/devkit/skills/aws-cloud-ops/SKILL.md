---
name: aws-cloud-ops
description: "AWS work: boto3 code, IAM users and access keys, CloudTrail, EC2/EIP/S3 audits and cost sweeps, AccessDenied or throttling errors, anything run against a prod account."
---

# AWS Cloud Ops

## Purpose

Run and extend AWS tooling (the arcon audit suite and anything like it) without leaked
credentials, surprise mutations, or half-fetched data. The outcome this skill guarantees:
scripts that authenticate via short-lived credentials, read completely (pagination,
retries), touch nothing unless explicitly told to, and keep uat and prod impossible to
confuse.

## The standard

- **No long-lived keys where avoidable, and never in code.** Order of preference:
  IAM Identity Center (SSO) profiles → assumed roles → instance/CI roles (OIDC) →
  long-lived access keys as last resort, rotated ≤ 90 days. Keys appear only in
  `~/.aws/credentials` or a secrets manager. `.env` is acceptable only for local dev,
  gitignored, with `.env.example` committed. A key in git history is compromised — rotate
  immediately (see `security-baseline`).
- **Every environment is a named profile.** `arcon-uat` and `arcon-prod` in `~/.aws/config`;
  code selects by profile name from a `--env` flag. No script ever contains an account ID
  switch statement or a hardcoded credential.
- **Every list call is paginated.** Nearly every boto3 list/describe API truncates
  (50–1000 items) and hands you a token. An audit that reads only page one is worse than no
  audit — it reports "clean" on data it never saw. Paginators are mandatory.
- **Throttling is normal, not exceptional.** CloudTrail `LookupEvents` is limited to ~2
  requests/second/region; IAM credential reports take seconds to generate. Scripts back
  off and continue; they never tight-loop or crash on `ThrottlingException`.
- **Audit scripts are read-only by design, provably.** They run under a role/policy with
  only `Get*/List*/Describe*/GenerateCredentialReport` permissions, so a bug *cannot*
  mutate anything. Anything that mutates (releasing EIPs, disabling keys) is a separate
  command that defaults to dry-run and requires `--apply` plus, in prod, a typed
  confirmation.
- **Region is explicit.** `ap-south-1` is the house default, set in config and passed to
  every client — never inherited silently from ambient environment. Global services (IAM,
  Cost Explorer) are documented as such (Cost Explorer only accepts `us-east-1`).
- **Everything you create is tagged** (`project`, `env`, `owner`) — untagged resources are
  what cost sweeps flag first, and you do not want your own tooling in that report.

## Workflow

### 1. Credentials and profiles

When configuring credentials, profiles, SSO or roles, read [`references/credentials.md`](references/credentials.md).

### 2. boto3 sessions and clients

When creating boto3 sessions or clients, or handling retries and throttling, read [`references/sessions.md`](references/sessions.md).

### 3. Pagination — always

```python
paginator = ct.get_paginator("lookup_events")
events = []
for page in paginator.paginate(StartTime=start, EndTime=end):
    events.extend(page["Events"])
```

If an operation has no paginator (`client.can_paginate("op")` is False), loop on the
token (`NextToken`/`Marker`/`IsTruncated` — the name varies; check the docs for that API).
Copy-pasteable versions for CloudTrail, IAM, and EC2 are in
`references/boto3-recipes.md`.

**Verify:** for any list you audit, compare your count against the console or
`aws <service> <list-op> | jq '.X | length'` on a small account, or force
`PaginationConfig={"MaxItems": 5, "PageSize": 2}` in a test and check you still get 5.
An unpaginated call is the most common silent-wrongness bug in audit tooling.

### 4. The audit domains

When working on CloudTrail, IAM credential, EIP or cost audits, read [`references/audit-domains.md`](references/audit-domains.md).

### 5. Read-only by default; dry-run for mutations

Before writing any code that could change cloud resources, read [`references/read-only.md`](references/read-only.md).

### 6. Multi-account / multi-env growth

One account pair (uat/prod) with role-per-env profiles is fine at arcon's scale. When
accounts multiply (per-team, per-product), keep the same shape: one read-only audit role
with an identical name in every account, one script that assumes each in a loop
(`sts.assume_role`), findings tagged by account. Resist per-account script copies — that
is the `audit_final_v2_PROD.py` failure from `python-engineering`, in cloud form.

### 7. Know when to graduate to IaC

Scripts are right for *auditing* (reading, reporting). The moment you are repeatedly
*creating or changing* infrastructure with boto3 — roles, buckets, alarms — stop and move
that part to Terraform or CDK. Signals: you have written the same `create_*` call twice;
you cannot answer "what did we change last month"; uat and prod have drifted. IaC gives
you diffs (`terraform plan` is dry-run built in), review via PRs (`code-review-standards`),
and reproducible environments. Audit scripts and IaC coexist: IaC defines the world,
audits verify it.

## Definition of done

- [ ] No credentials in code, repo, or history: `git log -p | grep -cE "AKIA[0-9A-Z]{16}"`
      returns 0, and `grep -rn "aws_secret\|AKIA" .` (excluding docs) is clean.
- [ ] Script derives credentials from a named profile via `--env`; startup logs the STS
      account ID and aborts on mismatch with the expected account.
- [ ] Every list/describe call uses a paginator or an explicit token loop — grep the diff
      for `list_`/`describe_`/`lookup_` calls and check each.
- [ ] Clients built with `Config(retries={"mode": "adaptive", ...})`; a throttled test run
      completes rather than crashing.
- [ ] Audit commands run under a read-only policy (mutation attempt → AccessDenied,
      verified once per role).
- [ ] Mutating commands: dry-run default, `--apply` required, prod additionally gated by
      typed confirmation; dry-run output lists exact resources.
- [ ] Region explicit everywhere; Cost Explorer calls pinned to us-east-1.
- [ ] Findings/report rows carry `env` + `account_id`; raw API responses preserved per the
      pipeline pattern (`python-engineering`).
- [ ] Thresholds (90-day key age, EIP idle, etc.) live in `config.py` with a comment citing
      the rationale — not inlined as magic numbers.

## Failure modes

- **Page one only.** Symptom: audit reports 100 IAM users in an account with 340; findings
  look plausible so nobody questions them. Correction: paginators everywhere (step 3); add
  a sanity cross-check against a known count the first time each audit runs.
- **The credential report race.** Symptom: `get_credential_report` fails with
  `ReportNotPresentException` or returns a stale report. Correction: it is an async API —
  call `generate_credential_report`, poll until `state == "COMPLETE"`, then get. Full
  recipe in `references/boto3-recipes.md`.
- **Parsing `CloudTrailEvent` as a dict.** Symptom: `TypeError: string indices must be
  integers` or silent `.get()` misses on every event. Correction: that field is a JSON
  *string* — `json.loads` it first.
- **Wrong account, right script.** Symptom: "uat audit" numbers look unfamiliar; it ran
  against prod (or vice versa) because `AWS_PROFILE` was exported in the shell and the
  script trusted ambient credentials. Correction: explicit `profile_name` from `--env`,
  plus the STS account assertion at startup. Never rely on ambient credentials in scripts.
- **Admin creds for an audit.** Symptom: works fine — until a bug or a pasted snippet
  mutates prod, and the postmortem asks why a *report generator* could delete things.
  Correction: read-only role, enforced in IAM, verified by an intentional failed mutation.
- **Retry storm on CloudTrail.** Symptom: `ThrottlingException` cascade; the run slows to
  a crawl or dies, and it throttles colleagues in the same account. Correction: adaptive
  retry mode, serial (not parallel) `lookup_events` calls, and the S3 trail for anything
  heavy.
- **`AdministratorAccess` check that misses groups.** Symptom: audit reports "2 admins"
  while a group grants admin to 15 more. Correction: `list_entities_for_policy` returns
  users, groups, AND roles — expand group membership. Playbook in
  `references/audit-playbooks.md`.
- **Releasing an EIP that was idle for a reason.** Symptom: weekend DNS outage; the
  "unused" EIP was reserved for a failover that DNS still pointed at. Correction: cost
  findings are *proposals* — the sweep report goes to a human, resources get a
  `do-not-reap` tag mechanism, and only tagged-confirmed items are ever passed to
  `--apply`. See `references/audit-playbooks.md` for the full decision table.
- **`.env` promoted to prod config.** Symptom: a Render/EC2 deployment reads long-lived
  keys from a copied `.env`. Correction: `.env` is local-dev only; deployed workloads use
  instance/task roles or the platform's secret store (`deployment-cicd`,
  `security-baseline`).

## References

- `references/boto3-recipes.md` — copy-pasteable code: session/client setup, pagination
  variants, credential report polling, CloudTrail fetching (lookup_events and S3 trail),
  EIP/EC2 sweeps, error handling taxonomy, and testing with Stubber/moto. Open whenever
  writing a new boto3 call.
- `references/audit-playbooks.md` — the *what and why*: IAM hygiene checks with thresholds
  and severity, EIP/cost sweep decision tables, CloudTrail review questions, and report
  format. Open when deciding what an audit should flag and what to do with findings.

Related skills: `python-engineering` (the pipeline these audits run in),
`security-baseline` (key leaks, secrets policy), `observability-and-incidents` (alerting
on findings, incident handling), `deployment-cicd` (running audits on schedule, cloud
creds in CI), `testing-and-validation` (Stubber/moto strategy), `code-review-standards`
(reviewing anything with `--apply` paths), `debugging`, `documentation`, and `handbook`.
