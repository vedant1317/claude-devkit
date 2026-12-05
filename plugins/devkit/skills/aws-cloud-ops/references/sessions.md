# boto3 sessions and clients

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
