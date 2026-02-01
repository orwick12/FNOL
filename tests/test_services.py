"""Service unit tests."""

import pytest
from unittest.mock import AsyncMock, MagicMock, patch

from app.services.document_parser import DocumentParser
from app.services.decision_engine import DecisionEngine


class TestDocumentParser:
    """Tests for DocumentParser service."""

    def setup_method(self):
        """Set up test fixtures."""
        self.parser = DocumentParser()

    def test_parse_text_basic(self):
        """Test basic text parsing."""
        content = "Hello World"
        result = self.parser.parse_text(content)
        assert result == "Hello World"

    def test_parse_text_normalizes_line_endings(self):
        """Test that different line endings are normalized."""
        content = "Line1\r\nLine2\rLine3\nLine4"
        result = self.parser.parse_text(content)
        assert "\r" not in result
        assert "Line1\nLine2\nLine3\nLine4" == result

    def test_parse_text_collapses_multiple_blank_lines(self):
        """Test that multiple blank lines are collapsed."""
        content = "Para1\n\n\n\n\nPara2"
        result = self.parser.parse_text(content)
        assert result == "Para1\n\nPara2"

    def test_parse_text_removes_control_characters(self):
        """Test that control characters are removed."""
        content = "Hello\x00World\x1fTest"
        result = self.parser.parse_text(content)
        assert result == "HelloWorldTest"

    def test_parse_text_empty_input(self):
        """Test empty input handling."""
        assert self.parser.parse_text("") == ""
        assert self.parser.parse_text(None) == ""

    def test_extract_policy_number_standard_format(self):
        """Test extraction of standard policy number format."""
        text = "Policy Number: AUTO-123456"
        result = self.parser.extract_policy_number(text)
        assert result == "AUTO-123456"

    def test_extract_policy_number_numeric_only(self):
        """Test extraction of numeric-only policy number."""
        text = "Policy #: 12345678"
        result = self.parser.extract_policy_number(text)
        assert result == "12345678"

    def test_extract_policy_number_not_found(self):
        """Test when no policy number is found."""
        text = "This document contains no policy information."
        result = self.parser.extract_policy_number(text)
        assert result is None


class TestDecisionEngine:
    """Tests for DecisionEngine service."""

    @pytest.fixture
    def mock_llm_service(self):
        """Create a mock LLM service."""
        mock = MagicMock()
        mock.analyze_fnol = AsyncMock(
            return_value={
                "needs_review": False,
                "confidence": 0.92,
                "reasoning": "Simple claim with clear liability",
                "risk_factors": [],
                "extracted_data": {
                    "incident_date": "2026-01-15",
                    "incident_type": "collision",
                    "estimated_amount": 3500.0,
                    "parties_involved": 2,
                },
            }
        )
        return mock

    @pytest.fixture
    def engine(self, mock_llm_service):
        """Create a decision engine with mock LLM."""
        return DecisionEngine(
            llm_service=mock_llm_service,
            high_value_threshold=10000.0,
            confidence_threshold=0.85,
        )

    @pytest.mark.asyncio
    async def test_analyze_simple_claim(self, engine, mock_llm_service):
        """Test analysis of a simple, clear claim."""
        result = await engine.analyze(
            fnol_content="Simple fender bender, other driver at fault.",
            policy_info={"policy_number": "TEST-001"},
        )

        assert result.needs_review is False
        assert result.confidence == 0.92
        mock_llm_service.analyze_fnol.assert_called_once()

    @pytest.mark.asyncio
    async def test_analyze_flags_no_policy_info(self, engine, mock_llm_service):
        """Test that missing policy info triggers review."""
        result = await engine.analyze(
            fnol_content="Some FNOL content",
            policy_info=None,
        )

        assert result.needs_review is True
        assert "no_policy_info" in result.risk_factors

    @pytest.mark.asyncio
    async def test_analyze_flags_low_confidence(self, mock_llm_service):
        """Test that low confidence triggers review."""
        mock_llm_service.analyze_fnol = AsyncMock(
            return_value={
                "needs_review": False,
                "confidence": 0.60,  # Below threshold
                "reasoning": "Unclear situation",
                "risk_factors": [],
                "extracted_data": {},
            }
        )
        engine = DecisionEngine(
            llm_service=mock_llm_service,
            confidence_threshold=0.85,
        )

        result = await engine.analyze(
            fnol_content="Ambiguous claim",
            policy_info={"policy_number": "TEST-001"},
        )

        assert result.needs_review is True
        assert "low_confidence" in result.risk_factors

    @pytest.mark.asyncio
    async def test_analyze_flags_high_value_claim(self, mock_llm_service):
        """Test that high-value claims trigger review."""
        mock_llm_service.analyze_fnol = AsyncMock(
            return_value={
                "needs_review": False,
                "confidence": 0.95,
                "reasoning": "Clear liability",
                "risk_factors": [],
                "extracted_data": {
                    "estimated_amount": 50000.0,  # High value
                },
            }
        )
        engine = DecisionEngine(
            llm_service=mock_llm_service,
            high_value_threshold=10000.0,
        )

        result = await engine.analyze(
            fnol_content="Total loss claim",
            policy_info={"policy_number": "TEST-001"},
        )

        assert result.needs_review is True
        assert "high_value_claim" in result.risk_factors

    @pytest.mark.asyncio
    async def test_analyze_flags_multiple_parties(self, mock_llm_service):
        """Test that multiple parties trigger review."""
        mock_llm_service.analyze_fnol = AsyncMock(
            return_value={
                "needs_review": False,
                "confidence": 0.90,
                "reasoning": "Multi-car pileup",
                "risk_factors": [],
                "extracted_data": {
                    "parties_involved": 4,
                },
            }
        )
        engine = DecisionEngine(llm_service=mock_llm_service)

        result = await engine.analyze(
            fnol_content="Multi-car accident",
            policy_info={"policy_number": "TEST-001"},
        )

        assert result.needs_review is True
        assert "multiple_parties" in result.risk_factors
