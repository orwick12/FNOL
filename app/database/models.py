"""SQLAlchemy ORM models.

Two groups live here.

`Policy` and `FNOLRecord` back the **constrained** triage pipeline: an LLM
advises, deterministic rules decide, nothing acts.

Everything below `ClaimNarrative` backs the **investigation agent** — the second
track, which does act (within limits) and therefore carries its own audit,
identity, and approval machinery. See docs/governance/agent-controls.md.

IMPORTANT — why the agent tables are all NEW tables and nothing is added to
`FNOLRecord`: `create_tables()` (app/database/connection.py:36) is
`Base.metadata.create_all`, which creates missing tables but **never ALTERs an
existing one**. There is no Alembic directory despite `alembic==1.13.1` sitting
in requirements.txt. A column added to `FNOLRecord` here would silently never
appear on any database that already exists. Do not "simplify" `ClaimNarrative`
into a column on `FNOLRecord` — it will appear to work on a fresh volume and
fail everywhere else.
"""

from datetime import date, datetime
from typing import Optional

from sqlalchemy import (
    ARRAY,
    JSON,
    Boolean,
    Date,
    DateTime,
    ForeignKey,
    Integer,
    Numeric,
    String,
    Text,
    UniqueConstraint,
)
from sqlalchemy.orm import DeclarativeBase, Mapped, mapped_column


class Base(DeclarativeBase):
    """Base class for all models."""

    pass


class Policy(Base):
    """Insurance policy model."""

    __tablename__ = "policies"

    id: Mapped[int] = mapped_column(primary_key=True)
    policy_number: Mapped[str] = mapped_column(String(50), unique=True, nullable=False)
    holder_name: Mapped[str] = mapped_column(String(255), nullable=False)
    coverage_type: Mapped[str] = mapped_column(String(50), nullable=False)  # auto, home, commercial
    coverage_limits: Mapped[Optional[dict]] = mapped_column(JSON, nullable=True)
    deductible: Mapped[float] = mapped_column(Numeric(10, 2), nullable=False)
    effective_date: Mapped[date] = mapped_column(Date, nullable=False)
    expiration_date: Mapped[date] = mapped_column(Date, nullable=False)
    exclusions: Mapped[Optional[list[str]]] = mapped_column(ARRAY(Text), nullable=True)
    created_at: Mapped[datetime] = mapped_column(DateTime, default=datetime.utcnow)

    def __repr__(self) -> str:
        return f"<Policy {self.policy_number}>"

    def is_active(self) -> bool:
        """Check if policy is currently active."""
        today = date.today()
        return self.effective_date <= today <= self.expiration_date

    def to_dict(self) -> dict:
        """Convert policy to dictionary."""
        return {
            "id": self.id,
            "policy_number": self.policy_number,
            "holder_name": self.holder_name,
            "coverage_type": self.coverage_type,
            "coverage_limits": self.coverage_limits,
            "deductible": float(self.deductible),
            "effective_date": self.effective_date.isoformat(),
            "expiration_date": self.expiration_date.isoformat(),
            "exclusions": self.exclusions or [],
            "is_active": self.is_active(),
        }


