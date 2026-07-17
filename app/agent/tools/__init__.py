"""Every tool the agent can reach.

The blast radius of this agent is `ls app/agent/tools/`. That is deliberate: a
reviewer asking "what can it do?" should be able to answer it by reading one
directory rather than tracing a framework.

Each tool declares its classification (read / write / report) and its
REVERSIBILITY. Reversibility is the axis that matters for approval gates
(roadmap A2): reading a claim is recoverable, opening an SIU referral on a
customer is not.
"""

from app.agent.tools.registry import ToolRegistry, ToolSpec, build_registry

__all__ = ["ToolRegistry", "ToolSpec", "build_registry"]
