# 7. Subscription-backed LLM provider via the Claude CLI

Date: 2026-07-16

## Status

Rejected — superseded by using an Anthropic API key directly.

We went with an API key instead. Testing runs on Haiku 4.5 with a ~1k-token
prompt, so API cost is a fraction of a cent per analysis, which does not justify
a second provider path carrying the overhead and caveats measured below.

This ADR is retained for the spike findings, which are not obvious and cost real
time to establish: `claude-agent-sdk` cannot be installed in this project
without breaking FastAPI's `starlette` pin, and `--allowed-tools ""` silently
fails to disable tools. Revisit if API cost ever becomes a reason to reconsider.

## Context

For local testing we wanted to exercise the FNOL analysis path using a Claude
Pro/Max subscription instead of consuming Anthropic API credits.

Two candidate transports were evaluated by spike.

### Rejected: `claude-agent-sdk` (Python)

The SDK authenticates with Claude Code's subscription login and would have been
the natural fit (`analyze_fnol` is already async). It is rejected on dependency
grounds:

    claude-agent-sdk -> mcp -> sse-starlette -> starlette>=1.6

Installing it into this project's venv forced these upgrades:

| Package           | Pinned  | Forced by SDK |
|-------------------|---------|---------------|
| starlette         | 0.36.3  | 1.3.1         |
| uvicorn           | 0.27.1  | 0.51.0        |
| pydantic-settings | 2.2.1   | >=2.5.2       |

`fastapi==0.109.2` requires `starlette>=0.36.3,<0.37.0`, so `uv pip check`
reported a broken tree. Adopting the SDK means upgrading the whole web stack to
gain a test-only capability. Not worth it.

### Chosen: `claude -p --output-format json` subprocess

Adds **zero** Python dependencies. The Agent SDK spawns the same CLI subprocess
internally, so calling the CLI directly costs no extra latency.

## Decision

Not adopted. Had we proceeded, the shape would have been a second LLM provider
selected by `LLM_PROVIDER` that shells out to the Claude CLI, with the API-key
provider remaining the default and the only supported production path.

## Consequences of the CLI approach (measured, for future reference)

Measured during the spike (Haiku 4.5, a ~60-word FNOL):

- **Harness overhead is large.** Each call carries ~20,000-26,000 input tokens
  of Claude Code system prompt, versus ~1,000 for the same prompt via the raw
  API. Under a subscription this is not billed in dollars, but it consumes
  subscription rate-limit budget far faster than the prompt size suggests.
  `--system-prompt` and `--exclude-dynamic-system-prompt-sections` do **not**
  meaningfully reduce it (~19,800 tokens still).
- **Latency is ~8-13s per call**, versus ~2-3s for the direct API, because the
  CLI process starts per request.
- **Cost figures become notional.** A subscription has no per-token charge. The
  CLI's reported `total_cost_usd` is what the call *would* have cost at API
  rates, inflated by the harness overhead. `UsageInfo` is populated from it and
  must be read as an estimate, not a charge.

### Tool lockdown (security-relevant)

`--allowed-tools ""` is a **no-op** — it does not disable tools. A spike that
asked the model to read a local canary file with `--allowed-tools ""` set
succeeded in reading it and echoed the file contents back, with no entry in
`permission_denials`.

FNOL documents are user-supplied and therefore an injection vector, so tools are
disabled with an explicit `--disallowed-tools` list (verified to block the
canary read). This list is a **denylist and must be reviewed when the CLI is
upgraded** — a tool added by a future version would not be covered.

### Error shape

On a non-success run (e.g. the model burns its turn budget attempting a tool)
the CLI returns `subtype: "error_max_turns"`, `is_error: true`, and **omits the
`result` key entirely**. Callers must not assume `result` is present.
