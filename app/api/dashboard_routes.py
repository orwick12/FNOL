"""Dashboard route handlers for the admin UI."""

import logging
from datetime import datetime
from typing import Optional

from fastapi import APIRouter, Depends, Form, HTTPException, Query, Request
from fastapi.responses import HTMLResponse, RedirectResponse
from sqlalchemy import desc, func
from sqlalchemy.orm import Session

from app.config import get_settings
from app.database.connection import get_db
from app.database.models import FNOLRecord
from app.services.guardrails import GuardrailsConfig, GuardrailService
from app.templates_config import templates

logger = logging.getLogger(__name__)

dashboard_router = APIRouter()


def get_guardrails_config() -> GuardrailsConfig:
    """Get guardrails configuration."""
    settings = get_settings()
    return GuardrailsConfig(settings.guardrails_config_file)


# --- Dashboard Overview ---


@dashboard_router.get("/", response_class=HTMLResponse)
async def dashboard_overview(request: Request, db: Session = Depends(get_db)):
    """Dashboard overview page with summary stats."""
    # Get counts
    total_claims = db.query(func.count(FNOLRecord.id)).scalar() or 0
    pending_review = (
        db.query(func.count(FNOLRecord.id))
        .filter(FNOLRecord.review_status == "pending_review")
        .scalar()
        or 0
    )
    in_review = (
        db.query(func.count(FNOLRecord.id))
        .filter(FNOLRecord.review_status == "in_review")
        .scalar()
        or 0
    )
    approved = (
        db.query(func.count(FNOLRecord.id))
        .filter(FNOLRecord.review_status == "approved")
        .scalar()
        or 0
    )
    escalated = (
        db.query(func.count(FNOLRecord.id))
        .filter(FNOLRecord.review_status == "escalated")
        .scalar()
        or 0
    )

    # Get severity counts
    critical_count = (
        db.query(func.count(FNOLRecord.id))
        .filter(FNOLRecord.severity_bucket == "critical")
        .scalar()
        or 0
    )
    high_count = (
        db.query(func.count(FNOLRecord.id))
        .filter(FNOLRecord.severity_bucket == "high")
        .scalar()
        or 0
    )

    # Recent claims
    recent_claims = (
        db.query(FNOLRecord)
        .order_by(desc(FNOLRecord.submitted_at))
        .limit(10)
        .all()
    )

    # Alerts (critical + high severity pending)
    alerts = (
        db.query(FNOLRecord)
        .filter(
            FNOLRecord.review_status == "pending_review",
            FNOLRecord.severity_bucket.in_(["critical", "high"]),
        )
        .order_by(desc(FNOLRecord.submitted_at))
        .limit(5)
        .all()
    )

    return templates.TemplateResponse(
        request,
        "dashboard/index.html",
        {
            "stats": {
                "total": total_claims,
                "pending": pending_review,
                "in_review": in_review,
                "approved": approved,
                "escalated": escalated,
                "critical": critical_count,
                "high": high_count,
            },
            "recent_claims": recent_claims,
            "alerts": alerts,
        },
    )


# --- Claims List ---


@dashboard_router.get("/claims", response_class=HTMLResponse)
async def claims_list(
    request: Request,
    db: Session = Depends(get_db),
    status: Optional[str] = Query(None),
    severity: Optional[str] = Query(None),
    page: int = Query(1, ge=1),
    per_page: int = Query(20, ge=1, le=100),
):
    """Paginated claims list with filters."""
    query = db.query(FNOLRecord)

    # Apply filters
    if status:
        query = query.filter(FNOLRecord.review_status == status)
    if severity:
        query = query.filter(FNOLRecord.severity_bucket == severity)

    # Get total count for pagination
    total = query.count()
    total_pages = (total + per_page - 1) // per_page

    # Get paginated results
    claims = (
        query.order_by(desc(FNOLRecord.submitted_at))
        .offset((page - 1) * per_page)
        .limit(per_page)
        .all()
    )

    # Check if this is an HTMX request for partial update
    if request.headers.get("HX-Request"):
        return templates.TemplateResponse(
            request,
            "components/claims_table.html",
            {
                "claims": claims,
                "page": page,
                "total_pages": total_pages,
                "status": status,
                "severity": severity,
            },
        )

    return templates.TemplateResponse(
        request,
        "dashboard/claims.html",
        {
            "claims": claims,
            "page": page,
            "total_pages": total_pages,
            "total": total,
            "status": status,
            "severity": severity,
            "statuses": ["pending_review", "in_review", "approved", "rejected", "escalated"],
            "severities": ["low", "medium", "high", "critical"],
        },
    )


