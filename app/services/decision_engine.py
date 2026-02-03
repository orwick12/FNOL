"""Decision engine for orchestrating FNOL analysis."""

import logging
from typing import Any, Optional

from app.api.schemas import (
    AnalysisResult,
    ExtractedData,
    RecommendedAction,
    SeverityBucket,
)
from app.services.guardrails import GuardrailService
from app.services.llm_service import LLMService

logger = logging.getLogger(__name__)


class DecisionEngine:
    """Orchestrates the FNOL analysis workflow."""

    def __init__(
        self,
        llm_service: LLMService,
        high_value_threshold: float = 10000.00,
        confidence_threshold: float = 0.85,
        guardrail_service: Optional[GuardrailService] = None,
    ):
        """
        Initialize the decision engine.

        Args:
            llm_service: LLM service for analysis
            high_value_threshold: Dollar threshold for high-value claims
            confidence_threshold: Minimum confidence to auto-approve
            guardrail_service: Optional guardrail service for business rules
        """
        self._llm_service = llm_service
        self._high_value_threshold = high_value_threshold
        self._confidence_threshold = confidence_threshold
        self._guardrail_service = guardrail_service

    async def analyze(
        self, fnol_content: str, policy_info: Optional[dict[str, Any]] = None
    ) -> AnalysisResult:
        """
        Analyze an FNOL document and determine if it needs review.

        Args:
            fnol_content: The FNOL document text
            policy_info: Optional policy information

        Returns:
            AnalysisResult with decision and supporting data
        """
        # Get LLM analysis
        llm_result = await self._llm_service.analyze_fnol(
            fnol_content=fnol_content,
            policy_info=policy_info,
            high_value_threshold=self._high_value_threshold,
        )

        # Apply guardrails if service is available
        policy_number = policy_info.get("policy_number") if policy_info else None
        if self._guardrail_service:
            llm_result = self._guardrail_service.apply_guardrails(
                llm_result, fnol_content, policy_number
            )

        # Extract data from LLM response
        extracted_raw = llm_result.get("extracted_data", {})
        extracted_data = ExtractedData(
            incident_date=extracted_raw.get("incident_date"),
            incident_type=extracted_raw.get("incident_type"),
            estimated_amount=extracted_raw.get("estimated_amount"),
            parties_involved=extracted_raw.get("parties_involved"),
            location=extracted_raw.get("location"),
            description=extracted_raw.get("description"),
        )

        # Get LLM's decision (possibly modified by guardrails)
        needs_review = llm_result.get("needs_review", True)
        confidence = llm_result.get("confidence", 0.5)
        reasoning = llm_result.get("reasoning", "")
        risk_factors = llm_result.get("risk_factors", [])

        # Apply additional business rules

        # Rule 1: Low confidence always needs review
        if confidence < self._confidence_threshold and not needs_review:
            needs_review = True
            reasoning = f"Low confidence ({confidence:.2f}) - {reasoning}"
            if "low_confidence" not in risk_factors:
                risk_factors.append("low_confidence")

        # Rule 2: No policy info always needs review
        if policy_info is None:
            if not needs_review:
                needs_review = True
                reasoning = f"No policy information available - {reasoning}"
            if "no_policy_info" not in risk_factors:
                risk_factors.append("no_policy_info")

        # Rule 3: High-value claims always need review
        estimated = extracted_data.estimated_amount
        if estimated and estimated > self._high_value_threshold:
            if not needs_review:
                needs_review = True
                reasoning = f"High-value claim (${estimated:,.2f}) - {reasoning}"
            if "high_value_claim" not in risk_factors:
                risk_factors.append("high_value_claim")

        # Rule 4: Multiple parties always need review
        parties = extracted_data.parties_involved
        if parties and parties > 2:
            if not needs_review:
                needs_review = True
                reasoning = f"Multiple parties involved ({parties}) - {reasoning}"
            if "multiple_parties" not in risk_factors:
                risk_factors.append("multiple_parties")

        # Get new fields from guardrails/LLM result
        recommended_action = llm_result.get("recommended_action", RecommendedAction.ROUTE_TO_ADJUSTER.value)
        if isinstance(recommended_action, str):
            try:
                recommended_action = RecommendedAction(recommended_action)
            except ValueError:
                recommended_action = RecommendedAction.ROUTE_TO_ADJUSTER

        severity_bucket = llm_result.get("severity_bucket", SeverityBucket.LOW.value)
        if isinstance(severity_bucket, str):
            try:
                severity_bucket = SeverityBucket(severity_bucket)
            except ValueError:
                severity_bucket = SeverityBucket.LOW

        return AnalysisResult(
            needs_review=needs_review,
            confidence=confidence,
            reasoning=reasoning,
            risk_factors=risk_factors,
            extracted_data=extracted_data,
            usage=llm_result.get("usage"),
            recommended_action=recommended_action,
            severity_bucket=severity_bucket,
            missing_info=llm_result.get("missing_info", []),
            rationale=llm_result.get("rationale", reasoning),
            policy_questions=llm_result.get("policy_questions", []),
            compliance_flags=llm_result.get("compliance_flags", []),
        )
