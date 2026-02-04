"""API route definitions."""

import hashlib
import logging
import time
from typing import Optional

from fastapi import APIRouter, Depends, File, Form, HTTPException, UploadFile, status
from sqlalchemy import text
from sqlalchemy.orm import Session

from app.api.schemas import (
    AnalysisResult,
    ErrorResponse,
    FNOLResponse,
    FNOLTextRequest,
    HealthResponse,
    PolicyResponse,
)
from app.config import get_settings
from app.database.connection import get_db
from app.database.models import FNOLRecord, Policy
from app.services.decision_engine import DecisionEngine
from app.services.document_parser import DocumentParser
from app.services.guardrails import GuardrailsConfig, GuardrailService
from app.services.llm_service import LLMService

logger = logging.getLogger(__name__)
router = APIRouter()


def get_guardrail_service() -> GuardrailService:
    """Dependency to get guardrail service instance."""
    settings = get_settings()
    config = GuardrailsConfig(settings.guardrails_config_file)
    return GuardrailService(config)


def get_decision_engine() -> DecisionEngine:
    """Dependency to get decision engine instance."""
    settings = get_settings()
    llm_service = LLMService(
        api_key=settings.anthropic_api_key,
        model=settings.llm_model,
        max_tokens=settings.llm_max_tokens,
    )
    guardrail_service = get_guardrail_service()
    return DecisionEngine(
        llm_service=llm_service,
        high_value_threshold=settings.high_value_claim_threshold,
        confidence_threshold=settings.confidence_threshold,
        guardrail_service=guardrail_service,
    )


def save_fnol_record(
    db: Session,
    analysis: AnalysisResult,
    fnol_content: str,
    policy_number: Optional[str] = None,
) -> FNOLRecord:
    """
    Save an FNOL analysis result to the database.

    Args:
        db: Database session
        analysis: The analysis result from the decision engine
        fnol_content: Raw FNOL content for hashing
        policy_number: Optional policy number

    Returns:
        The saved FNOLRecord instance
    """
    # Generate SHA-256 hash of the raw content
    content_hash = hashlib.sha256(fnol_content.encode("utf-8")).hexdigest()

    # Convert extracted_data to dict for JSON storage
    extracted_data_dict = None
    if analysis.extracted_data:
        extracted_data_dict = analysis.extracted_data.model_dump(exclude_none=True)

    # Determine initial review status based on recommended action
    review_status = "pending_review"
    if analysis.recommended_action.value == "auto_acknowledge":
        review_status = "approved"

    # Create the FNOL record with all fields
    record = FNOLRecord(
        policy_number=policy_number,
        needs_review=analysis.needs_review,
        confidence=analysis.confidence,
        reasoning=analysis.reasoning,
        risk_factors=analysis.risk_factors if analysis.risk_factors else None,
        extracted_data=extracted_data_dict,
        raw_content_hash=content_hash,
        # New analysis fields
        recommended_action=analysis.recommended_action.value,
        severity_bucket=analysis.severity_bucket.value,
        missing_info=analysis.missing_info if analysis.missing_info else None,
        rationale=analysis.rationale,
        policy_questions=analysis.policy_questions if analysis.policy_questions else None,
        compliance_flags=analysis.compliance_flags if analysis.compliance_flags else None,
        # Review workflow
        review_status=review_status,
    )

    db.add(record)
    db.commit()
    db.refresh(record)

    logger.info(
        f"Saved FNOL record {record.id} (needs_review={record.needs_review}, "
        f"action={record.recommended_action}, severity={record.severity_bucket})"
    )

    return record


@router.get("/health", response_model=HealthResponse)
async def health_check(db: Session = Depends(get_db)) -> HealthResponse:
    """Check the health of the application and its dependencies."""
    # Check database connection
    db_status = "healthy"
    try:
        db.execute(text("SELECT 1"))
    except Exception as e:
        logger.error(f"Database health check failed: {e}")
        db_status = "unhealthy"

    # Check LLM service (just verify API key is configured)
    settings = get_settings()
    llm_status = "healthy" if settings.anthropic_api_key else "unconfigured"

    overall_status = "healthy" if db_status == "healthy" else "degraded"

    return HealthResponse(
        status=overall_status,
        database=db_status,
        llm_service=llm_status,
        version="0.1.0",
    )


