# RAG and Agents — Architecture Decision Guide

Companion to `ai-llm-apps` SKILL.md steps 1 and 5. Read before committing to a RAG
pipeline or an agent loop — both are frequently chosen for résumé reasons when a
simpler tier would ship faster and break less.

## 1. Context strategy: stuff first, retrieve when forced

Decision ladder for "the model needs to know about our documents":

1. **Stuff it** — corpus < ~100K tokens (a handbook, a codebase's docs, a product
   catalog): put it all in the (cached) system prompt. Zero retrieval bugs, zero infra.
   With prompt caching the repeated cost is ~0.1× — often cheaper than running an
   embedding pipeline.
2. **Stuff per-request** — corpus is big but each request concerns one identifiable
   document (this contract, this ticket): fetch that document by ID with normal code
   and include it. "Retrieval" by primary key beats vector search when you know the key.
3. **RAG** — corpus too large, no obvious key, questions span many documents, or the
   corpus changes constantly. Now you own a retrieval pipeline, and *its* quality —
   not the model — becomes the ceiling on answer quality.

## 2. RAG that works (when you truly need it)

Pipeline: chunk → embed → store → (query → retrieve → rerank →) generate with citations.

- **Chunking is where quality is won.** Split on natural boundaries (headings,
  paragraphs, functions), ~300–800 tokens, with the document title/section path
  prepended to every chunk ("Refund policy > Enterprise customers: …") so chunks are
  interpretable out of context. Blind fixed-size splitting is the #1 quality killer.
- **Retrieval**: embed the query, take top-k (start k=5–10) by cosine similarity.
  Hybrid (vector + keyword/BM25) noticeably beats vector-only on names, codes, and
  jargon. Storage: for < ~1M chunks, pgvector or SQLite-vec is plenty — a dedicated
  vector DB is rarely the right first move.
- **Generation**: pass chunks as clearly delimited context; instruct the model to
  answer *only* from context and to say "not found" otherwise; require citations
  (chunk IDs) so users and evals can verify.
- **Evaluate retrieval separately from generation.** For a set of real questions, check
  "did the right chunk appear in top-k?" (recall@k) before blaming the model. Most "RAG
  is dumb" complaints are retrieval misses.
- **Freshness**: re-embed changed documents on write (event-driven), not by nightly
  full rebuilds, once the corpus is non-trivial.

## 3. Agents: the loop, the guardrails, the cap

An agent = model + tools + loop: model picks a tool, your code executes it, result goes
back, repeat until done. Use one only when the steps genuinely can't be known in
advance — otherwise write a workflow (fixed sequence of calls + code), which is
testable and predictable.

Design rules:

- **Iteration cap, always** (10–20). A confused agent loops forever at your expense.
- **Tools are the security boundary.** The model can only do what tools allow. Scope
  them minimally: `query_orders(customer_id)` not `run_sql(query)`. Validate every
  input server-side — tool inputs are model output, i.e., untrusted.
- **Gate irreversibility.** Read-only tools run free; anything that writes, sends,
  deletes, or spends goes through confirmation (human, or a policy check) before
  execution. The manual loop (recipes §4) exists for exactly this.
- **Prompt injection is the attack surface.** If any tool returns untrusted content
  (web pages, emails, tickets), the model may be manipulated by it. After reading
  untrusted content, restrict the tool set the agent can invoke (no destructive tools),
  and never let fetched content authorize actions.
- **Observability from day one**: log every tool call with inputs/outputs, token usage
  per run, and the final transcript. Agent debugging without transcripts is impossible
  (`observability-and-incidents`).
- **Cost**: agents make N model calls per task with growing context. Estimate
  worst-case (cap × avg tokens) before shipping; consider a cheaper model for the loop
  with escalation to a stronger one when stuck.

## 4. Multi-agent: almost never first

One agent with good tools beats several coordinating agents until proven otherwise.
Legitimate split: a fan-out of independent subtasks (summarize 50 documents in
parallel) where subagents don't need each other's context. Illegitimate: "planner
agent + coder agent + reviewer agent" for a task one model handles in one loop — that's
paying triple context for coordination overhead.

## 5. MCP — Model Context Protocol

MCP is a standard protocol (open, adopted industry-wide as of 2025–26) that lets any
MCP-capable client (Claude Desktop/Code, IDEs, other vendors' agents) discover and call
your tools/resources — instead of you writing bespoke integration code per client.

- **Use existing MCP servers** when you want an agent to reach a third-party service
  (GitHub, Slack, databases) — check for an official server before writing glue code.
- **Build an MCP server** when you have a service/dataset that *multiple* AI clients
  should access: one server, every client gets the integration. A server is small — it
  exposes tools (functions with JSON schemas) and resources over stdio or HTTP; official
  SDKs (Python/TypeScript) handle the protocol.
- **Don't build one** for a single app calling its own functions — that's ordinary tool
  use; MCP's value is the N-clients standardization.
- Security: an MCP server is an API. AuthN/authZ, input validation, least privilege on
  what its tools can reach — `security-baseline` applies in full, plus the injection
  rule: content your server returns gets read by someone's model, and content the model
  sends you is untrusted.

## 6. Choosing, summarized

| Situation | Build |
|---|---|
| Known steps, needs language understanding at some steps | Workflow (calls + code) |
| Q&A over docs that fit in context | Stuffed (cached) prompt |
| Q&A over huge/changing corpus | RAG, evaluated retrieval-first |
| Open-ended task, recoverable errors, real tool needs | Single agent, capped + gated |
| Same tools needed by many AI clients | MCP server |
| "It would be cool if agents talked to each other" | No |
