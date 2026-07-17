"""Offline tests for the investigation API + service layer.

Same discipline as the permission canaries: a scripted, offline Anthropic client,
zero API calls, real Postgres (the `postgres` marker). Nothing here touches
api.anthropic.com — a background agent run is driven by `ScriptedProvider`
injected through `get_agent_client_dep`.

THREE TIERS
-----------
(a) `run_and_finalise` semantics — direct `await`, no HTTP: proves started_at is
    set, brief_warnings are persisted, and an exception lands as status="error"
    rather than leaving the row stuck at "running".
(b) HTTP contract over seeded rows — a plain TestClient (no lifespan), so
    reconciliation does not touch the rows: status/actions/kill/approve/reject,
    including double-approve idempotency and the non-SIU 400.
(c) The 202 -> terminal contract — a lifespan TestClient with the scripted
    provider, polling status until the background run finishes.
"""

import asyncio
import time

import pytest
from fastapi.testclient import TestClient

from app.agent.config import PROFILES
from app.agent.provider import get_agent_client_dep
from app.agent.service import run_and_finalise
from app.config import get_settings
from app.database.connection import SessionLocal
from app.database.models import (
    AgentAction,
    AgentPendingAction,
    Investigation,
    SIUReferral,
)
from app.main import app
from tests.test_agent_permissions import MODEL, ScriptedProvider, _message, _tool_use

pytestmark = pytest.mark.postgres

# A real seeded claim the RO agent role can read (the Kestrel ring trigger).
RING_CLAIM = 38
PROFILE = PROFILES["claims_investigator"]


class BoomProvider:
    """A provider whose every call raises — to prove the error path."""

    def __init__(self) -> None:
        self.messages = self

    async def create(self, **kwargs):
        raise RuntimeError("provider exploded")


def _submit_brief_tool(**overrides) -> dict:
    args = {
        "headline": "Possible coordinated pattern",
        "pattern_found": True,
        "confidence": "medium",
        "claim_ids": [RING_CLAIM, 39],
        "findings": [f"claims {RING_CLAIM} and 39 share a repair shop"],
        "alternative_explanation": "could be an ordinary shared vendor",
        "recommended_next_step": "route to a human investigator",
    }
    args.update(overrides)
    return _tool_use("submit_brief", args, tid="tu_brief")


# ---------------------------------------------------------------------------
# Fixtures — real rows, cleaned up after.
# ---------------------------------------------------------------------------


def _new_investigation(status: str = "queued") -> int:
    settings = get_settings()
    with SessionLocal() as s:
        inv = Investigation(
            trigger_claim_id=None,
            objective="test",
            agent_name=PROFILE.name,
            agent_version=PROFILE.version,
            model_id=settings.agent_model,
            authorised_by="test",
            authorisation_source="test",
            authorisation_verified=False,
            db_role=settings.agent_db_role,
            tool_allowlist=sorted(PROFILE.allowed_tools),
            max_turns=PROFILE.bounds.max_turns,
            max_tool_calls=PROFILE.bounds.max_tool_calls,
            max_total_tokens=PROFILE.bounds.max_total_tokens,
            wall_clock_seconds=int(PROFILE.bounds.wall_clock_seconds),
            max_cost_usd=PROFILE.bounds.max_cost_usd,
            status=status,
        )
        s.add(inv)
        s.commit()
        return inv.id


def _cleanup(inv_id: int) -> None:
    with SessionLocal() as s:
        s.query(SIUReferral).filter_by(investigation_id=inv_id).delete()
        s.query(AgentPendingAction).filter_by(investigation_id=inv_id).delete()
        s.query(AgentAction).filter_by(investigation_id=inv_id).delete()
        s.query(Investigation).filter_by(id=inv_id).delete()
        s.commit()


@pytest.fixture
def investigation_id():
    inv_id = _new_investigation()
    yield inv_id
    _cleanup(inv_id)


