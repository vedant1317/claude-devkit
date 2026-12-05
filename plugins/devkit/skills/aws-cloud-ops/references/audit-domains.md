# The audit domains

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
