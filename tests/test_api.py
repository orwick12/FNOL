"""API endpoint tests."""

from unittest.mock import patch, AsyncMock, MagicMock

import pytest


class TestHealthEndpoint:
    """Tests for the health check endpoint."""

    def test_health_check_returns_status(self, client):
        """Test that health check returns expected fields."""
        response = client.get("/api/v1/health")
        assert response.status_code == 200
        data = response.json()
        assert "status" in data
        assert "database" in data
        assert "llm_service" in data
        assert "version" in data


class TestRootEndpoint:
    """Tests for the root endpoint."""

    def test_root_returns_api_info(self, client):
        """Test that root endpoint returns API information."""
        response = client.get("/")
        assert response.status_code == 200
        data = response.json()
        assert data["name"] == "FNOL Processing API"
        assert "version" in data
        assert "docs" in data


class TestPolicyEndpoint:
    """Tests for the policy lookup endpoint."""

    def test_get_policy_found(self, client, mock_db_session, sample_policy):
        """Test successful policy lookup."""
        # Setup mock query chain
        mock_query = MagicMock()
        mock_filter = MagicMock()
        mock_filter.first.return_value = sample_policy
        mock_query.filter.return_value = mock_filter
        mock_db_session.query.return_value = mock_query

        response = client.get(f"/api/v1/policies/{sample_policy.policy_number}")
        assert response.status_code == 200
        data = response.json()
        assert data["policy_number"] == sample_policy.policy_number
        assert data["holder_name"] == sample_policy.holder_name
        assert data["coverage_type"] == "auto"

    def test_get_policy_not_found(self, client, mock_db_session):
        """Test policy lookup with non-existent policy."""
        # Setup mock query chain to return None
        mock_query = MagicMock()
        mock_filter = MagicMock()
        mock_filter.first.return_value = None
        mock_query.filter.return_value = mock_filter
        mock_db_session.query.return_value = mock_query

        response = client.get("/api/v1/policies/NONEXISTENT-123")
        assert response.status_code == 404
        data = response.json()
        assert "detail" in data


class TestFNOLAnalyzeEndpoint:
    """Tests for the FNOL analysis endpoint."""

    @patch("app.api.routes.save_fnol_record")
    @patch("app.api.routes.get_decision_engine")
    def test_analyze_fnol_text_success(
        self, mock_get_engine, mock_save_record, client, mock_db_session, sample_fnol_text, sample_policy
    ):
        """Test successful FNOL text analysis."""
        # Setup mock query chain for policy lookup
        mock_query = MagicMock()
        mock_filter = MagicMock()
        mock_filter.first.return_value = sample_policy
        mock_query.filter.return_value = mock_filter
        mock_db_session.query.return_value = mock_query

        # Setup mock engine
        mock_engine = AsyncMock()
        mock_engine.analyze = AsyncMock(
            return_value=MagicMock(
                needs_review=False,
                confidence=0.92,
                reasoning="Simple claim with clear liability",
                risk_factors=[],
                extracted_data=MagicMock(
                    incident_date="2026-01-15",
                    incident_type="collision",
                    estimated_amount=3500.0,
                    parties_involved=2,
                ),
                usage=None,
            )
        )
        mock_get_engine.return_value = mock_engine

        # Mock save_fnol_record to avoid ARRAY type issues
        mock_save_record.return_value = MagicMock(id=1)

        response = client.post(
            "/api/v1/fnol/analyze",
            json={
                "content": sample_fnol_text,
                "policy_number": sample_policy.policy_number,
            },
        )

        assert response.status_code == 200
        data = response.json()
        assert data["success"] is True
        assert data["policy_found"] is True
        assert "processing_time_ms" in data

    def test_analyze_fnol_empty_content(self, client):
        """Test FNOL analysis with empty content."""
        response = client.post(
            "/api/v1/fnol/analyze",
            json={"content": "   ", "policy_number": None},
        )
        assert response.status_code == 400

    @patch("app.api.routes.save_fnol_record")
    @patch("app.api.routes.get_decision_engine")
    def test_analyze_fnol_without_policy(
        self, mock_get_engine, mock_save_record, client, mock_db_session
    ):
        """Test FNOL analysis without policy number in request or document."""
        # Use content without a policy number so extraction returns None
        fnol_without_policy = """
        FIRST NOTICE OF LOSS

        Date of Loss: January 15, 2026

        Insured: Anonymous User

        Description: Minor fender bender in parking lot.
        Estimated Repair Cost: $1,500
        """

        # Setup mock query chain to return None (policy not found)
        mock_query = MagicMock()
        mock_filter = MagicMock()
        mock_filter.first.return_value = None
        mock_query.filter.return_value = mock_filter
        mock_db_session.query.return_value = mock_query

        # Setup mock engine
        mock_engine = AsyncMock()
        mock_engine.analyze = AsyncMock(
            return_value=MagicMock(
                needs_review=True,
                confidence=0.75,
                reasoning="No policy info available",
                risk_factors=["no_policy_info"],
                extracted_data=MagicMock(),
                usage=None,
            )
        )
        mock_get_engine.return_value = mock_engine

        # Mock save_fnol_record to avoid ARRAY type issues
        mock_save_record.return_value = MagicMock(id=1)

        response = client.post(
            "/api/v1/fnol/analyze",
            json={"content": fnol_without_policy},
        )

        assert response.status_code == 200
        data = response.json()
        assert data["success"] is True
        assert data["policy_found"] is False
