# Claude API Recipes (Python, Anthropic SDK)

Copy-pasteable patterns, correct **as of mid-2026**. Model IDs, parameters, and prices
drift — when something 400s unexpectedly, check https://platform.claude.com/docs before
debugging your logic. `pip install anthropic`; key in `ANTHROPIC_API_KEY` (env, never code).

Models (mid-2026): `claude-opus-4-8` ($5/$25 per MTok — default for quality),
`claude-sonnet-5` ($3/$15 — high-volume production), `claude-haiku-4-5` ($1/$5 — simple
fast tasks). Never invent date-suffixed IDs; use these exact strings.

## 1. Basic call — with the error handling you actually need

```python
import anthropic

client = anthropic.Anthropic()  # reads ANTHROPIC_API_KEY

class RetryLater(Exception): pass       # your backoff/queue layer handles these
class TruncatedOutput(Exception): pass

def ask(prompt: str, system: str = "") -> str | None:   # None = refused; show a graceful message
    try:
        response = client.messages.create(
            model="claude-opus-4-8",
            max_tokens=16000,          # generous; truncation is a bug you caused
            system=system or anthropic.NOT_GIVEN,
            messages=[{"role": "user", "content": prompt}],
        )
    except anthropic.RateLimitError:
        raise RetryLater("rate limited")          # SDK already retried twice
    except anthropic.APIStatusError as e:
        if e.status_code >= 500:
            raise RetryLater(f"server error {e.status_code}")
        raise                                      # 4xx = your request is wrong; don't retry
    except anthropic.APIConnectionError:
        raise RetryLater("network")

    # Check WHY it stopped before reading content
    if response.stop_reason == "refusal":
        return None                                # caller shows a graceful message
    if response.stop_reason == "max_tokens":
        raise TruncatedOutput()                    # raise limit or stream; never parse partial

    return next(b.text for b in response.content if b.type == "text")
```

Thinking on current models: `thinking={"type": "adaptive"}` — the model decides when/how
much. Depth via `output_config={"effort": "low"|"medium"|"high"|"xhigh"|"max"}`. Do **not** use
`budget_tokens` or `temperature`/`top_p` on Opus 4.7+ — both return 400.

## 2. Streaming (anything long, or user-facing latency)

```python
with client.messages.stream(
    model="claude-opus-4-8",
    max_tokens=64000,                              # streaming lifts the timeout concern
    messages=[{"role": "user", "content": prompt}],
) as stream:
    for text in stream.text_stream:
        print(text, end="", flush=True)            # or push to SSE/websocket
    final = stream.get_final_message()             # complete message + usage
```

Rule of thumb: non-streaming `max_tokens` ≤ ~16K (HTTP timeout risk above that);
streaming for anything bigger or interactive.

## 3. Structured output — the reliable way

```python
from pydantic import BaseModel

class Contact(BaseModel):
    name: str
    email: str
    urgency: str          # consider Literal["low","medium","high"]

def extract_contact(text: str) -> Contact | None:
    for attempt in range(2):                       # one retry, then fail gracefully
        response = client.messages.parse(
            model="claude-sonnet-5",
            max_tokens=1024,
            messages=[{"role": "user", "content":
                f"Extract the contact from:\n<message>{text}</message>"}],
            output_format=Contact,
        )
        if response.parsed_output is not None:
            return response.parsed_output
    return None                                    # caller's fallback path
```

`parse()` constrains generation to the schema and validates. Still treat the values as
untrusted data (an extracted "email" goes through your normal validation before use).

## 4. Tool use — manual loop (use this shape when you need approval gates)

