"""LLM service for FNOL analysis using Claude API."""

import json
import logging
import re
from typing import Any, Optional

import anthropic

logger = logging.getLogger(__name__)

# Pricing per million tokens (as of January 2026)
# Update these values if Anthropic changes pricing
MODEL_PRICING = {
    "claude-haiku-4-5-20250514": {"input": 0.80, "output": 4.00},
    "claude-haiku-4-5": {"input": 0.80, "output": 4.00},
    "claude-sonnet-4-20250514": {"input": 3.00, "output": 15.00},
    "claude-opus-4-5-20251101": {"input": 15.00, "output": 75.00},
}

# Default pricing if model not found
DEFAULT_PRICING = {"input": 3.00, "output": 15.00}


def calculate_cost(model: str, input_tokens: int, output_tokens: int) -> dict[str, Any]:
    """
    Calculate the cost of an API call based on token usage.

    Args:
        model: The model used for the request
        input_tokens: Number of input tokens
        output_tokens: Number of output tokens

    Returns:
        Dictionary with token counts and cost breakdown
    """
    pricing = MODEL_PRICING.get(model, DEFAULT_PRICING)

    input_cost = (input_tokens / 1_000_000) * pricing["input"]
    output_cost = (output_tokens / 1_000_000) * pricing["output"]
    total_cost = input_cost + output_cost

    return {
        "input_tokens": input_tokens,
        "output_tokens": output_tokens,
        "total_tokens": input_tokens + output_tokens,
        "input_cost_usd": round(input_cost, 6),
        "output_cost_usd": round(output_cost, 6),
        "total_cost_usd": round(total_cost, 6),
        "model": model,
    }


def extract_json_from_response(response_text: str) -> dict[str, Any]:
    """
    Extract JSON from LLM response that may be wrapped in markdown code blocks
    or contain extra text before/after the JSON object.

    Args:
        response_text: Raw response text from the LLM

    Returns:
        Parsed JSON dictionary

    Raises:
        json.JSONDecodeError: If no valid JSON can be extracted
    """
    text = response_text.strip()

    # Try direct parsing first (cleanest case)
    try:
        return json.loads(text)
    except json.JSONDecodeError:
        pass

    # Try extracting from markdown code blocks: ```json ... ``` or ``` ... ```
    code_block_pattern = r"```(?:json)?\s*([\s\S]*?)\s*```"
    matches = re.findall(code_block_pattern, text)
    for match in matches:
        try:
            return json.loads(match.strip())
        except json.JSONDecodeError:
            continue

    # Try finding a JSON object by matching braces
    # Find the first { and last } to extract the JSON object
    first_brace = text.find("{")
    last_brace = text.rfind("}")
    if first_brace != -1 and last_brace != -1 and last_brace > first_brace:
        try:
            return json.loads(text[first_brace : last_brace + 1])
        except json.JSONDecodeError:
            pass

    # If all extraction attempts fail, raise the original error
    raise json.JSONDecodeError("No valid JSON found in response", text, 0)

ANALYSIS_PROMPT = """You are an insurance claims analyst assistant. Analyze the following First Notice of Loss (FNOL) document and determine if it requires human review.

## Review Criteria
Flag for human review if ANY of the following apply:
1. **High Value Claim**: Estimated damages exceed ${high_value_threshold:,.2f}
2. **Liability Issues**: Liability is unclear, disputed, or involves multiple parties at fault
3. **Fraud Indicators**: Inconsistent details, suspicious timing, or other red flags
4. **Coverage Concerns**: Potential coverage gaps, exclusions that may apply, or policy limits that may be exceeded
5. **Complex Damages**: Bodily injury, multiple vehicles, property damage, or total loss
6. **Missing Information**: Critical details are missing or unclear
7. **Special Circumstances**: Commercial vehicle, rental car, uninsured motorist, or hit-and-run

## Recommended Actions
Based on your analysis, recommend one of these actions:
- **route_to_adjuster**: Standard claim requiring adjuster review
- **request_info**: Missing critical information, need to request from claimant
- **auto_acknowledge**: Simple, low-risk claim that can be auto-acknowledged
- **escalate**: Requires immediate supervisor attention (fraud, legal, injury, etc.)

## Severity Levels
Classify the claim severity:
- **low**: Simple claims under $10,000 with clear liability
- **medium**: Claims $10,000-$50,000 or with minor complications
- **high**: Claims $50,000-$100,000 or fraud/liability concerns
- **critical**: Claims >$100,000, injuries, legal involvement, or fatalities

## Policy Information
{policy_context}

## FNOL Document
{fnol_content}

## Instructions
Analyze this FNOL and provide your assessment in the following JSON format:
{{
    "needs_review": true/false,
    "confidence": 0.0-1.0,
    "reasoning": "Brief explanation of your decision",
    "risk_factors": ["list", "of", "identified", "risk", "factors"],
    "extracted_data": {{
        "incident_date": "YYYY-MM-DD or null if not found",
        "incident_type": "collision/theft/vandalism/weather/other or null",
        "estimated_amount": numeric value or null,
        "parties_involved": numeric count or null,
        "location": "location description or null",
        "description": "brief incident summary"
    }},
    "recommended_action": "route_to_adjuster/request_info/auto_acknowledge/escalate",
    "severity_bucket": "low/medium/high/critical",
    "missing_info": ["list of fields that could not be extracted"],
    "rationale": "Short explanation for the recommended action",
    "policy_questions": ["Questions about coverage or policy that need clarification"],
    "compliance_flags": ["Any regulatory or compliance concerns identified"]
}}

Respond ONLY with the JSON object, no additional text."""


