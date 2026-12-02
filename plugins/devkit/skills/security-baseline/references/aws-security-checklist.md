# AWS Security Checklist

Account-level floor for the owner's AWS estate (uat and prod accounts, ap-south-1
typical). Every item has a CLI verification. Run top to bottom quarterly and before
granting anyone new access. Pairs with `aws-cloud-ops` and the owner's audit scripts
(IAM key-age, EIP, CloudTrail pipeline).

## 1. Root account

- Root has MFA, no access keys, and is not used for daily work.
```bash
aws iam get-account-summary --query 'SummaryMap.{RootMFA:AccountMFAEnabled,RootKeys:AccountAccessKeysPresent}'
# want: RootMFA=1, RootKeys=0
```

## 2. IAM users and keys

- Every human user has MFA; service access uses roles, not users, wherever possible.
- No access key older than 90 days — this is exactly what the owner's IAM
  credential-hygiene script enforces; run it per account:
```bash
python3 iam_key_age_audit.py --profile prod --max-age-days 90
# manual spot-check for one user:
aws iam list-access-keys --user-name deploy-bot \
  --query 'AccessKeyMetadata[].{Id:AccessKeyId,Created:CreateDate,Status:Status}'
```
- No user has two active keys long-term (two keys are for rotation windows only).
- Unused credentials disabled: generate the credential report and check
  `access_key_1_last_used_date`:
```bash
aws iam generate-credential-report && sleep 5
aws iam get-credential-report --query Content --output text | base64 -d > /tmp/cred_report.csv
```

## 3. Least-privilege policies

- No user/group/role attached to `AdministratorAccess` except the break-glass admin.
```bash
aws iam list-entities-for-policy \
  --policy-arn arn:aws:iam::aws:policy/AdministratorAccess \
  --query '{Users:PolicyUsers[].UserName,Roles:PolicyRoles[].RoleName}'
```
- Audit scripts run under a read-only policy listing exactly the actions they call
  (`iam:List*`, `iam:GenerateCredentialReport`, `iam:GetCredentialReport`,
  `cloudtrail:LookupEvents`, `ec2:DescribeAddresses`, `ec2:DescribeInstances`,
  `s3:GetBucketPublicAccessBlock`, `s3:ListAllMyBuckets`). The boto3 calls in the
  script are the authoritative action list — derive the policy from the code.
- No inline or customer policy contains `"Action": "*"` with `"Resource": "*"`:
```bash
for p in $(aws iam list-policies --scope Local --query 'Policies[].Arn' --output text); do
  v=$(aws iam get-policy --policy-arn "$p" --query 'Policy.DefaultVersionId' --output text)
  aws iam get-policy-version --policy-arn "$p" --version-id "$v" \
    --query 'PolicyVersion.Document' --output json | grep -q '"Action": "\*"' && echo "WILDCARD: $p"
done
```

## 4. CloudTrail

- A multi-region trail exists, is logging, and delivers to an S3 bucket that is
  private and has log-file validation on (the owner's CloudTrail pipeline reads from
  this bucket — if the trail stops, the pipeline goes silently stale).
```bash
aws cloudtrail describe-trails --query 'trailList[].{Name:Name,MultiRegion:IsMultiRegionTrail,Bucket:S3BucketName}'
aws cloudtrail get-trail-status --name <trail-name> --query '{Logging:IsLogging,LastDelivery:LatestDeliveryTime}'
```

## 5. S3 exposure

- Account-level Block Public Access ON:
```bash
aws s3control get-public-access-block --account-id $(aws sts get-caller-identity --query Account --output text)
# want all four flags true
```
- Enumerate any bucket that is an exception, and confirm each is intentionally public
  (static site) with a written reason:
```bash
for b in $(aws s3api list-buckets --query 'Buckets[].Name' --output text); do
  aws s3api get-public-access-block --bucket "$b" \
    --query 'PublicAccessBlockConfiguration.BlockPublicPolicy' --output text 2>/dev/null \
    | grep -qi false && echo "REVIEW: $b"
done
```

## 6. EC2 / network hygiene

- No security group open to `0.0.0.0/0` on 22 or 3389:
```bash
aws ec2 describe-security-groups \
  --filters Name=ip-permission.cidr,Values='0.0.0.0/0' \
  --query 'SecurityGroups[?IpPermissions[?FromPort==`22`||FromPort==`3389`]].GroupId'
```
- Unattached EIPs released (cost AND hygiene — the owner's EIP audit script covers
  this):
```bash
aws ec2 describe-addresses --query 'Addresses[?AssociationId==null].PublicIp'
```

## 7. GitHub Actions → AWS

- CI authenticates via OIDC role assumption (`aws-actions/configure-aws-credentials`
  with `role-to-assume`), not stored access keys. If a legacy repo still uses keys in
  repo secrets, migrating it to OIDC is the fix; rotating the key is the interim
  mitigation. See `deployment-cicd`.

## 8. uat vs prod separation

- Separate credentials/profiles per environment; the prod profile is never the
  default in `~/.aws/config` (prevents "ran it against prod by accident"):
```bash
grep -A2 '\[default\]' ~/.aws/config   # should not contain the prod account
```
- Audit scripts take `--profile` explicitly and print the resolved account ID at
  startup so wrong-account runs are visible in the first line of output.
