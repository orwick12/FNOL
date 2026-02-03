"""Guardrails service for applying business rules to FNOL analysis."""

import logging
import re
from pathlib import Path
from typing import Any, Optional

import yaml

from app.api.schemas import RecommendedAction, SeverityBucket

logger = logging.getLogger(__name__)


class GuardrailsConfig:
    """Configuration loaded from guardrails.yaml."""

    def __init__(self, config_path: Path):
        """Load guardrails configuration from YAML file."""
        self._config_path = config_path
        self._config = self._load_config()

    def _load_config(self) -> dict[str, Any]:
        """Load and parse the YAML configuration file."""
        try:
            with open(self._config_path, "r", encoding="utf-8") as f:
                config = yaml.safe_load(f)
                logger.info(f"Loaded guardrails config from {self._config_path}")
                return config or {}
        except FileNotFoundError:
            logger.warning(f"Guardrails config not found at {self._config_path}, using defaults")
            return self._default_config()
        except yaml.YAMLError as e:
            logger.error(f"Error parsing guardrails config: {e}")
            return self._default_config()

    def _default_config(self) -> dict[str, Any]:
        """Return default configuration."""
        return {
            "thresholds": {
                "escalation_confidence": 0.7,
                "high_value_amount": 10000.00,
                "auto_approve_confidence": 0.85,
            },
            "required_fields": ["incident_date", "incident_type", "location", "policy_number"],
            "keyword_categories": {},
            "severity_rules": {},
        }

    def reload(self) -> None:
        """Reload configuration from file."""
        self._config = self._load_config()

    @property
    def thresholds(self) -> dict[str, float]:
        """Get threshold values."""
        return self._config.get("thresholds", {})

    @property
    def escalation_confidence(self) -> float:
        """Get escalation confidence threshold."""
        return self.thresholds.get("escalation_confidence", 0.7)

    @property
    def high_value_amount(self) -> float:
        """Get high value claim threshold."""
        return self.thresholds.get("high_value_amount", 10000.00)

    @property
    def auto_approve_confidence(self) -> float:
        """Get auto-approve confidence threshold."""
        return self.thresholds.get("auto_approve_confidence", 0.85)

    @property
    def required_fields(self) -> list[str]:
        """Get list of required fields."""
        return self._config.get("required_fields", [])

    @property
    def keyword_categories(self) -> dict[str, Any]:
        """Get keyword categories configuration."""
        return self._config.get("keyword_categories", {})

    def get_enabled_keywords(self) -> dict[str, list[str]]:
        """Get all enabled keyword categories with their keywords."""
        enabled = {}
        for category, config in self.keyword_categories.items():
            if config.get("enabled", True):
                enabled[category] = config.get("keywords", [])
        return enabled

    @property
    def severity_rules(self) -> dict[str, Any]:
        """Get severity classification rules."""
        return self._config.get("severity_rules", {})

    def update_threshold(self, key: str, value: float) -> None:
        """Update a threshold value and save to file."""
        if "thresholds" not in self._config:
            self._config["thresholds"] = {}
        self._config["thresholds"][key] = value
        self._save_config()

    def update_required_fields(self, fields: list[str]) -> None:
        """Update required fields list and save to file."""
        self._config["required_fields"] = fields
        self._save_config()

    def toggle_keyword_category(self, category: str, enabled: bool) -> None:
        """Enable or disable a keyword category."""
        if category in self._config.get("keyword_categories", {}):
            self._config["keyword_categories"][category]["enabled"] = enabled
            self._save_config()

    def add_keyword(self, category: str, keyword: str) -> None:
        """Add a keyword to a category."""
        if category in self._config.get("keyword_categories", {}):
            keywords = self._config["keyword_categories"][category].get("keywords", [])
            if keyword not in keywords:
                keywords.append(keyword)
                self._config["keyword_categories"][category]["keywords"] = keywords
                self._save_config()

    def remove_keyword(self, category: str, keyword: str) -> None:
        """Remove a keyword from a category."""
        if category in self._config.get("keyword_categories", {}):
            keywords = self._config["keyword_categories"][category].get("keywords", [])
            if keyword in keywords:
                keywords.remove(keyword)
                self._config["keyword_categories"][category]["keywords"] = keywords
                self._save_config()

    def _save_config(self) -> None:
        """Save current configuration to file."""
        try:
            with open(self._config_path, "w", encoding="utf-8") as f:
                yaml.safe_dump(self._config, f, default_flow_style=False, sort_keys=False)
            logger.info(f"Saved guardrails config to {self._config_path}")
        except Exception as e:
            logger.error(f"Error saving guardrails config: {e}")


