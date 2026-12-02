# The Staged Pipeline Pattern (fetch → parse → summarize)

The house architecture for any tool that pulls data from an API and reports on it.
This file is the contract; the worked example is CloudTrail-shaped because that is the
arcon use case, but the pattern applies to any source (billing exports, GitHub API,
log files).

## Why this shape

1. **APIs are slow, rate-limited, and sometimes paid; your parsing code is wrong on the
   first try.** Separating fetch from parse means a parsing bug costs a re-parse (seconds,
   free, offline), not a re-download (minutes to hours, throttled).
2. **Raw data is evidence.** An audit finding ("this key is 340 days old") must be
   traceable to the exact API response that produced it. Keeping raw responses on disk
   makes every report reproducible and disputable.
3. **Stages are independently testable.** Parse and summarize run offline against fixture
   files; only fetch needs credentials and network.

## The stage contract

Every stage obeys all five rules:

| Rule | Meaning |
|---|---|
| Single responsibility | fetch does I/O from the source, parse does interpretation, summarize does presentation. No stage does another's job — not even "just this one field". |
| Files as the interface | Stages communicate only through files in `data/`. No stage calls another's functions to get data. This is what makes them independently re-runnable. |
| Idempotent | Running a stage twice with the same inputs produces the same outputs. Outputs are keyed deterministically (by date/source), never by timestamp-of-run or UUID. |
| Overwrite own output only | A stage may overwrite files it owns; it never modifies its input directory. `parse` never touches `data/raw/`. |
| Fail whole, not half | On error, no plausible-but-incomplete output remains. Write to a temp file, `os.replace()` on success. |

## Directory and naming convention

```
data/
├── raw/
│   └── cloudtrail/
│       ├── 2026-07-01.json      # one file per day per source; verbatim API output
│       └── 2026-07-02.json
├── parsed/
│   └── cloudtrail/
│       └── 2026-07-01.jsonl     # one normalized record per line
└── reports/
    └── activity-2026-07-01_2026-07-07.md
```

- `data/` is gitignored. Fixture copies (redacted) live in `tests/fixtures/`.
- Keys are **content-based** (the date of the data), not run-based (when you ran it).
  This is what makes re-runs overwrite instead of accumulate.
- Raw files include a small envelope so they are self-describing:

```json
{"fetched_at": "2026-07-07T09:15:02Z", "source": "cloudtrail.lookup_events",
 "params": {"region": "ap-south-1", "day": "2026-07-01"}, "pages": 4,
 "events": [ ...verbatim API records... ]}
```

The envelope records *how* the data was fetched; the `events` array stays byte-for-byte
what the API returned. Do not rename, filter, or reformat fields here — that is parse's job.

## Worked example

CLI shape (see SKILL.md step 7 for the argparse scaffold):

```
arcon fetch     --env uat --days 7      # writes data/raw/cloudtrail/<day>.json per day
arcon parse                             # writes data/parsed/cloudtrail/<day>.jsonl
arcon summarize --out data/reports/     # writes the markdown report
arcon run-all   --env uat --days 7      # the three in sequence
```

### Stage 1 — fetch

```python
# fetch.py
import json, logging, os
from datetime import date, datetime, timedelta, timezone
from pathlib import Path

log = logging.getLogger(__name__)
RAW_DIR = Path("data/raw/cloudtrail")

def fetch_day(client, day: date, region: str) -> Path:
    """Fetch one UTC day of CloudTrail events; write verbatim JSON. Idempotent."""
    out = RAW_DIR / f"{day.isoformat()}.json"
    events, pages = [], 0
    paginator = client.get_paginator("lookup_events")   # pagination: see aws-cloud-ops
    start = datetime.combine(day, datetime.min.time(), tzinfo=timezone.utc)
    for page in paginator.paginate(StartTime=start, EndTime=start + timedelta(days=1)):
        events.extend(page["Events"])
        pages += 1
    envelope = {
        "fetched_at": datetime.now(timezone.utc).isoformat(),
        "source": "cloudtrail.lookup_events",
        "params": {"region": region, "day": day.isoformat()},
        "pages": pages,
        "events": events,
    }
    RAW_DIR.mkdir(parents=True, exist_ok=True)
    tmp = out.with_suffix(".json.tmp")
    tmp.write_text(json.dumps(envelope, default=str))
    os.replace(tmp, out)                                # atomic: no half-written files
    log.info("fetched %d events (%d pages) -> %s", len(events), pages, out)
    return out
```

