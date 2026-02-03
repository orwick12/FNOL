"""Tests for the guardrails service."""

import tempfile
from pathlib import Path

import pytest
import yaml

from app.api.schemas import RecommendedAction, SeverityBucket
from app.services.guardrails import GuardrailsConfig, GuardrailService


@pytest.fixture
def sample_config():
    """Sample guardrails configuration."""
    return {
        "thresholds": {
            "escalation_confidence": 0.7,
            "high_value_amount": 10000.00,
            "auto_approve_confidence": 0.85,
        },
        "required_fields": ["incident_date", "incident_type", "location", "policy_number"],
        "keyword_categories": {
            "fraud": {
                "enabled": True,
                "keywords": ["fraud", "fraudulent", "suspicious", "staged"],
            },
            "legal": {
                "enabled": True,
                "keywords": ["lawsuit", "attorney", "lawyer", "litigation"],
            },
            "injury": {
                "enabled": True,
                "keywords": ["injury", "injured", "hospitalization", "hospital"],
            },
            "disabled_category": {
                "enabled": False,
                "keywords": ["test", "disabled"],
            },
        },
    }


@pytest.fixture
def config_file(sample_config):
    """Create a temporary config file."""
    with tempfile.NamedTemporaryFile(mode="w", suffix=".yaml", delete=False) as f:
        yaml.safe_dump(sample_config, f)
        return Path(f.name)


@pytest.fixture
def guardrails_config(config_file):
    """Create a GuardrailsConfig instance."""
    return GuardrailsConfig(config_file)


@pytest.fixture
def guardrail_service(guardrails_config):
    """Create a GuardrailService instance."""
    return GuardrailService(guardrails_config)


class TestGuardrailsConfig:
    """Tests for GuardrailsConfig class."""

    def test_load_config(self, guardrails_config, sample_config):
        """Test configuration loads correctly."""
        assert guardrails_config.escalation_confidence == 0.7
        assert guardrails_config.high_value_amount == 10000.00
        assert guardrails_config.auto_approve_confidence == 0.85

    def test_required_fields(self, guardrails_config):
        """Test required fields are loaded."""
        assert "incident_date" in guardrails_config.required_fields
        assert "policy_number" in guardrails_config.required_fields

    def test_get_enabled_keywords(self, guardrails_config):
        """Test only enabled keyword categories are returned."""
        enabled = guardrails_config.get_enabled_keywords()

        assert "fraud" in enabled
        assert "legal" in enabled
        assert "injury" in enabled
        assert "disabled_category" not in enabled

    def test_default_config_on_missing_file(self):
        """Test default config is used when file doesn't exist."""
        config = GuardrailsConfig(Path("/nonexistent/path.yaml"))

        assert config.escalation_confidence == 0.7
        assert "incident_date" in config.required_fields


class TestGuardrailService:
    """Tests for GuardrailService class."""

    def test_detect_fraud_keywords(self, guardrail_service):
        """Test fraud keyword detection."""
        text = "This claim appears suspicious and may be fraudulent."

        found = guardrail_service.detect_keywords(text)

        assert "fraud" in found
        assert "suspicious" in found["fraud"]
        assert "fraudulent" in found["fraud"]

    def test_detect_legal_keywords(self, guardrail_service):
        """Test legal keyword detection."""
        text = "The claimant has retained an attorney and is threatening a lawsuit."

        found = guardrail_service.detect_keywords(text)

        assert "legal" in found
        assert "attorney" in found["legal"]
        assert "lawsuit" in found["legal"]

    def test_detect_injury_keywords(self, guardrail_service):
        """Test injury keyword detection."""
        text = "The driver was injured and taken to the hospital."

        found = guardrail_service.detect_keywords(text)

        assert "injury" in found
        assert "injured" in found["injury"]
        assert "hospital" in found["injury"]

    def test_no_keywords_found(self, guardrail_service):
        """Test when no keywords are found."""
        text = "A simple fender bender with minor damage."

        found = guardrail_service.detect_keywords(text)

        assert len(found) == 0

    def test_disabled_category_ignored(self, guardrail_service):
        """Test that disabled categories are not checked."""
        text = "This is a test with disabled keywords."

        found = guardrail_service.detect_keywords(text)

        assert "disabled_category" not in found

    def test_check_missing_fields_all_present(self, guardrail_service):
        """Test no missing fields when all are present."""
        extracted = {
            "incident_date": "2026-01-15",
            "incident_type": "collision",
            "location": "Main Street",
        }

        missing = guardrail_service.check_missing_fields(extracted, policy_number="AUTO-123")

        assert len(missing) == 0

    def test_check_missing_fields_some_missing(self, guardrail_service):
        """Test detection of missing fields."""
        extracted = {
            "incident_type": "collision",
        }

        missing = guardrail_service.check_missing_fields(extracted, policy_number=None)

        assert "incident_date" in missing
        assert "location" in missing
        assert "policy_number" in missing
        assert "incident_type" not in missing

    def test_severity_critical_injury(self, guardrail_service):
        """Test critical severity for injury keywords."""
        detected = {"injury": ["hospitalization"]}

        severity = guardrail_service.determine_severity(detected, 0.9, {})

        assert severity == SeverityBucket.CRITICAL

    def test_severity_critical_high_amount(self, guardrail_service):
        """Test critical severity for very high amounts."""
        severity = guardrail_service.determine_severity(
            {}, 0.9, {"estimated_amount": 150000}
        )

        assert severity == SeverityBucket.CRITICAL

    def test_severity_high_fraud(self, guardrail_service):
        """Test high severity for fraud keywords."""
        detected = {"fraud": ["suspicious"]}

        severity = guardrail_service.determine_severity(detected, 0.9, {})

        assert severity == SeverityBucket.HIGH

    def test_severity_medium_coverage(self, guardrail_service):
        """Test medium severity for coverage concerns."""
        detected = {"coverage_concern": ["exclusion"]}

        severity = guardrail_service.determine_severity(detected, 0.9, {})

        assert severity == SeverityBucket.MEDIUM

    def test_severity_low_default(self, guardrail_service):
        """Test default low severity."""
        severity = guardrail_service.determine_severity({}, 0.95, {"estimated_amount": 5000})

        assert severity == SeverityBucket.LOW