class GuardrailService:
    """Service for applying guardrail rules to FNOL analysis."""

    def __init__(self, config: GuardrailsConfig):
        """Initialize the guardrail service with configuration."""
        self._config = config

    @property
    def config(self) -> GuardrailsConfig:
        """Get the configuration object."""
        return self._config

    def detect_keywords(self, text: str) -> dict[str, list[str]]:
        """
        Detect keywords from enabled categories in the text.

        Args:
            text: Text to search for keywords

        Returns:
            Dictionary mapping category names to lists of found keywords
        """
        text_lower = text.lower()
        found = {}

        for category, keywords in self._config.get_enabled_keywords().items():
            matched = []
            for keyword in keywords:
                # Use word boundary matching for more accurate detection
                pattern = r"\b" + re.escape(keyword.lower()) + r"\b"
                if re.search(pattern, text_lower):
                    matched.append(keyword)
            if matched:
                found[category] = matched

        return found

    def check_missing_fields(
        self, extracted_data: dict[str, Any], policy_number: Optional[str] = None
    ) -> list[str]:
        """
        Check which required fields are missing from extracted data.

        Args:
            extracted_data: Data extracted from the FNOL
            policy_number: Policy number if provided separately

        Returns:
            List of missing field names
        """
        missing = []
        for field in self._config.required_fields:
            if field == "policy_number":
                if not policy_number and not extracted_data.get("policy_number"):
                    missing.append(field)
            else:
                value = extracted_data.get(field)
                if value is None or (isinstance(value, str) and not value.strip()):
                    missing.append(field)
        return missing

    def determine_severity(
        self,
        detected_keywords: dict[str, list[str]],
        confidence: float,
        extracted_data: dict[str, Any],
    ) -> SeverityBucket:
        """
        Determine severity bucket based on rules.

        Args:
            detected_keywords: Keywords found in the FNOL
            confidence: Confidence score from LLM
            extracted_data: Data extracted from the FNOL

        Returns:
            SeverityBucket classification
        """
        estimated_amount = extracted_data.get("estimated_amount") or 0
        parties_involved = extracted_data.get("parties_involved") or 1

        # Check critical conditions
        if "injury" in detected_keywords or "legal" in detected_keywords:
            return SeverityBucket.CRITICAL
        if estimated_amount > 100000:
            return SeverityBucket.CRITICAL
        if parties_involved > 4:
            return SeverityBucket.CRITICAL

        # Check high conditions
        if "fraud" in detected_keywords or "liability_dispute" in detected_keywords:
            return SeverityBucket.HIGH
        if estimated_amount > 50000:
            return SeverityBucket.HIGH
        if parties_involved > 3:
            return SeverityBucket.HIGH

        # Check medium conditions
        if "coverage_concern" in detected_keywords:
            return SeverityBucket.MEDIUM
        if estimated_amount > 10000:
            return SeverityBucket.MEDIUM
        if confidence < 0.85:
            return SeverityBucket.MEDIUM

        # Default to low
        return SeverityBucket.LOW

    def apply_guardrails(
        self,
        llm_result: dict[str, Any],
        fnol_content: str,
        policy_number: Optional[str] = None,
    ) -> dict[str, Any]:
        """
        Apply guardrail rules to modify the LLM analysis result.

        Rules applied (in priority order):
        1. Confidence < escalation_threshold -> escalate
        2. Escalation keywords detected -> escalate
        3. Missing required fields -> request_info
        4. Escalate takes priority over request_info

        Args:
            llm_result: Analysis result from the LLM
            fnol_content: Raw FNOL content for keyword detection
            policy_number: Policy number if provided separately

        Returns:
            Modified analysis result with guardrail-applied fields
        """
        result = dict(llm_result)
        extracted_data = result.get("extracted_data", {})
        confidence = result.get("confidence", 0.5)

        # Detect keywords in the FNOL content
        detected_keywords = self.detect_keywords(fnol_content)

        # Check for missing required fields
        missing_fields = self.check_missing_fields(extracted_data, policy_number)

        # Determine severity
        severity = self.determine_severity(detected_keywords, confidence, extracted_data)
        result["severity_bucket"] = severity.value

        # Track guardrail-triggered changes
        guardrail_reasons = []
        should_escalate = False
        should_request_info = False

        # Rule 1: Low confidence -> escalate
        if confidence < self._config.escalation_confidence:
            should_escalate = True
            guardrail_reasons.append(
                f"Low confidence ({confidence:.2f} < {self._config.escalation_confidence})"
            )

        # Rule 2: Escalation keywords detected -> escalate
        escalation_categories = ["fraud", "legal", "injury", "liability_dispute"]
        for category in escalation_categories:
            if category in detected_keywords:
                should_escalate = True
                keywords_found = ", ".join(detected_keywords[category])
                guardrail_reasons.append(f"{category} keywords detected: {keywords_found}")

        # Rule 3: Missing required fields -> request_info
        if missing_fields:
            should_request_info = True
            guardrail_reasons.append(f"Missing required fields: {', '.join(missing_fields)}")

        # Apply actions (escalate takes priority)
        if should_escalate:
            result["recommended_action"] = RecommendedAction.ESCALATE.value
            result["needs_review"] = True
        elif should_request_info:
            result["recommended_action"] = RecommendedAction.REQUEST_INFO.value
            result["needs_review"] = True
        else:
            # Use LLM's recommended action or default
            llm_action = result.get("recommended_action")
            if not llm_action:
                # Auto-acknowledge if high confidence and no issues
                if confidence >= self._config.auto_approve_confidence and not result.get("needs_review"):
                    result["recommended_action"] = RecommendedAction.AUTO_ACKNOWLEDGE.value
                else:
                    result["recommended_action"] = RecommendedAction.ROUTE_TO_ADJUSTER.value

        # Update missing_info field
        if missing_fields:
            existing_missing = result.get("missing_info", [])
            result["missing_info"] = list(set(existing_missing + missing_fields))

        # Build rationale
        if guardrail_reasons:
            base_rationale = result.get("rationale", result.get("reasoning", ""))
            guardrail_note = "Guardrails applied: " + "; ".join(guardrail_reasons)
            result["rationale"] = f"{guardrail_note}. {base_rationale}".strip()
        elif not result.get("rationale"):
            result["rationale"] = result.get("reasoning", "")

        # Add detected keywords to risk factors
        for category, keywords in detected_keywords.items():
            risk_factor = f"{category}_keywords_detected"
            if risk_factor not in result.get("risk_factors", []):
                result.setdefault("risk_factors", []).append(risk_factor)

        return result
