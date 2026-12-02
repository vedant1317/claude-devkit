---
name: aws-cloud-ops
description: Work with AWS professionally — credentials/profiles done right (SSO and roles
  over long-lived keys), boto3 patterns (sessions, pagination, retries, throttling), the
  audit-tooling domain (CloudTrail activity, IAM credential hygiene, unattached EIPs, cost
  sweeps), uat/prod isolation, read-only-by-default and dry-run discipline. Use this
  whenever code imports boto3 or a task mentions AWS, IAM, CloudTrail, EC2, EIP, S3, access
  keys, credential report, "keys older than 90 days", "unused resources", "AWS bill",
  "throttling/Rate exceeded", "which profile/account", or "run this against prod". Also
  load it before reviewing any script that could mutate cloud resources, when a user pastes
  an AccessDenied/ExpiredToken/ThrottlingException error, or when AWS keys appear anywhere
  near source code (that is an incident — see workflow step 1). Do NOT use for generic
  Python style (see `python-engineering`) or for Vercel/Render deploys (see
  `deployment-cicd`).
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

Set up once per machine. With IAM Identity Center (preferred):

```bash
aws configure sso   # follow prompts; name the profile arcon-uat, then repeat for arcon-prod
aws sso login --profile arcon-uat
```

Without SSO (small/legacy accounts), use an assumed role so the long-lived key holds
almost no power itself:

```ini
# ~/.aws/config
[profile arcon-uat]
role_arn = arn:aws:iam::111111111111:role/arcon-audit-ro
source_profile = base
region = ap-south-1

[profile arcon-prod]
role_arn = arn:aws:iam::222222222222:role/arcon-audit-ro
source_profile = base
region = ap-south-1
```

**Verify identity before every consequential run** — and make scripts do it too:

```bash
aws sts get-caller-identity --profile arcon-prod
```

If AWS keys are found in code, git history, a shared doc, or a `.env` that got committed:
stop the task, treat as an incident — rotate the key in IAM immediately (deactivate, create
new, then delete), then purge and audit per `security-baseline`. Deleting the file does not
un-leak the key.

**Common auth errors:** `ExpiredToken` → `aws sso login --profile <p>` (SSO sessions
expire; scripts should catch this and print exactly that command). `AccessDenied` → read
which action+resource the message names; fix the policy or accept the finding — never
"fix" by attaching a broader policy (least privilege, this file's IAM section).

### 2. boto3 sessions and clients

Build one session per environment, clients from it, with explicit retry config:

```python
import boto3
from botocore.config import Config

BOTO_CFG = Config(
    region_name="ap-south-1",
    retries={"max_attempts": 8, "mode": "adaptive"},  # adaptive backs off on throttling
)

def make_session(env: str) -> boto3.Session:
    return boto3.Session(profile_name=f"arcon-{env}")

session = make_session(args.env)          # args.env from the --env CLI flag
ct = session.client("cloudtrail", config=BOTO_CFG)
iam = session.client("iam", config=BOTO_CFG)   # IAM is global; region harmless
```

Why `mode="adaptive"`: it rate-limits client-side in response to throttling instead of
just retrying, which matters on CloudTrail's 2 req/s budget. With this config you do NOT
add your own retry wrapper around boto3 calls (double-retry multiplies delays); reserve
hand-rolled backoff for non-boto3 HTTP (`python-engineering` step 4).

**Verify:** log the account at startup — `session.client("sts").get_caller_identity()["Account"]`
— and refuse to proceed if it does not match the expected account for `--env`. This
one assertion is the uat/prod safety net.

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

Full playbooks with thresholds and rationale live in
`references/audit-playbooks.md`; recipes in `references/boto3-recipes.md`. Summary:

- **CloudTrail activity:** `lookup_events` for ≤ 90-day lookbacks and low volume (mind the
  2 req/s limit and the `CloudTrailEvent` nested-JSON-string field); read the S3 trail
  bucket instead when you need > 90 days, high volume, or repeated re-analysis. Feed
  results through the fetch→parse→summarize pipeline (`python-engineering`), preserving
  raw responses.
- **IAM credential hygiene:** generate the credential report (an async
  generate-then-poll-then-get flow — recipe in boto3-recipes.md), flag keys older than
  90 days, keys unused 90+ days, console users without MFA, root access keys (any = 
  critical). Detect `AdministratorAccess` via `list_entities_for_policy` on the managed
  policy ARN — and check groups, not just direct attachment.
- **Cost hygiene:** unattached EIPs (`describe_addresses` where no `AssociationId` —
  each idle EIP bills ~$3.6/month as of early 2026), long-stopped instances with EBS
  still billing, unattached volumes, old snapshots. Cost Explorer
  (`get_cost_and_usage`, us-east-1 only, $0.01/request) for the month-over-month view.
- **Environment split:** every finding record carries `env` and `account_id`; reports
  never mix environments in one table without labeling. Prod audits run with prod's
  read-only role — never with an admin profile "because it was configured".

### 5. Read-only by default; dry-run for mutations

Two enforcement layers, both required:

1. **IAM-level:** the audit role's policy contains only read actions (start from AWS
   managed `ReadOnlyAccess` or `SecurityAudit`, then narrow). Test it: attempt a mutation
   with the audit profile and confirm `AccessDenied`.
2. **Code-level:** any mutating command follows this shape —

```python
def release_eips(ec2, findings: list[dict], apply: bool) -> None:
    for f in findings:
        if not apply:
            log.info("[DRY-RUN] would release %s (%s)", f["allocation_id"], f["public_ip"])
            continue
        ec2.release_address(AllocationId=f["allocation_id"])
        log.info("released %s", f["allocation_id"])
```

Default is dry-run; `--apply` flips it; combining `--apply` with `--env prod` additionally
requires typing the account ID at a prompt. Print the dry-run plan and the applied result
so every mutation has a paper trail. Some EC2 APIs also accept `DryRun=True` (raises
`DryRunOperation` if allowed) — useful as an extra permission check, but it does not
replace your own flag: not all APIs support it.

**Verify:** run the mutating command with no flags — it must change nothing and say what
it *would* do. Then check CloudTrail for your own run: read-only audits should generate
zero non-`readOnly` events.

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
