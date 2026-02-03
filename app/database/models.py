"""SQLAlchemy ORM models."""

from datetime import date, datetime
from typing import Optional

from sqlalchemy import ARRAY, JSON, Date, DateTime, Numeric, String, Text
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