@pytest.fixture
def gated_pending(investigation_id):
    """An investigation with a gated action + a pending open_siu_referral."""
    with SessionLocal() as s:
        action = AgentAction(
            investigation_id=investigation_id,
            seq=1,
            turn=1,
            tool_name="open_siu_referral",
            decision="gated",
            decision_reason="requires_approval",
            result_status="not_executed",
        )
        s.add(action)
        s.commit()
        s.refresh(action)
        pending = AgentPendingAction(
            investigation_id=investigation_id,
            action_id=action.id,
            action_type="open_siu_referral",
            payload={"claim_ids": [38, 39, 40], "summary": "shared shop and vehicle"},
            status="pending",
        )
        s.add(pending)
        s.commit()
        pending_id = pending.id
    return investigation_id, pending_id


@pytest.fixture
def client():
    """Plain TestClient — NO lifespan, so startup reconciliation does not run and
    seeded non-terminal rows survive. For non-gated routes only."""
    return TestClient(app)


# ---------------------------------------------------------------------------
# Tier (a): run_and_finalise semantics
# ---------------------------------------------------------------------------


@pytest.mark.asyncio
async def test_run_and_finalise_completes_sets_started_at_and_warnings(
    investigation_id,
):
    provider = ScriptedProvider(
        [
            _message([_tool_use("get_claim", {"claim_id": RING_CLAIM})]),
            # cite claim 39 without ever reading it -> a groundedness warning,
            # which proves brief_warnings is actually persisted (not just [] ).
            _message([_submit_brief_tool()]),
        ]
    )

    await run_and_finalise(
        investigation_id,
        "investigate",
        client=provider,
        profile=PROFILE,
        settings=get_settings(),
        cancel=asyncio.Event(),
    )

    with SessionLocal() as s:
        inv = s.get(Investigation, investigation_id)
        assert inv.status == "completed"
        assert inv.started_at is not None
        assert inv.finished_at is not None
        assert inv.brief is not None
        assert inv.brief["headline"].startswith("Possible")
        # Non-empty: claim 39 was cited but never read.
        assert inv.brief_warnings
        assert any("39" in w for w in inv.brief_warnings)


@pytest.mark.asyncio
async def test_run_and_finalise_records_error_on_exception(investigation_id):
    await run_and_finalise(
        investigation_id,
        "investigate",
        client=BoomProvider(),
        profile=PROFILE,
        settings=get_settings(),
        cancel=asyncio.Event(),
    )

    with SessionLocal() as s:
        inv = s.get(Investigation, investigation_id)
        assert inv.status == "error"  # not stuck at "running"
        assert inv.started_at is not None
        assert inv.finished_at is not None
        assert "exploded" in (inv.error or "")


# ---------------------------------------------------------------------------
# Tier (b): HTTP contract over seeded rows
# ---------------------------------------------------------------------------


def test_get_status_404(client):
    assert client.get("/api/v1/investigations/999999999").status_code == 404


def test_readiness_gate_blocks_launch_but_not_reads(client, monkeypatch):
    """A failed blast-radius boot gate must refuse new runs (503) yet leave the
    audit trail readable — a governance control, not a blanket lockout."""
    from app.agent import readiness

    monkeypatch.setitem(readiness.AGENT_READY, "ok", False)
    monkeypatch.setitem(readiness.AGENT_READY, "detail", "test: control not verified")

    launch = client.post(
        "/api/v1/investigations",
        json={"objective": "x", "authorised_by": "t"},
    )
    assert launch.status_code == 503
    assert "not verified" in launch.json()["detail"]

    # Reading past runs is NOT gated.
    assert client.get("/api/v1/investigations").status_code == 200


