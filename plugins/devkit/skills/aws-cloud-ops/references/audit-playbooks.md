# Audit Playbooks — What to Flag, Why, and What Happens Next

Companion to `aws-cloud-ops` SKILL.md step 4. This file is the *judgment* layer: what
each audit checks, the thresholds and their rationale, severity, and what a finding
does after it's found. Code recipes live in `boto3-recipes.md`. All thresholds belong
in `config.py` with a comment — this file is the comment's source.

## 1. IAM credential hygiene

Source: the credential report (recipe §2) + `list_entities_for_policy` (§6).

| Check | Threshold | Severity | Rationale |
|---|---|---|---|
| Root access key exists | any | **Critical** | Root is unconstrained by IAM policy; a root key is a skeleton key. Fix: delete the key, use IAM roles; root gets MFA and a locked-away password. |
| Root console login without MFA | — | **Critical** | Same blast radius, password-only. |
| Access key age | > 90 days (`KEY_AGE_THRESHOLD_DAYS`) | High | Old keys accumulate exposure (laptops, CI logs, ex-employees). 90 days matches common compliance baselines (CIS AWS Benchmark); tightening below 60 mostly generates rotation fatigue. |
| Access key unused | > 90 days (`KEY_INACTIVITY_THRESHOLD_DAYS`) | High | An unused-but-active key is pure risk, zero utility. Deactivate (reversible) before delete. |
| Key active but *never* used | > 30 days since creation | Medium | Usually a provisioning mistake; deactivate and see who complains (nobody will). |
| Console user without MFA | any active password | High | Password-only console access is phishable. |
| User with **two** active keys | both used recently | Medium | Two active keys is legitimate only mid-rotation; standing double keys mean rotation never completes. |
| Password age | > 90 days, no rotation policy | Low | Flag once at account level (password policy), not per user. |
| `AdministratorAccess` | any user beyond the break-glass set | High | Expand groups (recipe §6) — the direct-attach count is the *floor*. Every admin is an incident-blast-radius multiplier; the audit's output is the *list of names*, reviewed by a human who must justify each. |

**Report row shape** (one dict per finding — this consistency is what makes summaries
composable):

```json
{"env": "prod", "account_id": "222222222222", "check": "key_age",
 "severity": "high", "resource": "user/deploy-bot key AKIA...WXYZ",
 "value": 217, "threshold": 90, "recommendation": "rotate: create new, switch, deactivate old, delete after 7d"}
```

## 2. EIP / cost sweeps — decision table

Cost findings are **proposals, never actions**. The sweep's job ends at a ranked report;
a human decides. The full lifecycle:

1. Sweep flags candidates (unattached EIPs, stopped instances, available volumes,
   snapshots > 180 days).
2. Report goes to the owner (tag `owner`, else the team channel).
3. Owner either fixes it, or tags the resource `do-not-reap=<reason>` — the tag is the
   documented exemption, visible to every future sweep.
4. Only items that were flagged in **two consecutive sweeps**, have **no `do-not-reap`
   tag**, and are **individually listed** in the dry-run plan are ever passed to an
   `--apply` run — and prod `--apply` still requires the typed account confirmation.

| Finding | Flag when | Monthly cost (early 2026, ap-south-1 ballpark) | Before releasing/deleting, check |
|---|---|---|---|
| Unattached EIP | no `AssociationId` | ~$3.6 | DNS records still pointing at it (the classic weekend outage — an "idle" EIP reserved for failover); release ≠ reversible, the IP is gone |
| Stopped instance | stopped > 30 days | EBS: ~$0.09/GB gp3 | Is it a seasonal/DR box? AMI it first (`create_image`), then terminate |
| Available EBS volume | unattached > 30 days | same | Snapshot before delete; check `CreateTime` vs any instance's recent termination (might be mid-migration) |
| Old snapshots | > 180 days, not referenced by an AMI | ~$0.05/GB | AMI references (`describe_images` block-device mappings) — deleting a referenced snapshot breaks the AMI |
| Untagged resources | missing `project`/`env`/`owner` | n/a | This is its own finding — untagged means unattributable, which is why sweeps stall |

Never let the sweep script auto-release on a schedule. The savings are single-digit
dollars; the failure mode is an outage. Asymmetry decides.

## 3. CloudTrail activity review — the questions

A CloudTrail summary is useful only if it answers questions someone would act on.
The standing set, each a parse-stage filter over the fetched events:

| Question | Filter | Why it matters |
|---|---|---|
| Any root activity? | `userIdentity.type == "Root"` | Root should be unused; any event is investigated. |
| Failed console logins? | `eventName == "ConsoleLogin" && errorMessage` present | Spray/phishing signal; look at `sourceIPAddress` spread. |
| Access denied spikes? | `errorCode in ("AccessDenied", "Client.UnauthorizedOperation")` | Either a broken deploy or someone probing; per-principal count week-over-week. |
| Who mutated IAM? | `eventSource == "iam.amazonaws.com" && readOnly == false` | Privilege changes are the highest-value audit trail; every event here gets a name attached. |
| Security-config changes? | eventNames like `StopLogging`, `DeleteTrail`, `PutBucketPolicy`, `AuthorizeSecurityGroupIngress` | Attackers disable logging first; ingress changes are exposure changes. |
| New access keys created? | `eventName == "CreateAccessKey"` | Cross-reference with §1 — keys created outside the rotation process. |
| Activity from unexpected geographies/IPs? | `sourceIPAddress` not in known ranges | Needs a maintained known-ranges list in `config.py`; noisy without it, so build the list first. |

Summary output: one section per question, count + top offenders + link/pointer to raw
events (which live in `raw_data/`, so drill-down is a file open, not a re-fetch).

**Weekly cadence** is right for arcon-scale accounts (the 90-day `lookup_events` window
gives slack for missed weeks). Anything requiring same-day response (root usage,
StopLogging) belongs in an EventBridge rule → SNS alert, not in a batch audit — the
audit then verifies the alarm exists (see `observability-and-incidents`).

## 4. Severity → response mapping

| Severity | Response contract |
|---|---|
| Critical | Page/message a human today; audit exits non-zero (CI runs turn red) |
| High | Ticket/issue within the week, named owner |
| Medium | Batched into the monthly review |
| Low | Counted in the report; acted on when touching that resource anyway |

The mapping lives in the report generator, not in people's heads — a finding with no
response contract is noise, and noise teaches everyone to ignore the audit. If a check
consistently produces findings nobody acts on, either raise its threshold or delete the
check (`documentation` §5: things that lie or bore get pruned).

## 5. Adding a new audit module — checklist

1. One folder per module (`s3/`, `sg/`…), mirroring `iam/`/`eip/` structure; per-env
   output dirs (`feature-extension` worked example B).
2. Thresholds in `config.py` with a rationale comment sourced from this file's tables
   (add a row here first).
3. Fetch stage preserves raw API responses; findings carry
   `env/account_id/check/severity/resource/value/threshold/recommendation`.
4. Read-only verified: run once, then confirm your own CloudTrail events for the run
   are all `readOnly: true`.
5. Pagination proven with the `MaxItems/PageSize` trick (recipes §1).
6. First run cross-checked against the console count for one resource type.
