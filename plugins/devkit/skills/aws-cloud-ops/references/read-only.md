# Read-only by default; dry-run for mutations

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
