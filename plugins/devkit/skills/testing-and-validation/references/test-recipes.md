# Test Recipes

Copy-pasteable, known-good harnesses for the house stacks. Each recipe ends with a smoke
test — get that passing before writing your own tests. Versions current as of mid-2026;
pin what your lockfile already has rather than blindly upgrading.

## Contents

1. [Express API — vitest + supertest + mongodb-memory-server](#1-express-api)
2. [React 19 component — vitest + React Testing Library](#2-react-component)
3. [Python pipeline module — pytest](#3-python-pipeline-module)
4. [boto3 — moto (whole-service) and Stubber (exact calls)](#4-boto3)

---

## 1. Express API

Precondition: your app is exported without `.listen()` — supertest boots it per request.

```js
// src/app.js  — export the app; server.js does app.listen()
import express from "express";
import auditRoutes from "./routes/audits.js";
const app = express();
app.use(express.json());
app.use("/api/audits", auditRoutes);
export default app;
```

```bash
npm i -D vitest supertest mongodb-memory-server
```

```js
// vitest.config.js
import { defineConfig } from "vitest/config";
export default defineConfig({
  test: { globals: true, environment: "node", setupFiles: ["./tests/setup.js"] },
});
```

```js
// tests/setup.js — fresh in-memory Mongo per suite, clean collections per test
import { MongoMemoryServer } from "mongodb-memory-server";
import mongoose from "mongoose";
import { beforeAll, afterAll, afterEach } from "vitest";

let mongod;
beforeAll(async () => {
  mongod = await MongoMemoryServer.create();
  await mongoose.connect(mongod.getUri());
});
afterEach(async () => {
  for (const c of Object.values(mongoose.connection.collections)) await c.deleteMany({});
});
afterAll(async () => {
  await mongoose.disconnect();
  await mongod.stop();
});
```

```js
// tests/audits.test.js — smoke test + the pattern to copy
import request from "supertest";
import { describe, it, expect } from "vitest";
import app from "../src/app.js";
import { Audit } from "../src/models/audit.js";

describe("POST /api/audits", () => {
  it("creates an audit and returns 201 with its id", async () => {
    const res = await request(app)
      .post("/api/audits")
      .send({ region: "ap-south-1", type: "eip" });
    expect(res.status).toBe(201);
    expect(res.body).toMatchObject({ region: "ap-south-1", type: "eip" });
    // assert through the seam: the document really exists
    const doc = await Audit.findById(res.body._id);
    expect(doc).not.toBeNull();
  });

  it("returns 400 with a message when region is missing", async () => {
    const res = await request(app).post("/api/audits").send({ type: "eip" });
    expect(res.status).toBe(400);
    expect(res.body.error).toMatch(/region/i);
  });
});
```

Run: `npx vitest run`. Auth’d routes: generate a real JWT with your test secret in a helper
(`tests/helpers/auth.js`) and pass ``.set("Authorization", `Bearer ${token}`)`` — do not mock
the auth middleware; it is exactly the thing that breaks.

Outbound HTTP from the API: mock the *client module you own*
(`vi.mock("../src/lib/awsClient.js")`), never `fetch` globally scattered per test.

---

## 2. React component

```bash
npm i -D vitest @testing-library/react @testing-library/user-event @testing-library/jest-dom jsdom
```

```js
// vitest.config.js (frontend)
import { defineConfig } from "vitest/config";
import react from "@vitejs/plugin-react";
export default defineConfig({
  plugins: [react()],
  test: { globals: true, environment: "jsdom", setupFiles: ["./src/tests/setup.js"] },
});
```

```js
// src/tests/setup.js
import "@testing-library/jest-dom/vitest";
```

```jsx
// src/components/AuditForm.test.jsx — the pattern to copy
import { render, screen, waitFor } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { describe, it, expect, vi, beforeEach } from "vitest";
import AuditForm from "./AuditForm.jsx";
import * as api from "../lib/api.js";

vi.mock("../lib/api.js"); // mock the I/O module, not the component's internals

describe("AuditForm", () => {
  beforeEach(() => vi.resetAllMocks());

  it("submits the region and shows the run id", async () => {
    api.createAudit.mockResolvedValue({ _id: "abc123" });
    const user = userEvent.setup();
    render(<AuditForm />);

    await user.selectOptions(screen.getByRole("combobox", { name: /region/i }), "ap-south-1");
    await user.click(screen.getByRole("button", { name: /run audit/i }));

    expect(await screen.findByText(/run abc123 started/i)).toBeInTheDocument();
    expect(api.createAudit).toHaveBeenCalledWith({ region: "ap-south-1" });
  });

  it("shows the API error and keeps the form enabled", async () => {
    api.createAudit.mockRejectedValue(new Error("quota exceeded"));
    const user = userEvent.setup();
    render(<AuditForm />);
    await user.click(screen.getByRole("button", { name: /run audit/i }));

    expect(await screen.findByRole("alert")).toHaveTextContent(/quota exceeded/i);
    expect(screen.getByRole("button", { name: /run audit/i })).toBeEnabled();
  });
});
```

Rules baked into this recipe: query by role/name (what a user perceives); `userEvent`, not
`fireEvent` (real event sequences); `findBy*`/`waitFor` for async — never a bare `setTimeout`.
React Router components: wrap render in `<MemoryRouter initialEntries={["/audits/1"]}>`.

---

## 3. Python pipeline module

Layout assumption (script-pipeline style): `src/pipeline/{fetch.py,parse.py,summarize.py}`,
entry point `src/main.py`, tests in `tests/`.

```bash
python -m venv .venv && source .venv/bin/activate
pip install pytest pytest-cov responses freezegun
```

```ini
# pyproject.toml (or pytest.ini)
[tool.pytest.ini_options]
testpaths = ["tests"]
addopts = "-q"
```

```python
# tests/conftest.py — shared fixtures live here, auto-discovered
import json, pathlib, pytest

FIXTURES = pathlib.Path(__file__).parent / "fixtures"

@pytest.fixture
def cloudtrail_event():
    """One real, sanitized CloudTrail record. Trim to fields the code reads + a few extras."""
    return json.loads((FIXTURES / "cloudtrail_event.json").read_text())
```

```python
# tests/test_parse.py — the pattern to copy
import pytest
from pipeline.parse import extract_actor, ParseError

def test_extracts_iam_user_from_event(cloudtrail_event):
    actor = extract_actor(cloudtrail_event)
    assert actor == {"type": "IAMUser", "name": "audit-bot", "mfa": False}

def test_raises_parse_error_on_missing_identity(cloudtrail_event):
    del cloudtrail_event["userIdentity"]
    with pytest.raises(ParseError, match="userIdentity"):
        extract_actor(cloudtrail_event)

@pytest.mark.parametrize("arn,expected", [
    ("arn:aws:iam::123456789012:user/alice", "alice"),
    ("arn:aws:sts::123456789012:assumed-role/Admin/session", "Admin/session"),
])
def test_name_from_arn(arn, expected):
    from pipeline.parse import name_from_arn
    assert name_from_arn(arn) == expected
```

```python
# tests/test_fetch.py — mock HTTP with `responses`; files with tmp_path
import responses
from pipeline.fetch import download_report

@responses.activate
def test_download_writes_report_to_disk(tmp_path):
    responses.get("https://example.com/report.csv", body="id,cost\n1,3.50")
    out = download_report("https://example.com/report.csv", dest_dir=tmp_path)
    assert out.read_text().startswith("id,cost")
```

Time-dependent logic: `from freezegun import freeze_time` then
`with freeze_time("2026-07-01"):`. Never assert against `datetime.now()` unfrozen.

Run: `pytest -q`; coverage map: `pytest --cov=src --cov-report=term-missing`.

---

## 4. boto3

Two tools, one decision rule: **moto** when you want a fake AWS you can create resources in
and run a whole flow against; **Stubber** when the exact request parameters and error/paging
behavior *are* the thing under test.

Both require fake credentials set before any client exists — this is the guard against
touching the real account:

```python
# tests/conftest.py
import os, pytest

@pytest.fixture(autouse=True)
def aws_credentials(monkeypatch):
    monkeypatch.setenv("AWS_ACCESS_KEY_ID", "testing")
    monkeypatch.setenv("AWS_SECRET_ACCESS_KEY", "testing")
    monkeypatch.setenv("AWS_SESSION_TOKEN", "testing")
    monkeypatch.setenv("AWS_DEFAULT_REGION", "ap-south-1")
```

### moto — whole-service flow (EIP audit example)

```bash
pip install 'moto[ec2,iam,s3]'
```

```python
# tests/test_eip_audit.py
import boto3
from moto import mock_aws
from pipeline.eip_audit import find_unattached_eips

@mock_aws
def test_flags_only_unattached_eips():
    ec2 = boto3.client("ec2", region_name="ap-south-1")
    attached = ec2.allocate_address(Domain="vpc")
    orphan = ec2.allocate_address(Domain="vpc")
    # attach one EIP to a real (mocked) instance
    ami = "ami-12345678"  # moto accepts any ami id
    instance = ec2.run_instances(ImageId=ami, MinCount=1, MaxCount=1)["Instances"][0]
    ec2.associate_address(AllocationId=attached["AllocationId"],
                          InstanceId=instance["InstanceId"])

    result = find_unattached_eips(region="ap-south-1")

    assert [r["AllocationId"] for r in result] == [orphan["AllocationId"]]
```

Important: code under test must create its boto3 client *inside* the function or accept it
as a parameter. A module-level `client = boto3.client(...)` is created at import time,
before moto patches anything — a common cause of "mock not working".

### Stubber — pin exact params, pagination, and errors

```python
# tests/test_trail_lookup.py
import boto3, pytest
from botocore.stub import Stubber
from pipeline.trail import recent_console_logins

def test_paginates_and_pins_request_params():
    client = boto3.client("cloudtrail", region_name="ap-south-1")
    stub = Stubber(client)
    expected_params = {
        "LookupAttributes": [{"AttributeKey": "EventName", "AttributeValue": "ConsoleLogin"}],
        "MaxResults": 50,
    }
    stub.add_response("lookup_events",
        {"Events": [{"EventId": "e1"}], "NextToken": "t1"}, expected_params)
    stub.add_response("lookup_events",
        {"Events": [{"EventId": "e2"}]}, {**expected_params, "NextToken": "t1"})

    with stub:
        events = recent_console_logins(client)  # client injected — this is why
    assert [e["EventId"] for e in events] == ["e1", "e2"]
    stub.assert_no_pending_responses()

def test_surfaces_access_denied_clearly():
    client = boto3.client("cloudtrail", region_name="ap-south-1")
    stub = Stubber(client)
    stub.add_client_error("lookup_events", service_error_code="AccessDeniedException")
    with stub, pytest.raises(PermissionError, match="cloudtrail:LookupEvents"):
        recent_console_logins(client)
```

Stubber fails the test if the request params differ from `expected_params` or a stubbed
response goes unused — that strictness is the point. If it feels too strict for your test,
you wanted moto.