class LLMService:
    """Service for interacting with Claude API for FNOL analysis."""

    def __init__(self, api_key: str, model: str = "claude-sonnet-4-20250514", max_tokens: int = 4096):
        """
        Initialize the LLM service.

        Args:
            api_key: Anthropic API key
            model: Model to use for analysis
            max_tokens: Maximum tokens in response
        """
        self._client = anthropic.Anthropic(api_key=api_key)
        self._model = model
        self._max_tokens = max_tokens

    async def analyze_fnol(
        self,
        fnol_content: str,
        policy_info: Optional[dict[str, Any]] = None,
        high_value_threshold: float = 10000.00,
    ) -> dict[str, Any]:
        """
        Analyze an FNOL document using the LLM.

        Args:
            fnol_content: The FNOL document text
            policy_info: Optional policy information for context
            high_value_threshold: Dollar amount threshold for high-value claims

        Returns:
            Analysis result dictionary
        """
        # Format policy context
        if policy_info:
            policy_context = f"""Policy Number: {policy_info.get('policy_number', 'Unknown')}
Holder: {policy_info.get('holder_name', 'Unknown')}
Coverage Type: {policy_info.get('coverage_type', 'Unknown')}
Coverage Limits: {json.dumps(policy_info.get('coverage_limits', {}), indent=2)}
Deductible: ${policy_info.get('deductible', 0):,.2f}
Exclusions: {', '.join(policy_info.get('exclusions', [])) or 'None listed'}"""
        else:
            policy_context = "No policy information available. Flag for review if policy cannot be verified."

        # Build the prompt
        prompt = ANALYSIS_PROMPT.format(
            high_value_threshold=high_value_threshold,
            policy_context=policy_context,
            fnol_content=fnol_content,
        )

        try:
            # Call Claude API (synchronous call wrapped for async context)
            response = self._client.messages.create(
                model=self._model,
                max_tokens=self._max_tokens,
                messages=[{"role": "user", "content": prompt}],
            )

            # Extract token usage and calculate cost
            usage = response.usage
            cost_info = calculate_cost(
                model=self._model,
                input_tokens=usage.input_tokens,
                output_tokens=usage.output_tokens,
            )

            # Log usage and cost
            logger.info(
                f"LLM Usage: {cost_info['input_tokens']} input + {cost_info['output_tokens']} output = "
                f"{cost_info['total_tokens']} total tokens | Cost: ${cost_info['total_cost_usd']:.4f}"
            )

            # Extract the response text
            response_text = response.content[0].text
            logger.debug(f"Raw LLM response: {response_text[:500]}...")

            # Parse JSON response (handles markdown code blocks and extra text)
            result = extract_json_from_response(response_text)

            # Validate required fields
            if "needs_review" not in result:
                result["needs_review"] = True  # Default to review if uncertain
            if "confidence" not in result:
                result["confidence"] = 0.5
            if "reasoning" not in result:
                result["reasoning"] = "Analysis completed but reasoning not provided"
            if "risk_factors" not in result:
                result["risk_factors"] = []
            if "extracted_data" not in result:
                result["extracted_data"] = {}

            # Include usage info in the result
            result["usage"] = cost_info

            return result

        except json.JSONDecodeError as e:
            logger.error(f"Failed to parse LLM response as JSON: {e}")
            logger.error(f"Raw response was: {response_text[:1000]}")
            # Return a safe default that flags for review
            return {
                "needs_review": True,
                "confidence": 0.0,
                "reasoning": "Failed to parse LLM response - flagging for manual review",
                "risk_factors": ["parsing_error"],
                "extracted_data": {},
            }
        except anthropic.APIError as e:
            logger.error(f"Anthropic API error: {e}")
            raise RuntimeError(f"LLM service error: {str(e)}")
        except Exception as e:
            logger.exception("Unexpected error in LLM analysis")
            raise RuntimeError(f"Analysis failed: {str(e)}")
