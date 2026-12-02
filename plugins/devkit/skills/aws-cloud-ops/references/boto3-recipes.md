# boto3 Recipes — Copy-Pasteable

Companion to `aws-cloud-ops` SKILL.md. Python 3.11+, boto3, house region `ap-south-1`.
Every recipe assumes the session/config shape from SKILL.md step 2:

```python
import boto3
from botocore.config import Config
from botocore.exceptions import ClientError

BOTO_CFG = Config(region_name="ap-south-1",
                  retries={"max_attempts": 8, "mode": "adaptive"})

def make_session(env: str) -> boto3.Session:
    return boto3.Session(profile_name=f"arcon-{env}")

def assert_account(session: boto3.Session, expected: str) -> str:
    account = session.client("sts").get_caller_identity()["Account"]
    if account != expected:
        raise SystemExit(f"FATAL: profile resolves to account {account}, expected {expected}")
    return account
```

## Contents
1. [Pagination variants](#1-pagination-variants)
2. [IAM credential report (generate → poll → get)](#2-iam-credential-report)
3. [CloudTrail: lookup_events](#3-cloudtrail-lookup_events)
4. [CloudTrail: reading the S3 trail](#4-cloudtrail-s3-trail)
5. [EIP / EC2 cost sweeps](#5-eip--ec2-sweeps)
6. [AdministratorAccess detection (with group expansion)](#6-administratoraccess-detection)
7. [Error-handling taxonomy](#7-error-handling-taxonomy)
8. [Testing: Stubber vs moto](#8-testing-stubber-vs-moto)

## 1. Pagination variants

**Paginator (preferred — exists for most list/describe ops):**

```python
iam = session.client("iam", config=BOTO_CFG)
users = []
for page in iam.get_paginator("list_users").paginate():
    users.extend(page["Users"])
```

**Manual token loop** (ops without a paginator; token field name varies by API —
`NextToken`, `Marker`, or `IsTruncated`+`Marker`; check that API's docs):

```python
def list_all(client, op_name: str, result_key: str, **kwargs) -> list:
    items, token = [], None
    op = getattr(client, op_name)
    while True:
        resp = op(**kwargs, **({"Marker": token} if token else {}))
        items.extend(resp[result_key])
        if not resp.get("IsTruncated"):
            return items
        token = resp["Marker"]
```

**Pagination test trick** — prove your code walks pages without a 1000-item account:

```python
pages = iam.get_paginator("list_users").paginate(
    PaginationConfig={"MaxItems": 5, "PageSize": 2})   # forces 3 pages
```

## 2. IAM credential report

Async API: generate, poll, then fetch. Skipping the poll is the classic
`ReportNotPresentException` / stale-report bug.

```python
import csv, io, time

def get_credential_report(iam, timeout_s: int = 60) -> list[dict]:
    deadline = time.monotonic() + timeout_s
    while True:
        state = iam.generate_credential_report()["State"]
        if state == "COMPLETE":
            break
        if time.monotonic() > deadline:
            raise TimeoutError("credential report not ready after %ss" % timeout_s)
        time.sleep(2)                      # CREDENTIAL_REPORT_POLL_SECONDS in config.py
    raw = iam.get_credential_report()["Content"].decode()   # CSV bytes
    return list(csv.DictReader(io.StringIO(raw)))
```

Report rows use string fields: dates are ISO strings or the literals `"N/A"`,
`"no_information"`, `"not_supported"` — parse defensively:

```python
from datetime import datetime, timezone

def parse_dt(value: str) -> datetime | None:
    if value in ("N/A", "no_information", "not_supported", ""):
        return None
    return datetime.fromisoformat(value.replace("Z", "+00:00"))

def age_days(value: str) -> int | None:
    dt = parse_dt(value)
    return None if dt is None else (datetime.now(timezone.utc) - dt).days
```

## 3. CloudTrail: lookup_events

~2 requests/second/region — run serially, let adaptive retry absorb the rest. Good for
≤ 90-day lookbacks at modest volume.

```python
import json
from datetime import datetime, timedelta, timezone

ct = session.client("cloudtrail", config=BOTO_CFG)
end = datetime.now(timezone.utc)
start = end - timedelta(days=7)

events = []
for page in ct.get_paginator("lookup_events").paginate(
    StartTime=start, EndTime=end,
    # Optional narrowing — ONE attribute per call:
    # LookupAttributes=[{"AttributeKey": "EventName", "AttributeValue": "ConsoleLogin"}],
    PaginationConfig={"PageSize": 50},     # CLOUDTRAIL_PAGE_SIZE
):
    for ev in page["Events"]:
        detail = json.loads(ev["CloudTrailEvent"])   # JSON *string*, not a dict!
        events.append({
            "event_time": ev["EventTime"].isoformat(),
            "event_name": ev["EventName"],
            "username":   ev.get("Username", ""),
            "source_ip":  detail.get("sourceIPAddress", ""),
            "read_only":  detail.get("readOnly", True),
            "error_code": detail.get("errorCode", ""),
            "raw": detail,                            # preserve for the raw stage
        })
```

Save the raw pages to `raw_data/` before any parsing (pipeline pattern,
`python-engineering`). `LookupAttributes` accepts exactly one attribute; multi-filter
means fetching broader and filtering in the parse stage.

## 4. CloudTrail: S3 trail

For > 90 days, high volume, or repeated re-analysis, read the trail's S3 bucket:
objects are `AWSLogs/<account>/CloudTrail/<region>/<yyyy>/<mm>/<dd>/*.json.gz`, each a
gzip'd JSON doc with a `Records` array.

```python
import gzip, json

s3 = session.client("s3", config=BOTO_CFG)

def trail_records(bucket: str, account: str, region: str, day: str):  # day="2026/07/01"
    prefix = f"AWSLogs/{account}/CloudTrail/{region}/{day}/"
    for page in s3.get_paginator("list_objects_v2").paginate(Bucket=bucket, Prefix=prefix):
        for obj in page.get("Contents", []):
            body = s3.get_object(Bucket=bucket, Key=obj["Key"])["Body"].read()
            yield from json.loads(gzip.decompress(body))["Records"]
```

No 2 req/s ceiling, no 90-day cap, and re-runs are free re-reads of files you already
downloaded — cache to `raw_data/` keyed by object key.

## 5. EIP / EC2 sweeps

```python
ec2 = session.client("ec2", config=BOTO_CFG)

# Unattached EIPs: an address with no AssociationId bills while idle (~$3.6/mo, early 2026)
unattached = [
    {"allocation_id": a["AllocationId"], "public_ip": a["PublicIp"],
     "tags": {t["Key"]: t["Value"] for t in a.get("Tags", [])}}
    for a in ec2.describe_addresses()["Addresses"]     # not paginated: EIPs cap at ~5/region
    if "AssociationId" not in a
]

# Long-stopped instances (EBS keeps billing)
stopped = []
for page in ec2.get_paginator("describe_instances").paginate(
        Filters=[{"Name": "instance-state-name", "Values": ["stopped"]}]):
    for r in page["Reservations"]:
        for i in r["Instances"]:
            reason = i.get("StateTransitionReason", "")   # "... (2026-05-01 10:22:33 GMT)"
            stopped.append({"instance_id": i["InstanceId"], "stopped_reason": reason})

# Unattached EBS volumes
volumes = []
for page in ec2.get_paginator("describe_volumes").paginate(
        Filters=[{"Name": "status", "Values": ["available"]}]):
    volumes.extend({"volume_id": v["VolumeId"], "size_gb": v["Size"],
                    "created": v["CreateTime"].isoformat()} for v in page["Volumes"])
```

Cost Explorer month-over-month (global endpoint — **us-east-1 only**, ~$0.01/request):

```python
ce = session.client("ce", config=Config(region_name="us-east-1",
                                        retries={"max_attempts": 8, "mode": "adaptive"}))
resp = ce.get_cost_and_usage(
    TimePeriod={"Start": "2026-06-01", "End": "2026-07-01"},
    Granularity="MONTHLY", Metrics=["UnblendedCost"],
    GroupBy=[{"Type": "DIMENSION", "Key": "SERVICE"}],
)
```

## 6. AdministratorAccess detection

`list_entities_for_policy` returns users, **groups**, and roles — the audit is wrong
unless group membership is expanded:

```python
ADMIN_ARN = "arn:aws:iam::aws:policy/AdministratorAccess"

def admin_principals(iam) -> dict:
    direct_users, groups, roles = [], [], []
    for page in iam.get_paginator("list_entities_for_policy").paginate(PolicyArn=ADMIN_ARN):
        direct_users += [u["UserName"] for u in page["PolicyUsers"]]
        groups       += [g["GroupName"] for g in page["PolicyGroups"]]
        roles        += [r["RoleName"] for r in page["PolicyRoles"]]

    via_group = []
    for g in groups:
        for page in iam.get_paginator("get_group").paginate(GroupName=g):
            via_group += [u["UserName"] for u in page["Users"]]

    return {"direct_users": direct_users, "groups": groups, "roles": roles,
            "users_via_group": via_group,
            "all_admin_users": sorted(set(direct_users) | set(via_group))}
```

(Complete coverage also means inline policies and customer-managed policies with
`"Action": "*", "Resource": "*"` — see the playbook for when that deeper pass is worth it.)

## 7. Error-handling taxonomy

```python
try:
    resp = client.some_call(**kwargs)
except ClientError as e:
    code = e.response["Error"]["Code"]
    if code in ("Throttling", "ThrottlingException", "RequestLimitExceeded"):
        raise            # shouldn't reach here with adaptive retries — if it does, slow down
    elif code in ("ExpiredToken", "ExpiredTokenException"):
        raise SystemExit(f"Session expired. Run: aws sso login --profile arcon-{env}")
    elif code in ("AccessDenied", "AccessDeniedException", "UnauthorizedOperation"):
        # For audits this can BE the finding; log action+resource from the message
        log.warning("access denied: %s", e.response["Error"]["Message"])
        raise
    elif code == "NoSuchEntity":
        return None      # commonly an expected "not found" — handle per call site
    else:
        raise            # unknown: fail loudly, never swallow
```

Never `except Exception: pass` around boto3 — a swallowed error in an audit produces a
false "clean" report, the worst possible failure for this tool class.

## 8. Testing: Stubber vs moto

- **Stubber** (botocore built-in): exact request/response assertion for one client.
  Best for unit-testing parsing/threshold logic against crafted responses — including
  pagination (queue two pages) and error paths (`add_client_error`).
- **moto**: a fake AWS you populate, best for flows spanning several calls
  (create users → generate report → audit them).

```python
# Stubber: two pages proves the pagination loop
from botocore.stub import Stubber
iam = boto3.client("iam", region_name="ap-south-1")
with Stubber(iam) as stub:
    stub.add_response("list_users",
        {"Users": [{"UserName": "a", "Path": "/", "UserId": "A"*16,
                    "Arn": "arn:aws:iam::1:user/a",
                    "CreateDate": datetime(2026, 1, 1)}],
         "IsTruncated": True, "Marker": "m1"},
        {})
    stub.add_response("list_users",
        {"Users": [{"UserName": "b", "Path": "/", "UserId": "B"*16,
                    "Arn": "arn:aws:iam::1:user/b",
                    "CreateDate": datetime(2026, 1, 1)}],
         "IsTruncated": False},
        {"Marker": "m1"})
    assert len(collect_users(iam)) == 2
```

Stubber errors if params don't match or a queued response goes unused — that strictness
is the point; if it feels too strict for the test, you wanted moto. Full recipes for
both: `testing-and-validation` → references/test-recipes.md.