@router.post(
    "/fnol/analyze",
    response_model=FNOLResponse,
    responses={400: {"model": ErrorResponse}, 500: {"model": ErrorResponse}},
)
async def analyze_fnol_text(
    request: FNOLTextRequest,
    db: Session = Depends(get_db),
    engine: DecisionEngine = Depends(get_decision_engine),
) -> FNOLResponse:
    """Analyze an FNOL document submitted as text."""
    start_time = time.time()

    try:
        # Parse the text content
        parser = DocumentParser()
        parsed_content = parser.parse_text(request.content)

        if not parsed_content.strip():
            raise HTTPException(
                status_code=status.HTTP_400_BAD_REQUEST,
                detail="FNOL content is empty or invalid",
            )

        # Determine policy number: use provided value or extract from document
        policy_number = request.policy_number
        if not policy_number:
            policy_number = parser.extract_policy_number(parsed_content)
            if policy_number:
                logger.info(f"Extracted policy number from document: {policy_number}")

        # Look up policy
        policy_info = None
        policy_found = False
        if policy_number:
            policy = (
                db.query(Policy)
                .filter(Policy.policy_number == policy_number)
                .first()
            )
            if policy:
                policy_found = True
                policy_info = {
                    "policy_number": policy.policy_number,
                    "holder_name": policy.holder_name,
                    "coverage_type": policy.coverage_type,
                    "coverage_limits": policy.coverage_limits,
                    "deductible": float(policy.deductible),
                    "exclusions": policy.exclusions or [],
                }

        # Run analysis
        analysis = await engine.analyze(parsed_content, policy_info)

        # Save the FNOL record to the database
        save_fnol_record(
            db=db,
            analysis=analysis,
            fnol_content=parsed_content,
            policy_number=policy_number,
        )

        processing_time = (time.time() - start_time) * 1000

        return FNOLResponse(
            success=True,
            analysis=analysis,
            policy_found=policy_found,
            processing_time_ms=processing_time,
        )

    except HTTPException:
        raise
    except Exception as e:
        logger.exception("Error analyzing FNOL")
        processing_time = (time.time() - start_time) * 1000
        return FNOLResponse(
            success=False,
            error=str(e),
            policy_found=False,
            processing_time_ms=processing_time,
        )


@router.post(
    "/fnol/analyze/upload",
    response_model=FNOLResponse,
    responses={400: {"model": ErrorResponse}, 500: {"model": ErrorResponse}},
)
async def analyze_fnol_file(
    file: UploadFile = File(..., description="FNOL document (text or PDF)"),
    policy_number: Optional[str] = Form(None, description="Optional policy number"),
    db: Session = Depends(get_db),
    engine: DecisionEngine = Depends(get_decision_engine),
) -> FNOLResponse:
    """Analyze an uploaded FNOL document (text or PDF)."""
    start_time = time.time()

    try:
        parser = DocumentParser()

        # Determine file type and parse
        content_type = file.content_type or ""
        filename = file.filename or ""

        if content_type == "application/pdf" or filename.lower().endswith(".pdf"):
            parsed_content = await parser.parse_pdf(file)
        elif content_type.startswith("text/") or filename.lower().endswith(".txt"):
            content = await file.read()
            parsed_content = parser.parse_text(content.decode("utf-8", errors="replace"))
        else:
            raise HTTPException(
                status_code=status.HTTP_400_BAD_REQUEST,
                detail=f"Unsupported file type: {content_type}. Supported: text/plain, application/pdf",
            )

        if not parsed_content.strip():
            raise HTTPException(
                status_code=status.HTTP_400_BAD_REQUEST,
                detail="Could not extract text from uploaded file",
            )

        # Determine policy number: use provided value or extract from document
        effective_policy_number = policy_number
        if not effective_policy_number:
            effective_policy_number = parser.extract_policy_number(parsed_content)
            if effective_policy_number:
                logger.info(f"Extracted policy number from uploaded file: {effective_policy_number}")

        # Look up policy
        policy_info = None
        policy_found = False
        if effective_policy_number:
            policy = (
                db.query(Policy).filter(Policy.policy_number == effective_policy_number).first()
            )
            if policy:
                policy_found = True
                policy_info = {
                    "policy_number": policy.policy_number,
                    "holder_name": policy.holder_name,
                    "coverage_type": policy.coverage_type,
                    "coverage_limits": policy.coverage_limits,
                    "deductible": float(policy.deductible),
                    "exclusions": policy.exclusions or [],
                }

        # Run analysis
        analysis = await engine.analyze(parsed_content, policy_info)

        # Save the FNOL record to the database
        save_fnol_record(
            db=db,
            analysis=analysis,
            fnol_content=parsed_content,
            policy_number=effective_policy_number,
        )

        processing_time = (time.time() - start_time) * 1000

        return FNOLResponse(
            success=True,
            analysis=analysis,
            policy_found=policy_found,
            processing_time_ms=processing_time,
        )

    except HTTPException:
        raise
    except Exception as e:
        logger.exception("Error analyzing uploaded FNOL")
        processing_time = (time.time() - start_time) * 1000
        return FNOLResponse(
            success=False,
            error=str(e),
            policy_found=False,
            processing_time_ms=processing_time,
        )


@router.get(
    "/policies/{policy_number}",
    response_model=PolicyResponse,
    responses={404: {"model": ErrorResponse}},
)
async def get_policy(
    policy_number: str, db: Session = Depends(get_db)
) -> PolicyResponse:
    """Look up a policy by policy number."""
    policy = db.query(Policy).filter(Policy.policy_number == policy_number).first()

    if not policy:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail=f"Policy {policy_number} not found",
        )

    from datetime import date

    is_active = policy.effective_date <= date.today() <= policy.expiration_date

    return PolicyResponse(
        policy_number=policy.policy_number,
        holder_name=policy.holder_name,
        coverage_type=policy.coverage_type,
        coverage_limits=policy.coverage_limits or {},
        deductible=float(policy.deductible),
        effective_date=policy.effective_date,
        expiration_date=policy.expiration_date,
        exclusions=policy.exclusions or [],
        is_active=is_active,
    )
