"""Pydantic models for API request and response schemas."""

from datetime import date, datetime
from typing import Optional

from pydantic import BaseModel, Field


# --- Request Schemas ---


class FNOLTextRequest(BaseModel):
    """Request schema for text-based FNOL submission."""

    content: str = Field(..., description="The FNOL document content as text")
    policy_number: Optional[str] = Field(
        None, description="Optional policy number for context"
    )


# --- Response Schemas ---


class UsageInfo(BaseModel):
    """Token usage and cost information for an LLM request."""

    input_tokens: int = Field(..., description="Number of input tokens")
    output_tokens: int = Field(..., description="Number of output tokens")
    total_tokens: int = Field(..., description="Total tokens used")
    input_cost_usd: float = Field(..., description="Cost of input tokens in USD")
    output_cost_usd: float = Field(..., description="Cost of output tokens in USD")
    total_cost_usd: float = Field(..., description="Total cost in USD")
    model: str = Field(..., description="Model used for the request")


class ExtractedData(BaseModel):
    """Data extracted from the FNOL document."""

    incident_date: Optional[str] = Field(None, description="Date of the incident")
    incident_type: Optional[str] = Field(
        None, description="Type of incident (collision, theft, etc.)"
    )
    estimated_amount: Optional[float] = Field(
        None, description="Estimated claim amount"
    )
    parties_involved: Optional[int] = Field(
        None, description="Number of parties involved"
    )
    location: Optional[str] = Field(None, description="Location of incident")
    description: Optional[str] = Field(None, description="Brief incident description")


class AnalysisResult(BaseModel):
    """Result of FNOL analysis."""

    needs_review: bool = Field(
        ..., description="Whether the FNOL requires human review"
    )
    confidence: float = Field(
        ..., ge=0.0, le=1.0, description="Confidence score of the decision"
    )
    reasoning: str = Field(..., description="Explanation of the decision")
    risk_factors: list[str] = Field(
        default_factory=list, description="Identified risk factors"
    )
    extracted_data: ExtractedData = Field(
        default_factory=ExtractedData, description="Data extracted from FNOL"
    )
    usage: Optional[UsageInfo] = Field(
        None, description="Token usage and cost information"
    )


class FNOLResponse(BaseModel):
    """Response schema for FNOL analysis."""

    success: bool = Field(..., description="Whether the analysis completed successfully")
    analysis: Optional[AnalysisResult] = Field(
        None, description="Analysis result if successful"
    )
    error: Optional[str] = Field(None, description="Error message if unsuccessful")
    policy_found: bool = Field(
        False, description="Whether a matching policy was found"
    )
    processing_time_ms: float = Field(
        ..., description="Processing time in milliseconds"
    )


class HealthResponse(BaseModel):
    """Response schema for health check endpoint."""

    status: str = Field(..., description="Overall health status")
    database: str = Field(..., description="Database connection status")
    llm_service: str = Field(..., description="LLM service status")
    version: str = Field(..., description="Application version")


class PolicyResponse(BaseModel):
    """Response schema for policy lookup."""

    policy_number: str
    holder_name: str
    coverage_type: str
    coverage_limits: dict
    deductible: float
    effective_date: date
    expiration_date: date
    exclusions: list[str]
    is_active: bool


class ErrorResponse(BaseModel):
    """Standard error response schema."""

    error: str = Field(..., description="Error message")
    detail: Optional[str] = Field(None, description="Detailed error information")