```python
tools = [{
    "name": "get_open_alerts",
    "description": "List currently open alerts. Call when the user asks about "
                   "current alert status.",              # say WHEN to call, not just what
    "input_schema": {
        "type": "object",
        "properties": {"severity": {"type": "string", "enum": ["low", "high", "all"]}},
        "required": ["severity"],
        "additionalProperties": False,
    },
    "strict": True,                                # guarantees input matches the schema
}]

messages = [{"role": "user", "content": user_input}]
for _ in range(10):                                # ALWAYS cap agent loops
    response = client.messages.create(
        model="claude-opus-4-8", max_tokens=16000, tools=tools, messages=messages)

    if response.stop_reason != "tool_use":
        break

    messages.append({"role": "assistant", "content": response.content})
    results = []
    for block in response.content:
        if block.type == "tool_use":
            out = run_tool(block.name, block.input)    # your code; validate inputs
            results.append({"type": "tool_result",
                            "tool_use_id": block.id, "content": out})
    # ALL results in ONE user message — splitting them degrades parallel tool use
    messages.append({"role": "user", "content": results})
```

For simple cases the SDK tool runner (`@beta_tool` decorator +
`client.beta.messages.tool_runner(...)`) removes the loop boilerplate. Use the manual
loop when you need human approval before destructive tools — check `block.name` against
an allowlist and confirm before executing.

## 5. Prompt caching

```python
response = client.messages.create(
    model="claude-opus-4-8",
    max_tokens=16000,
    system=[{
        "type": "text",
        "text": BIG_STABLE_SYSTEM_PROMPT,          # frozen — no timestamps, no user data
        "cache_control": {"type": "ephemeral"},    # 5-min TTL; {"type": "ephemeral", "ttl": "1h"} for bursty
    }],
    messages=[{"role": "user", "content": user_question}],   # volatile goes here
)
assert_cache_works = response.usage.cache_read_input_tokens  # >0 on 2nd call or you
                                                             # have a silent invalidator
```

Caching is a byte-exact **prefix** match (tools → system → messages order). Killers:
`datetime.now()` in the system prompt, unsorted `json.dumps`, per-user tool sets — and
prefixes below the model's minimum cacheable length (~4096 tokens on Opus-class models,
per docs mid-2026), which are silently not cached at all.
Reads cost ~0.1×; writes ~1.25× at the default 5-min TTL (pays for itself on the second
request) or ~2× at 1h TTL (needs roughly three reuses to break even).

## 6. Batches — 50% off for offline work

```python
from anthropic.types.message_create_params import MessageCreateParamsNonStreaming
from anthropic.types.messages.batch_create_params import Request

batch = client.messages.batches.create(requests=[
    Request(custom_id=f"item-{i}",
            params=MessageCreateParamsNonStreaming(
                model="claude-haiku-4-5", max_tokens=200,
                messages=[{"role": "user", "content": f"Classify: {text}"}]))
    for i, text in enumerate(items)
])
# Poll batches.retrieve(batch.id) until processing_status == "ended",
# then iterate batches.results(batch.id) — results are UNORDERED, key by custom_id.
```

Right for: nightly classification/audit jobs, backfills, eval runs. Wrong for anything
a user is waiting on (completion up to 24h, usually < 1h).

## 7. Counting tokens / cost estimation

```python
n = client.messages.count_tokens(
    model="claude-opus-4-8",
    messages=[{"role": "user", "content": big_text}],
).input_tokens
est_cost = n * 5 / 1_000_000                       # Opus 4.8 input, mid-2026
```

Never use tiktoken for Claude — it's OpenAI's tokenizer and undercounts 15–20%+.

## 8. What NOT to write (stale patterns that now 400)

- `thinking={"type": "enabled", "budget_tokens": N}` → use `{"type": "adaptive"}`.
- `temperature=0.7, top_p=0.9` on Opus 4.7+ → remove; steer with prompting.
- Assistant prefill (final `{"role": "assistant", "content": "{"}` message) → use
  structured outputs instead.
- Date-suffixed model IDs from memory (`claude-sonnet-4-6-2025...`) → exact IDs above.
- `output_format` as a top-level create() param → `output_config={"format": ...}`
  (the `parse()` helper handles this for you).