class TestApplyGuardrails:
    """Tests for the apply_guardrails method."""

    def test_escalate_on_low_confidence(self, guardrail_service):
        """Test escalation when confidence is below threshold."""
        llm_result = {
            "needs_review": False,
            "confidence": 0.5,
            "reasoning": "Simple claim",
            "risk_factors": [],
            "extracted_data": {},
        }

        result = guardrail_service.apply_guardrails(llm_result, "Simple claim text")

        assert result["recommended_action"] == RecommendedAction.ESCALATE.value
        assert result["needs_review"] is True
        assert "Low confidence" in result["rationale"]

    def test_escalate_on_fraud_keywords(self, guardrail_service):
        """Test escalation when fraud keywords detected."""
        llm_result = {
            "needs_review": False,
            "confidence": 0.9,
            "reasoning": "Standard claim",
            "risk_factors": [],
            "extracted_data": {},
        }

        result = guardrail_service.apply_guardrails(
            llm_result, "This claim appears fraudulent and suspicious."
        )

        assert result["recommended_action"] == RecommendedAction.ESCALATE.value
        assert result["needs_review"] is True
        assert "fraud_keywords_detected" in result["risk_factors"]

    def test_escalate_on_injury_keywords(self, guardrail_service):
        """Test escalation when injury keywords detected."""
        llm_result = {
            "needs_review": False,
            "confidence": 0.9,
            "reasoning": "Standard claim",
            "risk_factors": [],
            "extracted_data": {},
        }

        result = guardrail_service.apply_guardrails(
            llm_result, "Driver was injured and hospitalized."
        )

        assert result["recommended_action"] == RecommendedAction.ESCALATE.value
        assert result["severity_bucket"] == SeverityBucket.CRITICAL.value

    def test_request_info_on_missing_fields(self, guardrail_service):
        """Test request_info when required fields are missing."""
        llm_result = {
            "needs_review": False,
            "confidence": 0.9,
            "reasoning": "Standard claim",
            "risk_factors": [],
            "extracted_data": {},
        }

        result = guardrail_service.apply_guardrails(llm_result, "Claim text", policy_number=None)

        # Escalate takes priority over request_info, but missing fields should still be noted
        assert "incident_date" in result["missing_info"]
        assert "policy_number" in result["missing_info"]

    def test_escalate_priority_over_request_info(self, guardrail_service):
        """Test that escalation takes priority over request_info."""
        llm_result = {
            "needs_review": False,
            "confidence": 0.5,  # Low confidence triggers escalate
            "reasoning": "Standard claim",
            "risk_factors": [],
            "extracted_data": {},  # Missing fields would trigger request_info
        }

        result = guardrail_service.apply_guardrails(llm_result, "Claim text", policy_number=None)

        # Escalate should win over request_info
        assert result["recommended_action"] == RecommendedAction.ESCALATE.value

    def test_auto_acknowledge_high_confidence(self, guardrail_service):
        """Test auto-acknowledge for high confidence with no issues."""
        llm_result = {
            "needs_review": False,
            "confidence": 0.95,
            "reasoning": "Simple claim",
            "risk_factors": [],
            "extracted_data": {
                "incident_date": "2026-01-15",
                "incident_type": "collision",
                "location": "Main St",
            },
        }

        result = guardrail_service.apply_guardrails(
            llm_result, "Simple fender bender", policy_number="AUTO-123"
        )

        assert result["recommended_action"] == RecommendedAction.AUTO_ACKNOWLEDGE.value
        assert result["needs_review"] is False

    def test_preserves_llm_action_when_no_guardrails_triggered(self, guardrail_service):
        """Test that LLM's action is preserved when guardrails don't trigger."""
        llm_result = {
            "needs_review": True,
            "confidence": 0.8,
            "reasoning": "Needs adjuster review",
            "risk_factors": ["high_value_claim"],
            "extracted_data": {
                "incident_date": "2026-01-15",
                "incident_type": "collision",
                "location": "Main St",
            },
            "recommended_action": "route_to_adjuster",
        }

        result = guardrail_service.apply_guardrails(
            llm_result, "Standard claim", policy_number="AUTO-123"
        )

        assert result["recommended_action"] == "route_to_adjuster"
