"""Agent readiness gate — roadmap A1, the boot control expressed as a dependency.

WHY THIS MODULE EXISTS SEPARATELY
----------------------------------
The read-only boot check (app/main.py lifespan) proves the agent's blast-radius
control is actually in effect on THIS boot, against THIS database. Its verdict
has to be readable from two places that must not import each other:

- `app.main`, which runs the check at startup and writes the verdict here.
- `app.api.agent_routes`, which refuses to launch an investigation when the
  verdict is not "ok".

`app.main` already imports `app.api.*` to register routers, so a route module
importing `app.main` to read the verdict would be a circular import. This tiny
module is the seam both sides share instead.

WHAT IT GATES, AND WHAT IT DELIBERATELY DOES NOT
-------------------------------------------------
`require_agent_ready` guards ONLY the launch of a new investigation. Reading a
past investigation's audit trail, killing a stuck run, and approving or rejecting
a proposal are operations on the application's own database — they must remain
available even when the agent cannot currently be launched. A failed blast-radius
gate must never also hide the audit trail or trap a running agent.
"""

from fastapi import HTTPException, status

# Written by the app lifespan after the read-only boot check runs; read by the
# investigation-launch endpoint. Starts refusing until the check has proven the
# control present — configuration is not proof (ADR-0007).
AGENT_READY: dict = {"ok": False, "detail": "startup check has not run"}


def require_agent_ready() -> None:
    """FastAPI dependency: refuse to launch the agent unless its control is proven.

    503 rather than 500: the agent is a capability that is currently unavailable,
    not a request that errored. The detail carries the exact reason recorded at
    boot so an operator is not left guessing.
    """
    if not AGENT_READY["ok"]:
        raise HTTPException(
            status_code=status.HTTP_503_SERVICE_UNAVAILABLE,
            detail=f"agent unavailable: {AGENT_READY['detail']}",
        )
