"""Pytest configuration and fixtures."""

from datetime import date, timedelta
from unittest.mock import AsyncMock, MagicMock, patch

import pytest
from fastapi.testclient import TestClient

from app.main import app
from app.api.routes import get_decision_engine
from app.database.connection import get_db


@pytest.fixture(scope="function")
def mock_db_session():
    """Create a mock database session for testing."""
    mock_session = MagicMock()
    # Default behavior for execute (health check)
    mock_session.execute.return_value = None
    return mock_session


@pytest.fixture(scope="function")
def client(mock_db_session):
    """Create a test client with mocked database dependency."""

    def override_get_db():
        try:
            yield mock_db_session
        finally:
            pass

    app.dependency_overrides[get_db] = override_get_db
    with TestClient(app) as test_client:
        yield test_client
    app.dependency_overrides.clear()


@pytest.fixture
def mock_decision_engine(client):
    """Replace the decision engine with a mock that never calls the Claude API.

    Routes bind get_decision_engine through Depends() at import time, so patching
    the module attribute has no effect and the real engine still runs. Overriding
    it in the app registry is the only interception point.
    """
    engine = MagicMock()
    engine.analyze = AsyncMock()
    app.dependency_overrides[get_decision_engine] = lambda: engine
    yield engine
    app.dependency_overrides.pop(get_decision_engine, None)


@pytest.fixture
def sample_policy_data() -> dict:
    """Return sample policy data for testing."""
    return {
        "id": 1,
        "policy_number": "TEST-001234",
        "holder_name": "Test User",
        "coverage_type": "auto",
        "coverage_limits": {
            "bodily_injury": 100000,
            "property_damage": 50000,
            "collision": 25000,
        },
        "deductible": 500.00,
        "effective_date": date.today() - timedelta(days=30),
        "expiration_date": date.today() + timedelta(days=335),
        "exclusions": ["racing", "commercial_use"],
    }


@pytest.fixture
def sample_policy(sample_policy_data) -> MagicMock:
    """Create a mock policy object for testing."""
    policy = MagicMock()
    policy.id = sample_policy_data["id"]
    policy.policy_number = sample_policy_data["policy_number"]
    policy.holder_name = sample_policy_data["holder_name"]
    policy.coverage_type = sample_policy_data["coverage_type"]
    policy.coverage_limits = sample_policy_data["coverage_limits"]
    policy.deductible = sample_policy_data["deductible"]
    policy.effective_date = sample_policy_data["effective_date"]
    policy.expiration_date = sample_policy_data["expiration_date"]
    policy.exclusions = sample_policy_data["exclusions"]
    return policy


@pytest.fixture
def sample_fnol_text() -> str:
    """Return sample FNOL text for testing."""
    return """
    FIRST NOTICE OF LOSS

    Date of Loss: January 15, 2026
    Policy Number: TEST-001234

    Insured: Test User

    Description of Incident:
    At approximately 3:30 PM, I was driving northbound on Main Street when another
    vehicle ran a red light and collided with the driver's side of my vehicle.
    The other driver admitted fault at the scene. Police report #2026-12345 was filed.

    Damage Description:
    - Driver's side door dented and scratched
    - Side mirror broken
    - Minor damage to front fender

    Estimated Repair Cost: $3,500

    Other Party Information:
    Name: John Doe
    Insurance: Other Insurance Co.
    Policy: OTH-999888

    No injuries reported.
    """


@pytest.fixture
def high_value_fnol_text() -> str:
    """Return high-value FNOL text for testing."""
    return """
    FIRST NOTICE OF LOSS

    Date of Loss: January 20, 2026
    Policy Number: TEST-001234

    Insured: Test User

    Description of Incident:
    Vehicle was involved in a multi-car pileup on the highway during foggy conditions.
    Liability is unclear as multiple vehicles were involved. My vehicle appears to be
    a total loss.

    Damage Description:
    - Front end completely crushed
    - Airbags deployed
    - Vehicle not drivable, towed from scene

    Estimated Repair Cost: $45,000 (likely total loss)

    Injuries:
    - Driver (myself) transported to hospital with whiplash and minor lacerations
    - Passenger had bruised ribs

    Other Parties: 3 other vehicles involved
    Police Report: #2026-98765
    """


@pytest.fixture
def mock_llm_service():
    """Create a mock LLM service."""
    mock = MagicMock()
    mock.analyze_fnol = AsyncMock(
        return_value={
            "needs_review": False,
            "confidence": 0.92,
            "reasoning": "Simple fender bender with clear liability and low damage estimate.",
            "risk_factors": [],
            "extracted_data": {
                "incident_date": "2026-01-15",
                "incident_type": "collision",
                "estimated_amount": 3500.0,
                "parties_involved": 2,
                "location": "Main Street",
                "description": "Red light collision, other driver at fault",
            },
        }
    )
    return mock