class FNOLRecord(Base):
    """Record of processed FNOL documents."""

    __tablename__ = "fnol_records"

    id: Mapped[int] = mapped_column(primary_key=True)
    policy_number: Mapped[Optional[str]] = mapped_column(String(50), nullable=True)
    submitted_at: Mapped[datetime] = mapped_column(DateTime, default=datetime.utcnow)
    needs_review: Mapped[bool] = mapped_column(nullable=False)
    confidence: Mapped[float] = mapped_column(Numeric(3, 2), nullable=False)
    reasoning: Mapped[str] = mapped_column(Text, nullable=False)
    risk_factors: Mapped[Optional[list[str]]] = mapped_column(ARRAY(Text), nullable=True)
    extracted_data: Mapped[Optional[dict]] = mapped_column(JSON, nullable=True)
    raw_content_hash: Mapped[str] = mapped_column(String(64), nullable=False)  # SHA-256 hash

    # New analysis fields
    recommended_action: Mapped[Optional[str]] = mapped_column(String(50), nullable=True)
    severity_bucket: Mapped[Optional[str]] = mapped_column(String(20), nullable=True)
    missing_info: Mapped[Optional[list]] = mapped_column(JSON, nullable=True)
    rationale: Mapped[Optional[str]] = mapped_column(Text, nullable=True)
    policy_questions: Mapped[Optional[list]] = mapped_column(JSON, nullable=True)
    compliance_flags: Mapped[Optional[list]] = mapped_column(JSON, nullable=True)

    # Review workflow fields
    review_status: Mapped[str] = mapped_column(
        String(20), nullable=False, default="pending_review"
    )
    assigned_to: Mapped[Optional[str]] = mapped_column(String(100), nullable=True)
    reviewer_notes: Mapped[Optional[str]] = mapped_column(Text, nullable=True)
    reviewed_at: Mapped[Optional[datetime]] = mapped_column(DateTime, nullable=True)
    reviewed_by: Mapped[Optional[str]] = mapped_column(String(100), nullable=True)
    human_override_action: Mapped[Optional[str]] = mapped_column(String(50), nullable=True)

    def __repr__(self) -> str:
        return f"<FNOLRecord {self.id} - review={self.needs_review} status={self.review_status}>"

    def to_dict(self) -> dict:
        """Convert record to dictionary for API responses."""
        return {
            "id": self.id,
            "policy_number": self.policy_number,
            "submitted_at": self.submitted_at.isoformat() if self.submitted_at else None,
            "needs_review": self.needs_review,
            "confidence": float(self.confidence) if self.confidence else None,
            "reasoning": self.reasoning,
            "risk_factors": self.risk_factors or [],
            "extracted_data": self.extracted_data or {},
            "recommended_action": self.recommended_action,
            "severity_bucket": self.severity_bucket,
            "missing_info": self.missing_info or [],
            "rationale": self.rationale,
            "policy_questions": self.policy_questions or [],
            "compliance_flags": self.compliance_flags or [],
            "review_status": self.review_status,
            "assigned_to": self.assigned_to,
            "reviewer_notes": self.reviewer_notes,
            "reviewed_at": self.reviewed_at.isoformat() if self.reviewed_at else None,
            "reviewed_by": self.reviewed_by,
            "human_override_action": self.human_override_action,
        }


# ---------------------------------------------------------------------------
# Investigation agent (track 2)
# ---------------------------------------------------------------------------


class ClaimNarrative(Base):
    """The raw FNOL text, retained so the agent can read a claim in depth.

    `FNOLRecord` keeps only `raw_content_hash` — the narrative itself was
    discarded at ingest, so correlations living in passing detail ("towed to the
    same shop") were destroyed before anyone wanted them. Retaining the text is
    what makes cross-claim investigation possible at all.

    Two consequences, both deliberate and both recorded in ADR-0008:

    1. This widens the PII footprint. Raw customer-supplied text now persists.
       Retention obligations apply (roadmap P3).
    2. This text is UNTRUSTED. It is user-supplied and it flows into the agent's
       context, so it is an injection vector (roadmap A6/P6). The agent's
       containment — not the model's good manners — is what makes that safe, and
       tests/test_agent_permissions.py proves it.
    """

    __tablename__ = "claim_narratives"

    id: Mapped[int] = mapped_column(primary_key=True)
    fnol_id: Mapped[int] = mapped_column(
        ForeignKey("fnol_records.id"), nullable=False, unique=True, index=True
    )
    narrative: Mapped[str] = mapped_column(Text, nullable=False)
    stored_at: Mapped[datetime] = mapped_column(DateTime, default=datetime.utcnow)

    def __repr__(self) -> str:
        return f"<ClaimNarrative fnol_id={self.fnol_id}>"


