"""Database seeding script for sample policy data."""

import logging
from datetime import date, timedelta

from sqlalchemy.orm import Session

from app.database.connection import SessionLocal, create_tables
from app.database.models import Policy

logger = logging.getLogger(__name__)

SAMPLE_POLICIES = [
    {
        "policy_number": "AUTO-001234",
        "holder_name": "John Smith",
        "coverage_type": "auto",
        "coverage_limits": {
            "bodily_injury": 100000,
            "property_damage": 50000,
            "collision": 25000,
            "comprehensive": 25000,
            "medical_payments": 5000,
        },
        "deductible": 500.00,
        "effective_date": date.today() - timedelta(days=180),
        "expiration_date": date.today() + timedelta(days=185),
        "exclusions": ["racing", "commercial_use"],
    },
    {
        "policy_number": "AUTO-005678",
        "holder_name": "Jane Doe",
        "coverage_type": "auto",
        "coverage_limits": {
            "bodily_injury": 250000,
            "property_damage": 100000,
            "collision": 50000,
            "comprehensive": 50000,
            "medical_payments": 10000,
            "uninsured_motorist": 100000,
        },
        "deductible": 1000.00,
        "effective_date": date.today() - timedelta(days=90),
        "expiration_date": date.today() + timedelta(days=275),
        "exclusions": ["racing", "rideshare_commercial"],
    },
    {
        "policy_number": "HOME-112233",
        "holder_name": "Robert Johnson",
        "coverage_type": "home",
        "coverage_limits": {
            "dwelling": 350000,
            "personal_property": 175000,
            "liability": 300000,
            "medical_payments": 5000,
            "loss_of_use": 70000,
        },
        "deductible": 2500.00,
        "effective_date": date.today() - timedelta(days=365),
        "expiration_date": date.today() + timedelta(days=30),
        "exclusions": ["flood", "earthquake", "intentional_damage"],
    },
    {
        "policy_number": "COMM-987654",
        "holder_name": "ABC Corporation",
        "coverage_type": "commercial",
        "coverage_limits": {
            "general_liability": 1000000,
            "property": 500000,
            "business_interruption": 250000,
            "workers_comp": 500000,
            "auto_fleet": 100000,
        },
        "deductible": 5000.00,
        "effective_date": date.today() - timedelta(days=60),
        "expiration_date": date.today() + timedelta(days=305),
        "exclusions": ["cyber_liability", "professional_errors", "pollution"],
    },
    {
        "policy_number": "AUTO-999111",
        "holder_name": "Sarah Williams",
        "coverage_type": "auto",
        "coverage_limits": {
            "bodily_injury": 50000,
            "property_damage": 25000,
            "collision": 15000,
        },
        "deductible": 250.00,
        "effective_date": date.today() - timedelta(days=400),
        "expiration_date": date.today() - timedelta(days=35),  # Expired policy
        "exclusions": ["racing"],
    },
]


def seed_database(db: Session) -> int:
    """
    Seed the database with sample policies.

    Args:
        db: Database session

    Returns:
        Number of policies created
    """
    created_count = 0

    for policy_data in SAMPLE_POLICIES:
        # Check if policy already exists
        existing = (
            db.query(Policy)
            .filter(Policy.policy_number == policy_data["policy_number"])
            .first()
        )

        if existing:
            logger.info(f"Policy {policy_data['policy_number']} already exists, skipping")
            continue

        policy = Policy(**policy_data)
        db.add(policy)
        created_count += 1
        logger.info(f"Created policy {policy_data['policy_number']}")

    db.commit()
    return created_count


def main():
    """Run the seed script."""
    logging.basicConfig(level=logging.INFO)

    logger.info("Creating database tables...")
    create_tables()

    logger.info("Seeding database with sample policies...")
    db = SessionLocal()
    try:
        count = seed_database(db)
        logger.info(f"Seeding complete. Created {count} new policies.")
    finally:
        db.close()


if __name__ == "__main__":
    main()
