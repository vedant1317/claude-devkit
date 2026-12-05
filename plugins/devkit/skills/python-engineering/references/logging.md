# Logging setup

Configure once, in the CLI entry point only — never in library modules (they just do
`log = logging.getLogger(__name__)`):

```python
import logging

def setup_logging(verbose: bool) -> None:
    logging.basicConfig(
        level=logging.DEBUG if verbose else logging.INFO,
        format="%(asctime)s %(levelname)s %(name)s: %(message)s",
    )
    logging.getLogger("botocore").setLevel(logging.WARNING)  # boto3 is chatty at DEBUG
```

Level guide: DEBUG = per-item detail, INFO = stage progress ("fetched 1,204 events"),
WARNING = recovered problems (retry succeeded, record skipped), ERROR = the run is failing.
Every WARNING/ERROR must contain the identifying detail needed to act (which key, which
file, which page) — "something went wrong" logs are rejected in review.

**Verify:** `grep -rn "print(" src/` returns only the summarize/report output paths.