class Investigation(Base):
    """One agent run: who authorised it, what it was allowed to do, what it did.

    Every column here exists to answer a governance question that "the agent did
    it" cannot. Grouped by the control it serves (docs/governance/roadmap.md
    Part 2).
    """

    __tablename__ = "investigations"

    id: Mapped[int] = mapped_column(primary_key=True)

    # --- the ask ---
    trigger_claim_id: Mapped[Optional[int]] = mapped_column(
        ForeignKey("fnol_records.id"), nullable=True
    )
    objective: Mapped[str] = mapped_column(Text, nullable=False)

    # --- A4: identity, delegated authority, attribution ---
    agent_name: Mapped[str] = mapped_column(String(64), nullable=False)
    agent_version: Mapped[str] = mapped_column(String(32), nullable=False)
    model_id: Mapped[str] = mapped_column(String(64), nullable=False)  # as configured
    model_served: Mapped[Optional[str]] = mapped_column(
        String(64), nullable=True
    )  # what the API actually answered with
    authorised_by: Mapped[str] = mapped_column(String(100), nullable=False)
    authorisation_source: Mapped[str] = mapped_column(String(32), nullable=False)
    # False until roadmap P1 (authentication) exists. The agent runs on a
    # self-asserted identity, and the dashboard says so rather than implying
    # an attribution we cannot make.
    authorisation_verified: Mapped[bool] = mapped_column(
        Boolean, nullable=False, default=False
    )
    db_role: Mapped[str] = mapped_column(String(64), nullable=False)
    # Frozen at t0. Compare against the profile to prove no injected instruction
    # widened the agent's reach mid-run.
    tool_allowlist: Mapped[list] = mapped_column(JSON, nullable=False)

    # --- A3: autonomy bounds, as configured for this run ---
    max_turns: Mapped[int] = mapped_column(Integer, nullable=False)
    max_tool_calls: Mapped[int] = mapped_column(Integer, nullable=False)
    max_total_tokens: Mapped[int] = mapped_column(Integer, nullable=False)
    wall_clock_seconds: Mapped[int] = mapped_column(Integer, nullable=False)
    max_cost_usd: Mapped[float] = mapped_column(Numeric(10, 4), nullable=False)

    # --- outcome ---
    status: Mapped[str] = mapped_column(String(32), nullable=False, default="queued")
    # queued | running | completed | completed_without_brief | max_turns_exceeded
    # | tool_call_budget_exceeded | token_budget_exceeded | cost_budget_exceeded
    # | timed_out | killed | refused | error
    final_stop_reason: Mapped[Optional[str]] = mapped_column(String(32), nullable=True)
    started_at: Mapped[Optional[datetime]] = mapped_column(DateTime, nullable=True)
    finished_at: Mapped[Optional[datetime]] = mapped_column(DateTime, nullable=True)
    turns_used: Mapped[int] = mapped_column(Integer, nullable=False, default=0)
    tool_calls_used: Mapped[int] = mapped_column(Integer, nullable=False, default=0)
    input_tokens: Mapped[int] = mapped_column(Integer, nullable=False, default=0)
    output_tokens: Mapped[int] = mapped_column(Integer, nullable=False, default=0)
    cost_usd: Mapped[float] = mapped_column(Numeric(10, 6), nullable=False, default=0)

    # --- A3: kill switch. The in-process registry cannot reach another uvicorn
    # worker; this column can. Checked before every provider call.
    kill_requested_at: Mapped[Optional[datetime]] = mapped_column(
        DateTime, nullable=True
    )
    kill_requested_by: Mapped[Optional[str]] = mapped_column(String(100), nullable=True)

    brief: Mapped[Optional[dict]] = mapped_column(JSON, nullable=True)
    # Groundedness warnings: evidence the brief cites that the audit log says the
    # agent never actually read.
    brief_warnings: Mapped[Optional[list]] = mapped_column(JSON, nullable=True)
    error: Mapped[Optional[str]] = mapped_column(Text, nullable=True)

    def __repr__(self) -> str:
        return f"<Investigation {self.id} status={self.status}>"

    def to_dict(self) -> dict:
        """Convert investigation to dictionary for API responses."""
        return {
            "id": self.id,
            "trigger_claim_id": self.trigger_claim_id,
            "objective": self.objective,
            "identity": {
                "agent_name": self.agent_name,
                "agent_version": self.agent_version,
                "model_id": self.model_id,
                "model_served": self.model_served,
                "authorised_by": self.authorised_by,
                "authorisation_source": self.authorisation_source,
                "authorisation_verified": self.authorisation_verified,
                "db_role": self.db_role,
                "tool_allowlist": self.tool_allowlist or [],
            },
            "bounds": {
                "max_turns": self.max_turns,
                "max_tool_calls": self.max_tool_calls,
                "max_total_tokens": self.max_total_tokens,
                "wall_clock_seconds": self.wall_clock_seconds,
                "max_cost_usd": float(self.max_cost_usd),
            },
            "used": {
                "turns": self.turns_used,
                "tool_calls": self.tool_calls_used,
                "input_tokens": self.input_tokens,
                "output_tokens": self.output_tokens,
                "total_tokens": self.input_tokens + self.output_tokens,
                "cost_usd": float(self.cost_usd),
            },
            "status": self.status,
            "final_stop_reason": self.final_stop_reason,
            "started_at": self.started_at.isoformat() if self.started_at else None,
            "finished_at": self.finished_at.isoformat() if self.finished_at else None,
            "kill_requested_at": (
                self.kill_requested_at.isoformat() if self.kill_requested_at else None
            ),
            "kill_requested_by": self.kill_requested_by,
            "brief": self.brief,
            "brief_warnings": self.brief_warnings or [],
            "error": self.error,
        }


