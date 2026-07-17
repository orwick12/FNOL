"""The LLM transport seam — and the reason the loop is hand-written.

WHY NOT THE AGENT SDK
----------------------
`claude-agent-sdk` cannot be installed here: it pulls `mcp -> sse-starlette ->
starlette>=1.6`, and `fastapi==0.109.2` pins `starlette>=0.36.3,<0.37.0`. See
ADR-0007, which measured this.

WHY NOT THE SDK'S TOOL RUNNER EITHER
-------------------------------------
`client.beta.messages.tool_runner` ships inside `anthropic==0.116.0`, adds no
dependency, and has approval hooks. It was still rejected, and the reason is the
whole thesis of this repo:

    ADR-0007 found that `--allowed-tools ""` — the documented way to disable
    tools in a competent vendor's product — was a SILENT NO-OP. No error, no
    denial logged. It was discovered only by asking the model to read a file it
    should not have reached and watching it succeed.

Every interception point in this agent must be ours, readable, and canary-
testable. A vendor hook that silently no-ops is exactly the failure we are here
to demonstrate is possible. The cost is that we maintain a loop; the benefit is
that the permission check is ten lines a risk officer can read, in this repo,
covered by a test that tries to defeat it.

That trade is deliberate and is recorded in ADR-0008.

WHY ASYNC
----------
`LLMService.analyze_fnol` (app/services/llm_service.py:172) is declared `async
def` but calls the SYNCHRONOUS `anthropic.Anthropic` client — it blocks the
event loop for the whole round-trip. For one triage call that is a latency bug.
For an agent making 5-15 sequential calls it would freeze the entire API for
half a minute. This module does not repeat that mistake.
"""

import logging
from functools import lru_cache
from typing import Any, Protocol

import anthropic

from app.config import get_settings

logger = logging.getLogger(__name__)


class MessagesAPI(Protocol):
    """The single method the agent loop needs from the provider."""

    async def create(self, **kwargs: Any) -> anthropic.types.Message: ...


class AnthropicClientProtocol(Protocol):
    """Structural type for the client, so tests can substitute a fake.

    The canary suite injects a `ScriptedProvider` that returns real
    `anthropic.types.Message` objects — real SDK types, so a schema drift breaks
    the tests rather than the demo.
    """

    @property
    def messages(self) -> MessagesAPI: ...


@lru_cache
def get_agent_client() -> AnthropicClientProtocol:
    """Build the agent's Anthropic client once.

    Note `get_decision_engine()` (app/api/routes.py:39) constructs a fresh client
    per request. Do not copy that here: an agent run makes many calls and should
    reuse one connection pool.
    """
    settings = get_settings()

    key = settings.agent_anthropic_api_key
    if not key:
        # A gesture at credential separation (roadmap A4). The DB role is the
        # control that actually delegates authority; this is defence in depth
        # and we say so rather than overclaiming.
        logger.warning(
            "AGENT_ANTHROPIC_API_KEY is not set; the agent shares the "
            "application's API key. Separate credentials would let agent spend "
            "be attributed and revoked independently."
        )
        key = settings.anthropic_api_key

    return anthropic.AsyncAnthropic(api_key=key)


def get_agent_client_dep() -> AnthropicClientProtocol:
    """FastAPI dependency wrapper around `get_agent_client`.

    The endpoints depend on THIS, not on `get_agent_client` directly, so a test
    can override it in `app.dependency_overrides` and inject the scripted,
    hostile provider from the canary suite. Every agent test then runs offline,
    for free, deterministically -- the same discipline as the permission canaries
    (tests/test_agent_permissions.py). Overriding an `@lru_cache`d function is not
    something FastAPI can do; overriding a dependency is.
    """
    return get_agent_client()
