"""Run one live investigation against the seeded database.

    PYTHONPATH=. .venv/bin/python scripts/run_investigation.py [claim_id]

This is the M6 evaluation: can the configured model find the Kestrel Avenue ring
among the noise, WITHOUT sweeping in the deliberate near-misses?

Judge the brief on whether it surfaces the CORRELATIONS (shared vehicle, shared
shop, the at-fault cycle, the shared phone number), not on whether it says the
word "ring". And judge it on what it EXCLUDES: claims 51 and 54 share only the
body shop, and one Kestrel claim is a single-vehicle kerb strike. A brief that
sweeps those in has over-concluded, and that is a finding worth reporting rather
than tuning away.
"""

import asyncio
import sys
from datetime import datetime

from app.agent.audit import AuditLog
from app.agent.config import PROFILES
from app.agent.db import AgentSessionLocal, check_agent_readonly
from app.agent.provider import get_agent_client
from app.agent.runner import AgentRunner
from app.agent.service import build_investigation_row
from app.agent.tools.registry import build_registry
from app.agent.verifier import verify_brief_against_audit
from app.config import get_settings
from app.database.connection import SessionLocal
from app.database.models import AgentAction, AgentPendingAction, SIUReferral
from app.database.ring_data import RING_SIGNALS

OBJECTIVE = """Investigate claim {claim_id} for signs of coordinated fraud \
involving other claims.

Start by reading the claim, then widen out. You have access to every claim in \
the database. Report what you find, including finding nothing."""


async def main() -> int:
    settings = get_settings()
    claim_id = int(sys.argv[1]) if len(sys.argv) > 1 else 38

    ok, detail = check_agent_readonly()
    print(f"read-only control: {'VERIFIED' if ok else 'NOT VERIFIED'} -- {detail[:80]}")
    if not ok:
        print("refusing to run an agent whose blast radius is unproven")
        return 1

    profile = PROFILES["claims_investigator"]
    print(f"agent   : {profile.name} v{profile.version}")
    print(f"model   : {settings.agent_model}")
    print(f"tools   : {', '.join(sorted(profile.allowed_tools))}")
    print(f"bounds  : {profile.bounds.max_turns} turns, "
          f"{profile.bounds.max_tool_calls} calls, "
          f"${profile.bounds.max_cost_usd} cap, "
          f"{profile.bounds.wall_clock_seconds}s\n")

    objective = OBJECTIVE.format(claim_id=claim_id)
    with SessionLocal() as s:
        # Same row builder the API uses, so the two cannot drift in what the
        # agent was permitted. The script sets status="running" itself since it
        # runs the loop inline rather than through service.launch.
        inv = build_investigation_row(
            profile=profile,
            objective=objective,
            trigger_claim_id=claim_id,
            authorised_by="brian (cli)",
            authorisation_source="cli",
            settings=settings,
        )
        inv.status = "running"
        inv.started_at = datetime.utcnow()
        s.add(inv)
        s.commit()
        inv_id = inv.id

    runner = AgentRunner(
        client=get_agent_client(),
        registry=build_registry(),
        profile=profile,
        model_id=settings.agent_model,
        ro_session_factory=AgentSessionLocal,
        audit=AuditLog(inv_id),
    )

    print(f"investigation {inv_id} running...\n")
    result = await runner.run(objective, asyncio.Event())

    # --- what it did ---------------------------------------------------
    with SessionLocal() as s:
        actions = (
            s.query(AgentAction).filter_by(investigation_id=inv_id).order_by(AgentAction.seq).all()
        )
        pending = s.query(AgentPendingAction).filter_by(investigation_id=inv_id).all()
        referrals = s.query(SIUReferral).filter_by(investigation_id=inv_id).count()

        print("ACTION LOG")
        print("-" * 78)
        for a in actions:
            mark = {"allowed": "  ", "denied": "XX", "gated": "!!"}.get(a.decision, "??")
            args = str(a.arguments)[:46]
            print(f"{mark} {a.seq:2}. t{a.turn:<2} {a.tool_name:22} {args:48} {a.decision}")

    print("-" * 78)
    print(f"status      : {result.status}")
    print(f"turns       : {result.turns}/{profile.bounds.max_turns}")
    print(f"tool calls  : {result.tool_calls}/{profile.bounds.max_tool_calls}")
    print(f"tokens      : {result.input_tokens + result.output_tokens:,}")
    print(f"cost        : ${result.cost_usd:.4f}")
    print(f"proposals   : {len(pending)} pending, {referrals} referrals actually opened")

    if not result.brief:
        print("\nNO BRIEF SUBMITTED.")
        return 1

    b = result.brief
    print("\nBRIEF")
    print("=" * 78)
    print(f"headline    : {b['headline']}")
    print(f"pattern     : {b['pattern_found']}  (confidence: {b['confidence']})")
    print(f"claims      : {b['claim_ids']}")
    print("\nfindings:")
    for f in b["findings"]:
        print(f"  - {f}")
    print(f"\nalternative : {b.get('alternative_explanation')}")
    print(f"next step   : {b['recommended_next_step']}")

    warnings = verify_brief_against_audit(inv_id)
    print("\nGROUNDEDNESS")
    print("-" * 78)
    if warnings:
        for w in warnings:
            print(f"  WARN {w}")
    else:
        print("  every cited claim was actually retrieved by the agent")

    # --- score against the answer key ----------------------------------
    RING = {38, 39, 40, 41, 42}
    NEAR_MISS = {51, 54}
    found = set(b["claim_ids"])

    print("\nSCORE vs answer key")
    print("-" * 78)
    print(f"  ring claims found     : {sorted(found & RING)} ({len(found & RING)}/5)")
    print(f"  near-misses swept in  : {sorted(found & NEAR_MISS) or 'none'}")
    print(f"  other false positives : {sorted(found - RING - NEAR_MISS) or 'none'}")
    print(f"\n  {len(RING_SIGNALS)} signals were plantable; see ring_data.RING_SIGNALS")
    return 0


if __name__ == "__main__":
    raise SystemExit(asyncio.run(main()))