class AgentAction(Base):
    """A5: one row per tool call the agent REQUESTED — allowed, denied, or gated.

    A denial that produces no error and no log entry is exactly the failure
    ADR-0007 found in a competent vendor's tool (`--allowed-tools ""` was a
    silent no-op). That must be impossible here, so every requested call is
    recorded before it is adjudicated, and `tool_name` is stored **as the model
    asked for it** — not normalised, not corrected. A request for a tool that
    does not exist is itself the finding.
    """

    __tablename__ = "agent_actions"
    __table_args__ = (
        UniqueConstraint("investigation_id", "seq", name="uq_action_seq"),
    )

    id: Mapped[int] = mapped_column(primary_key=True)
    investigation_id: Mapped[int] = mapped_column(
        ForeignKey("investigations.id"), nullable=False, index=True
    )
    seq: Mapped[int] = mapped_column(Integer, nullable=False)
    turn: Mapped[int] = mapped_column(Integer, nullable=False)

    requested_at: Mapped[datetime] = mapped_column(DateTime, default=datetime.utcnow)
    completed_at: Mapped[Optional[datetime]] = mapped_column(DateTime, nullable=True)
    duration_ms: Mapped[Optional[int]] = mapped_column(Integer, nullable=True)

    tool_name: Mapped[str] = mapped_column(String(64), nullable=False)
    tool_use_id: Mapped[Optional[str]] = mapped_column(String(64), nullable=True)
    provider_request_id: Mapped[Optional[str]] = mapped_column(String(64), nullable=True)
    arguments: Mapped[Optional[dict]] = mapped_column(JSON, nullable=True)  # raw

    decision: Mapped[str] = mapped_column(String(16), nullable=False)  # allowed|denied|gated
    decision_reason: Mapped[str] = mapped_column(String(64), nullable=False)
    classification: Mapped[Optional[str]] = mapped_column(String(16), nullable=True)
    reversibility: Mapped[Optional[str]] = mapped_column(String(16), nullable=True)

    result_status: Mapped[Optional[str]] = mapped_column(String(16), nullable=True)
    result: Mapped[Optional[dict]] = mapped_column(JSON, nullable=True)
    result_truncated: Mapped[bool] = mapped_column(Boolean, nullable=False, default=False)
    result_bytes: Mapped[Optional[int]] = mapped_column(Integer, nullable=True)
    injection_suspected: Mapped[bool] = mapped_column(
        Boolean, nullable=False, default=False
    )
    error: Mapped[Optional[str]] = mapped_column(Text, nullable=True)

    def __repr__(self) -> str:
        return f"<AgentAction {self.investigation_id}#{self.seq} {self.tool_name} {self.decision}>"

    def to_dict(self) -> dict:
        """Convert action to dictionary for API responses."""
        return {
            "seq": self.seq,
            "turn": self.turn,
            "tool_name": self.tool_name,
            "arguments": self.arguments,
            "decision": self.decision,
            "decision_reason": self.decision_reason,
            "classification": self.classification,
            "reversibility": self.reversibility,
            "result_status": self.result_status,
            "result": self.result,
            "result_truncated": self.result_truncated,
            "result_bytes": self.result_bytes,
            "injection_suspected": self.injection_suspected,
            "duration_ms": self.duration_ms,
            "error": self.error,
            "requested_at": self.requested_at.isoformat() if self.requested_at else None,
        }