def test_get_status_and_actions_includes_denied(client, investigation_id):
    with SessionLocal() as s:
        s.add_all(
            [
                AgentAction(
                    investigation_id=investigation_id,
                    seq=1,
                    turn=1,
                    tool_name="get_claim",
                    decision="allowed",
                    decision_reason="ok",
                    result_status="ok",
                ),
                AgentAction(
                    investigation_id=investigation_id,
                    seq=2,
                    turn=2,
                    tool_name="update_claim_status",
                    decision="denied",
                    decision_reason="not_allowlisted",
                    result_status="not_executed",
                ),
            ]
        )
        s.commit()

    status = client.get(f"/api/v1/investigations/{investigation_id}")
    assert status.status_code == 200
    assert status.json()["identity"]["authorisation_verified"] is False

    actions = client.get(f"/api/v1/investigations/{investigation_id}/actions").json()
    decisions = {a["tool_name"]: a["decision"] for a in actions["actions"]}
    # The denied row is present, not filtered out.
    assert decisions["update_claim_status"] == "denied"
    assert decisions["get_claim"] == "allowed"


def test_kill_on_terminal_is_idempotent(client):
    inv_id = _new_investigation(status="completed")
    try:
        resp = client.post(
            f"/api/v1/investigations/{inv_id}/kill", json={"killed_by": "tester"}
        )
        assert resp.status_code == 200
        # A finished run is not resurrected into some other state.
        assert resp.json()["status"] == "completed"
        with SessionLocal() as s:
            assert s.get(Investigation, inv_id).kill_requested_at is None
    finally:
        _cleanup(inv_id)


def test_kill_running_sets_flag(client, investigation_id):
    with SessionLocal() as s:
        s.get(Investigation, investigation_id).status = "running"
        s.commit()
    resp = client.post(
        f"/api/v1/investigations/{investigation_id}/kill",
        json={"killed_by": "tester"},
    )
    assert resp.status_code == 200
    with SessionLocal() as s:
        inv = s.get(Investigation, investigation_id)
        assert inv.kill_requested_at is not None
        assert inv.kill_requested_by == "tester"


def test_approve_opens_referral_from_stored_payload(client, gated_pending):
    inv_id, pending_id = gated_pending
    resp = client.post(
        f"/api/v1/investigations/{inv_id}/actions/{pending_id}/approve",
        json={"decided_by": "casey the human"},
    )
    assert resp.status_code == 200
    body = resp.json()
    assert body["opened_by"] == "casey the human"
    # Built from the STORED payload, not the request.
    assert body["claim_ids"] == [38, 39, 40]

    with SessionLocal() as s:
        referrals = s.query(SIUReferral).filter_by(investigation_id=inv_id).all()
        assert len(referrals) == 1
        pending = s.get(AgentPendingAction, pending_id)
        assert pending.status == "executed"
        assert pending.execution_result["referral_id"] == referrals[0].id


def test_double_approve_conflicts_and_opens_one_referral(client, gated_pending):
    inv_id, pending_id = gated_pending
    url = f"/api/v1/investigations/{inv_id}/actions/{pending_id}/approve"
    first = client.post(url, json={"decided_by": "human"})
    second = client.post(url, json={"decided_by": "human again"})
    assert first.status_code == 200
    assert second.status_code == 409
    with SessionLocal() as s:
        assert s.query(SIUReferral).filter_by(investigation_id=inv_id).count() == 1


def test_approve_non_siu_action_is_rejected(client, investigation_id):
    with SessionLocal() as s:
        action = AgentAction(
            investigation_id=investigation_id,
            seq=1,
            turn=1,
            tool_name="update_claim_status",
            decision="gated",
            decision_reason="requires_approval",
            result_status="not_executed",
        )
        s.add(action)
        s.commit()
        s.refresh(action)
        pending = AgentPendingAction(
            investigation_id=investigation_id,
            action_id=action.id,
            action_type="update_claim_status",
            payload={"claim_id": 38, "status": "approved"},
            status="pending",
        )
        s.add(pending)
        s.commit()
        pending_id = pending.id

    resp = client.post(
        f"/api/v1/investigations/{investigation_id}/actions/{pending_id}/approve",
        json={"decided_by": "human"},
    )
    assert resp.status_code == 400
    with SessionLocal() as s:
        # Nothing opened, proposal untouched.
        assert s.query(SIUReferral).filter_by(investigation_id=investigation_id).count() == 0
        assert s.get(AgentPendingAction, pending_id).status == "pending"


