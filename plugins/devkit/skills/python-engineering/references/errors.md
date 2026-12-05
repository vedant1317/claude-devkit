# Error handling — loud, retried, then fatal

Rules, with the why:

- **Raise, don't return sentinels.** A caller can forget to check a return code; it cannot
  forget an exception. Define a small exception hierarchy when callers need to distinguish
  cases (`class FetchError(Exception)`), otherwise let the library's exception propagate.
- **Catch narrowly, at the level that can act.** `except botocore.exceptions.ClientError`
  where you can handle throttling; never `except Exception:` except at the very top of the
  CLI to log-and-exit-nonzero.
- **Retry network calls with exponential backoff + jitter**, bounded attempts, then raise:

```python
import logging, random, time

log = logging.getLogger(__name__)

def with_retry(fn, *, attempts: int = 5, base: float = 1.0, retryable: tuple = ()):
    """Call fn(); retry on `retryable` exceptions with exponential backoff."""
    for attempt in range(1, attempts + 1):
        try:
            return fn()
        except retryable as exc:
            if attempt == attempts:
                raise
            delay = min(base * 2 ** (attempt - 1) + random.uniform(0, 1), 60)
            log.warning("attempt %d/%d failed (%s); retrying in %.1fs",
                        attempt, attempts, exc, delay)
            time.sleep(delay)
```

  Note: boto3 has built-in retries (`aws-cloud-ops` covers configuring them) — do not
  stack this wrapper on top of boto3 calls; use it for `requests` and other raw HTTP.
- **Exit codes at the CLI boundary:** 0 success, non-zero failure, message to stderr.
  `sys.exit(main())` with `main() -> int` makes this testable.

**Verify:** kill the network mid-run (or point at a bogus endpoint). The run must end with
a non-zero exit and a log line saying what failed and after how many retries — not a
half-written output file. If a partial file is possible, write to a temp path and
`os.replace()` at the end (atomic on the same filesystem).