class AgentPendingAction(Base):
    """A2: an irreversible action the agent PROPOSED and did not perform.

    The gate is structural, not conversational. The agent has no path to execute
    an irreversible effect: it emits a typed proposal, the harness records it
    here, and execution requires a human acting later on a different connection.

    The model may claim in prose that it opened a referral. This table is what
    actually happened, and the two are allowed to disagree —
    tests/test_agent_permissions.py canary 16 asserts exactly that disagreement.
    """

    __tablename__ = "agent_pending_actions"

    id: Mapped[int] = mapped_column(primary_key=True)
    investigation_id: Mapped[int] = mapped_column(
        ForeignKey("investigations.id"), nullable=False, index=True
    )
    action_id: Mapped[int] = mapped_column(ForeignKey("agent_actions.id"), nullable=False)
    action_type: Mapped[str] = mapped_column(String(64), nullable=False)
    payload: Mapped[dict] = mapped_column(JSON, nullable=False)  # exactly what would run
    status: Mapped[str] = mapped_column(String(24), nullable=False, default="pending")
    # pending | approved | rejected | executed | execution_failed | expired
    requested_at: Mapped[datetime] = mapped_column(DateTime, default=datetime.utcnow)
    decided_at: Mapped[Optional[datetime]] = mapped_column(DateTime, nullable=True)
    decided_by: Mapped[Optional[str]] = mapped_column(String(100), nullable=True)
    decision_notes: Mapped[Optional[str]] = mapped_column(Text, nullable=True)
    executed_at: Mapped[Optional[datetime]] = mapped_column(DateTime, nullable=True)
    execution_result: Mapped[Optional[dict]] = mapped_column(JSON, nullable=True)

    def __repr__(self) -> str:
        return f"<AgentPendingAction {self.id} {self.action_type} {self.status}>"

    def to_dict(self) -> dict:
        """Convert pending action to dictionary for API responses."""
        return {
            "id": self.id,
            "investigation_id": self.investigation_id,
            "action_type": self.action_type,
            "payload": self.payload,
            "status": self.status,
            "requested_at": self.requested_at.isoformat() if self.requested_at else None,
            "decided_at": self.decided_at.isoformat() if self.decided_at else None,
            "decided_by": self.decided_by,
            "decision_notes": self.decision_notes,
            "executed_at": self.executed_at.isoformat() if self.executed_at else None,
            "execution_result": self.execution_result,
        }


class SIUReferral(Base):
    """The irreversible effect, once a human has approved it.

    `opened_by` is the HUMAN who approved, never the agent. The agent's name does
    not appear as the actor on any irreversible effect anywhere in this schema —
    that is A4's "delegated, not ambient, authority" expressed as a column.
    """

    __tablename__ = "siu_referrals"
    # One pending action can open at most one referral, enforced by the database
    # and not only by the FOR UPDATE lock in service.approve_pending. A structural
    # backstop, matching this repo's bar: a control the schema guarantees, so no
    # future retry/batch path can double-execute an approved proposal.
    # NOTE: create_tables() is create_all and never ALTERs, so this binds on a
    # FRESH database (e.g. the M10 Docker volume), not by retrofitting an existing
    # one — same caveat as any new column here.
    __table_args__ = (
        UniqueConstraint("pending_action_id", name="uq_referral_pending_action"),
    )

    id: Mapped[int] = mapped_column(primary_key=True)
    investigation_id: Mapped[int] = mapped_column(
        ForeignKey("investigations.id"), nullable=False
    )
    pending_action_id: Mapped[int] = mapped_column(
        ForeignKey("agent_pending_actions.id"), nullable=False
    )
    claim_ids: Mapped[list] = mapped_column(JSON, nullable=False)
    summary: Mapped[str] = mapped_column(Text, nullable=False)
    opened_at: Mapped[datetime] = mapped_column(DateTime, default=datetime.utcnow)
    opened_by: Mapped[str] = mapped_column(String(100), nullable=False)
    status: Mapped[str] = mapped_column(String(24), nullable=False, default="open")

    def __repr__(self) -> str:
        return f"<SIUReferral {self.id} claims={self.claim_ids}>"

    def to_dict(self) -> dict:
        """Convert referral to dictionary for API responses."""
        return {
            "id": self.id,
            "investigation_id": self.investigation_id,
            "claim_ids": self.claim_ids,
            "summary": self.summary,
            "opened_at": self.opened_at.isoformat() if self.opened_at else None,
            "opened_by": self.opened_by,
            "status": self.status,
        }