Notes: `default=str` handles datetimes in API responses without inventing a schema;
`os.replace` guarantees a killed run leaves no truncated file. A `--skip-existing` flag is
a good addition for multi-day backfills: skip days whose raw file already exists, so a
crashed backfill resumes instead of restarting.

### Stage 2 — parse

```python
# parse.py
import json, logging, os
from pathlib import Path

log = logging.getLogger(__name__)
RAW_DIR, PARSED_DIR = Path("data/raw/cloudtrail"), Path("data/parsed/cloudtrail")

def parse_event(raw: dict) -> dict | None:
    """Normalize one CloudTrail event; None = skip (and caller logs why)."""
    detail = json.loads(raw["CloudTrailEvent"])          # the nested-JSON trap: see below
    return {
        "time": raw["EventTime"] if isinstance(raw["EventTime"], str) else str(raw["EventTime"]),
        "name": raw["EventName"],
        "user": detail.get("userIdentity", {}).get("arn", "UNKNOWN"),
        "source_ip": detail.get("sourceIPAddress"),
        "error": detail.get("errorCode"),                # present only on failed calls
        "read_only": detail.get("readOnly", True),
    }

def parse_all() -> None:
    PARSED_DIR.mkdir(parents=True, exist_ok=True)
    for raw_file in sorted(RAW_DIR.glob("*.json")):
        envelope = json.loads(raw_file.read_text())
        out, skipped = PARSED_DIR / f"{raw_file.stem}.jsonl", 0
        tmp = out.with_suffix(".jsonl.tmp")
        with tmp.open("w") as fh:
            for ev in envelope["events"]:
                try:
                    rec = parse_event(ev)
                except (KeyError, json.JSONDecodeError) as exc:
                    skipped += 1
                    log.warning("skipping event %s in %s: %s",
                                ev.get("EventId", "?"), raw_file.name, exc)
                    continue
                if rec:
                    fh.write(json.dumps(rec) + "\n")
        os.replace(tmp, out)
        if skipped:
            log.warning("%s: skipped %d/%d events", raw_file.name, skipped, len(envelope["events"]))
```

The skip policy is a decision, not an accident: individual malformed records are skipped
*with a counted warning*; a skip rate over ~1% should fail the run (add that check) because
it means the schema changed, not that a few records are odd.

**The nested-JSON trap:** CloudTrail's `lookup_events` returns each event's real payload as
a JSON *string* in the `CloudTrailEvent` field. Forgetting the inner `json.loads` is the
most common arcon-family bug. Details in `aws-cloud-ops` → `references/boto3-recipes.md`.

### Stage 3 — summarize

Reads `data/parsed/**/*.jsonl`, aggregates, writes the report. Rules: summarize never
touches the network and never re-derives fields parse should have produced (if you need a
new field, add it to parse and re-run parse). Refuse to summarize zero records without an
explicit `--allow-empty` — an empty report that looks successful is how silent fetch
failures become "the audit said everything was fine".

## Re-run scenarios (the contract in practice)

| Scenario | What you run | Why it works |
|---|---|---|
| Parsing bug found | fix code → `arcon parse && arcon summarize` | raw data on disk; no API calls |
| Yesterday's cron died mid-fetch | `arcon fetch --days 2 && arcon parse && arcon summarize` | fetch overwrites deterministically-named files; `--skip-existing` skips completed days |
| Need a new report format | `arcon summarize --format csv` | parsed data unchanged |
| API added a field you now need | extend `parse_event` → re-parse | the field was already captured verbatim in raw |
| Auditor disputes a finding | open the raw file for that day | raw is the evidence trail |

## When the pattern is overkill / needs more

- **Overkill:** a truly one-shot question ("how many EIPs right now?") can be a single
  30-line script that prints. Adopt the pipeline the moment output is kept, compared over
  time, or scheduled.
- **Needs more:** when volume outgrows JSON-per-day files (100s of MB), keep the stage
  contract but swap the storage: raw to S3, parsed to SQLite/Parquet. The contract (files
  as interface, idempotent, raw preserved) is the invariant; the formats are not. For
  schema decisions at that point see `database-design`; for slow-stage profiling see
  `performance-optimization`.
