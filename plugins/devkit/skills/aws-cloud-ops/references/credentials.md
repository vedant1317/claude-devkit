# Credentials and profiles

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
