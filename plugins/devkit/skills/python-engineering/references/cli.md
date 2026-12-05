# CLI ergonomics — argparse subcommands

One entry point, one subcommand per pipeline stage plus `run-all`:

```python
import argparse, sys

def main() -> int:
    parser = argparse.ArgumentParser(prog="arcon", description="AWS audit toolkit")
    parser.add_argument("-v", "--verbose", action="store_true")
    parser.add_argument("--env", choices=["uat", "prod"], default="uat",
                        help="target environment (default: uat)")
    sub = parser.add_subparsers(dest="command", required=True)

    p_fetch = sub.add_parser("fetch", help="pull raw data from AWS APIs")
    p_fetch.add_argument("--days", type=int, default=7, help="lookback window")
    sub.add_parser("parse", help="normalize raw data")
    sub.add_parser("summarize", help="produce the report")

    args = parser.parse_args()
    setup_logging(args.verbose)
    return {"fetch": cmd_fetch, "parse": cmd_parse, "summarize": cmd_summarize}[args.command](args)

if __name__ == "__main__":
    sys.exit(main())
```

Rules: every flag has `help=`; destructive or costly actions default to the safe choice
(default env is uat, never prod); anything that mutates real resources takes an explicit
`--apply`/`--no-dry-run` flag (see `aws-cloud-ops` for the rationale).

**Verify:** `arcon --help` and `arcon fetch --help` fully explain the tool to someone who
has never seen the code.