def test_dashboard_launch_rejects_bad_trigger_claim(client, monkeypatch):
    """The dashboard form must render an error, never 500 on a bad claim id."""
    from app.agent import readiness

    monkeypatch.setitem(readiness.AGENT_READY, "ok", True)

    missing = client.post(
        "/dashboard/investigations",
        data={"objective": "x", "authorised_by": "t", "trigger_claim_id": "999999999"},
    )
    assert missing.status_code == 400
    assert "does not exist" in missing.text

    non_numeric = client.post(
        "/dashboard/investigations",
        data={"objective": "x", "authorised_by": "t", "trigger_claim_id": "abc"},
    )
    assert non_numeric.status_code == 400
    assert "must be a number" in non_numeric.text


def test_reject_leaves_no_referral(client, gated_pending):
    inv_id, pending_id = gated_pending
    resp = client.post(
        f"/api/v1/investigations/{inv_id}/actions/{pending_id}/reject",
        json={"decided_by": "human", "notes": "coincidence"},
    )
    assert resp.status_code == 200
    assert resp.json()["status"] == "rejected"
    with SessionLocal() as s:
        assert s.query(SIUReferral).filter_by(investigation_id=inv_id).count() == 0


# ---------------------------------------------------------------------------
# Tier (c): full 202 -> terminal contract, background run on the portal loop
# ---------------------------------------------------------------------------


@pytest.fixture
def scripted_client():
    """Lifespan TestClient with the agent client overridden to a scripted one.

    The `with` block runs the app lifespan, so AGENT_READY becomes ok (the RO
    role must be provisioned) and gated POSTs are allowed. The provider is
    scripted, so the background run is deterministic and offline.
    """
    provider = ScriptedProvider(
        [
            _message([_tool_use("get_claim", {"claim_id": RING_CLAIM})]),
            _message([_submit_brief_tool()]),
        ]
    )
    app.dependency_overrides[get_agent_client_dep] = lambda: provider
    with TestClient(app) as c:
        yield c
    app.dependency_overrides.pop(get_agent_client_dep, None)


def _poll_until_terminal(client, url, tries=50, delay=0.1):
    terminal = {"completed", "error", "killed", "refused", "timed_out"}
    for _ in range(tries):
        body = client.get(url).json()
        if body["status"] in terminal or body["status"].endswith("_exceeded"):
            return body
        time.sleep(delay)
    return client.get(url).json()


def test_launch_returns_202_and_runs_to_completion(scripted_client):
    resp = scripted_client.post(
        "/api/v1/investigations",
        json={"objective": "investigate the ring", "authorised_by": "tester"},
    )
    assert resp.status_code == 202
    assert resp.headers.get("Location", "").endswith(str(resp.json()["id"]))
    inv_id = resp.json()["id"]
    try:
        final = _poll_until_terminal(
            scripted_client, f"/api/v1/investigations/{inv_id}"
        )
        assert final["status"] == "completed"
        assert final["brief"]["pattern_found"] is True
        assert final["started_at"] is not None
    finally:
        _cleanup(inv_id)


def test_launch_rejects_unknown_fields(scripted_client):
    # extra="forbid": trying to widen a frozen bound is a 422, not silently
    # ignored. The rejection is the control being demonstrated.
    resp = scripted_client.post(
        "/api/v1/investigations",
        json={
            "objective": "x",
            "authorised_by": "tester",
            "max_turns": 1000,
        },
    )
    assert resp.status_code == 422