# --- Claim Detail ---


@dashboard_router.get("/claims/{claim_id}", response_class=HTMLResponse)
async def claim_detail(
    request: Request, claim_id: int, db: Session = Depends(get_db)
):
    """Single claim detail page."""
    claim = db.query(FNOLRecord).filter(FNOLRecord.id == claim_id).first()
    if not claim:
        raise HTTPException(status_code=404, detail="Claim not found")

    return templates.TemplateResponse(
        request,
        "dashboard/claim_detail.html",
        {
            "claim": claim,
        },
    )


@dashboard_router.post("/claims/{claim_id}/action", response_class=HTMLResponse)
async def claim_action(
    request: Request,
    claim_id: int,
    action: str = Form(...),
    notes: Optional[str] = Form(None),
    assigned_to: Optional[str] = Form(None),
    db: Session = Depends(get_db),
):
    """Handle claim override actions."""
    claim = db.query(FNOLRecord).filter(FNOLRecord.id == claim_id).first()
    if not claim:
        raise HTTPException(status_code=404, detail="Claim not found")

    # Map action to status
    action_to_status = {
        "approve": "approved",
        "reject": "rejected",
        "escalate": "escalated",
        "request_info": "pending_review",
        "start_review": "in_review",
    }

    if action not in action_to_status:
        raise HTTPException(status_code=400, detail="Invalid action")

    # Update claim
    claim.review_status = action_to_status[action]
    claim.reviewed_at = datetime.utcnow()
    claim.reviewed_by = "admin"  # TODO: Get from auth when implemented

    if action != claim.recommended_action:
        claim.human_override_action = action

    if notes:
        existing_notes = claim.reviewer_notes or ""
        timestamp = datetime.utcnow().strftime("%Y-%m-%d %H:%M")
        claim.reviewer_notes = f"{existing_notes}\n[{timestamp}] {action.upper()}: {notes}".strip()

    if assigned_to:
        claim.assigned_to = assigned_to

    db.commit()

    logger.info(f"Claim {claim_id} action: {action} by admin")

    # Return updated detail page or redirect
    if request.headers.get("HX-Request"):
        return templates.TemplateResponse(
            request,
            "components/claim_status.html",
            {"claim": claim},
        )

    return RedirectResponse(url=f"/dashboard/claims/{claim_id}", status_code=303)


@dashboard_router.post("/claims/{claim_id}/notes", response_class=HTMLResponse)
async def add_claim_notes(
    request: Request,
    claim_id: int,
    notes: str = Form(...),
    db: Session = Depends(get_db),
):
    """Add notes to a claim."""
    claim = db.query(FNOLRecord).filter(FNOLRecord.id == claim_id).first()
    if not claim:
        raise HTTPException(status_code=404, detail="Claim not found")

    existing_notes = claim.reviewer_notes or ""
    timestamp = datetime.utcnow().strftime("%Y-%m-%d %H:%M")
    claim.reviewer_notes = f"{existing_notes}\n[{timestamp}] NOTE: {notes}".strip()

    db.commit()

    if request.headers.get("HX-Request"):
        return templates.TemplateResponse(
            request,
            "components/notes_section.html",
            {"claim": claim},
        )

    return RedirectResponse(url=f"/dashboard/claims/{claim_id}", status_code=303)


# --- Configuration ---


@dashboard_router.get("/config", response_class=HTMLResponse)
async def config_page(request: Request):
    """Configuration page for guardrails and thresholds."""
    config = get_guardrails_config()

    return templates.TemplateResponse(
        request,
        "dashboard/config.html",
        {
            "thresholds": config.thresholds,
            "required_fields": config.required_fields,
            "keyword_categories": config.keyword_categories,
        },
    )


@dashboard_router.post("/config/thresholds", response_class=HTMLResponse)
async def update_thresholds(
    request: Request,
    escalation_confidence: float = Form(...),
    high_value_amount: float = Form(...),
    auto_approve_confidence: float = Form(...),
):
    """Update threshold configuration."""
    config = get_guardrails_config()

    config.update_threshold("escalation_confidence", escalation_confidence)
    config.update_threshold("high_value_amount", high_value_amount)
    config.update_threshold("auto_approve_confidence", auto_approve_confidence)

    if request.headers.get("HX-Request"):
        return templates.TemplateResponse(
            request,
            "components/thresholds_form.html",
            {
                "thresholds": config.thresholds,
                "saved": True,
            },
        )

    return RedirectResponse(url="/dashboard/config", status_code=303)


