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

    def __repr__(self) -> str:
        return f"<FNOLRecord {self.id} - review={self.needs_review}>"