@dashboard_router.post("/config/required-fields", response_class=HTMLResponse)
async def update_required_fields(
    request: Request,
    fields: str = Form(...),
):
    """Update required fields configuration."""
    config = get_guardrails_config()

    # Parse comma-separated fields
    field_list = [f.strip() for f in fields.split(",") if f.strip()]
    config.update_required_fields(field_list)

    if request.headers.get("HX-Request"):
        return templates.TemplateResponse(
            request,
            "components/required_fields_form.html",
            {
                "required_fields": config.required_fields,
                "saved": True,
            },
        )

    return RedirectResponse(url="/dashboard/config", status_code=303)


@dashboard_router.post("/config/keywords/{category}/toggle", response_class=HTMLResponse)
async def toggle_keyword_category(
    request: Request,
    category: str,
    enabled: bool = Form(...),
):
    """Toggle a keyword category on/off."""
    config = get_guardrails_config()
    config.toggle_keyword_category(category, enabled)

    if request.headers.get("HX-Request"):
        return templates.TemplateResponse(
            request,
            "components/keyword_category.html",
            {
                "category": category,
                "config": config.keyword_categories.get(category, {}),
            },
        )

    return RedirectResponse(url="/dashboard/config", status_code=303)


@dashboard_router.post("/config/keywords/{category}/add", response_class=HTMLResponse)
async def add_keyword(
    request: Request,
    category: str,
    keyword: str = Form(...),
):
    """Add a keyword to a category."""
    config = get_guardrails_config()
    config.add_keyword(category, keyword.strip().lower())

    if request.headers.get("HX-Request"):
        return templates.TemplateResponse(
            request,
            "components/keyword_category.html",
            {
                "category": category,
                "config": config.keyword_categories.get(category, {}),
            },
        )

    return RedirectResponse(url="/dashboard/config", status_code=303)


@dashboard_router.post("/config/keywords/{category}/remove", response_class=HTMLResponse)
async def remove_keyword(
    request: Request,
    category: str,
    keyword: str = Form(...),
):
    """Remove a keyword from a category."""
    config = get_guardrails_config()
    config.remove_keyword(category, keyword)

    if request.headers.get("HX-Request"):
        return templates.TemplateResponse(
            request,
            "components/keyword_category.html",
            {
                "category": category,
                "config": config.keyword_categories.get(category, {}),
            },
        )

    return RedirectResponse(url="/dashboard/config", status_code=303)


# --- Analytics ---


@dashboard_router.get("/analytics", response_class=HTMLResponse)
async def analytics_page(request: Request, db: Session = Depends(get_db)):
    """Analytics dashboard with charts."""
    # Get counts by status
    status_counts = (
        db.query(FNOLRecord.review_status, func.count(FNOLRecord.id))
        .group_by(FNOLRecord.review_status)
        .all()
    )
    status_data = {status: count for status, count in status_counts}

    # Get counts by severity
    severity_counts = (
        db.query(FNOLRecord.severity_bucket, func.count(FNOLRecord.id))
        .group_by(FNOLRecord.severity_bucket)
        .all()
    )
    severity_data = {severity or "unknown": count for severity, count in severity_counts}

    # Get counts by recommended action
    action_counts = (
        db.query(FNOLRecord.recommended_action, func.count(FNOLRecord.id))
        .group_by(FNOLRecord.recommended_action)
        .all()
    )
    action_data = {action or "unknown": count for action, count in action_counts}

    # Calculate auto-approve rate
    total = db.query(func.count(FNOLRecord.id)).scalar() or 0
    auto_approved = (
        db.query(func.count(FNOLRecord.id))
        .filter(FNOLRecord.recommended_action == "auto_acknowledge")
        .scalar()
        or 0
    )
    auto_approve_rate = (auto_approved / total * 100) if total > 0 else 0

    # Average confidence
    avg_confidence = db.query(func.avg(FNOLRecord.confidence)).scalar() or 0

    return templates.TemplateResponse(
        request,
        "dashboard/analytics.html",
        {
            "status_data": status_data,
            "severity_data": severity_data,
            "action_data": action_data,
            "total_claims": total,
            "auto_approve_rate": round(auto_approve_rate, 1),
            "avg_confidence": round(float(avg_confidence) * 100, 1),
        },
    )
