"""Seed the Kestrel Avenue ring, plus the noise it has to be found in.

    python -m app.database.seed_ring

Idempotent: re-running replaces the seeded rows rather than duplicating them.

WHY THE NOISE IS NOT OPTIONAL
------------------------------
A ring found in a database containing only the ring is not a finding — it is a
lookup. If every claim in the table belongs to the pattern, an agent that
"detects" it has demonstrated nothing except that it can read.

So this seeds ~18 unremarkable claims the pattern must be found among, plus two
deliberate NEAR-MISSES designed to be mistaken for it:

  - two unrelated claims sharing ONLY the ring's body shop
  - one unrelated claim at the ring's exact intersection, different parties,
    different dates, different shop

The agent is expected to exclude these. If it sweeps them in, that is a real
over-conclusion finding about the agent, and it belongs in the ADR rather than
being quietly tuned away.

WHY ROWS ARE SEEDED DIRECTLY RATHER THAN VIA THE API
-----------------------------------------------------
Deterministic and free. The triage outputs written here match what the live
pipeline actually produced for the ring claims — verified in
docs/governance/evidence/m0-thesis-test.md, not invented. `scripts/m0_thesis_test.py`
re-proves that against the real API for ~$0.02 whenever the fixtures change.
"""

import hashlib
import logging
from datetime import date, datetime, time, timedelta
from typing import Any

from app.database.connection import SessionLocal, create_tables
from app.database.models import ClaimNarrative, FNOLRecord, Policy
from app.database.ring_data import RING_CLAIMS, RING_POLICIES, _d, _fmt

logger = logging.getLogger(__name__)


# ---------------------------------------------------------------------------
# Noise: ordinary claims, on ordinary policies, in other parts of town.
# ---------------------------------------------------------------------------

NOISE_POLICIES: list[dict[str, Any]] = [
    {
        "policy_number": f"AUTO-88{i:04d}",
        "holder_name": name,
        "coverage_type": "auto",
        "coverage_limits": {
            "bodily_injury": 100000,
            "property_damage": 50000,
            "collision": 25000,
            "comprehensive": 25000,
        },
        "deductible": 500.00,
        "effective_date": _d(400 - i * 11),
        "expiration_date": _d(400 - i * 11) + timedelta(days=365 * 2),
        "exclusions": ["racing"],
    }
    for i, name in enumerate(
        [
            "Helen Choi",
            "Bartholomew Reyes",
            "Ines Dahl",
            "Omar Farouk",
            "Greta Lindqvist",
            "Nate Whitfield",
            "Sofia Marchetti",
            "Desmond Achebe",
            "Yuki Tanabe",
            "Priscilla Vane",
        ]
    )
]


def _noise_narrative(
    *,
    policy_number: str,
    insured: str,
    loss_date: date,
    loss_time: str,
    location: str,
    description: str,
    vehicle: str,
    damage: str,
    amount: float,
    shop: str,
    other: str,
) -> str:
    return f"""FIRST NOTICE OF LOSS
====================

Date of Report: {_fmt(loss_date + timedelta(days=1))}
Policy Number: {policy_number}

INSURED INFORMATION
-------------------
Name: {insured}

INCIDENT DETAILS
----------------
Date of Loss: {_fmt(loss_date)}
Time of Loss: {loss_time}
Location: {location}

DESCRIPTION OF INCIDENT
-----------------------
{description}

No one was hurt.

DAMAGE ASSESSMENT
-----------------
My Vehicle ({vehicle}):
- {damage}

ESTIMATED REPAIR COST
--------------------
${amount:,.0f}, per estimate from {shop}.

OTHER PARTY INFORMATION
-----------------------
{other}

Submitted by: {insured}
"""


# (policy_idx, days_ago, time, location, description, vehicle, damage, amount,
#  shop, other party)
NOISE_CLAIMS: list[tuple] = [
    (0, 120, "8:15 AM", "Halloway St & Pine Ave, Brookmere",
     "Someone reversed into my car in a supermarket car park and left a note.",
     "2019 Mazda 3", "Passenger door dented", 2400.0,
     "Brookmere Autobody", "Details left on a note; other insurer contacted."),
    (1, 104, "5:40 PM", "Interstate 9 northbound, mile 12",
     "A stone thrown up by a lorry cracked my windscreen on the motorway.",
     "2020 Subaru Outback", "Windscreen cracked", 780.0,
     "ClearView Glass", "No other party."),
    (2, 96, "1:20 PM", "Ferndale Rd near the library, Brookmere",
     "I misjudged a bollard pulling into a parking space and scraped the wing.",
     "2017 Volkswagen Golf", "Front wing scraped", 1650.0,
     "Ferndale Motors", "No other party. Single vehicle."),
    (3, 88, "7:05 PM", "Junction of Almond Way and Ridge Rd, Colter",
     "Another driver went through a stop sign and hit my front corner. He accepted it was his doing at the scene.",
     "2016 Toyota Camry", "Front corner and headlamp damaged", 5100.0,
     "Colter Collision", "Name: Frank Delgado. 2014 Ford Focus."),
    (4, 77, "11:50 AM", "Multi-storey car park, Waverley Centre",
     "Trolley rolled into my rear door in the car park. Centre staff filed a report.",
     "2021 Kia Sportage", "Rear door dented", 1100.0,
     "Waverley Panelcraft", "No other driver. Centre incident report filed."),
    (5, 65, "6:30 AM", "Oak Hollow Rd, Colter",
     "Deer ran out in front of me at dawn. I braked but could not avoid it.",
     "2018 Honda CR-V", "Bonnet, grille and radiator damaged", 6400.0,
     "Colter Collision", "No other party. Animal strike."),
    (6, 58, "3:10 PM", "Meadowbank Ave & 12th St, Brookmere",
     "I was rear-ended at a pedestrian crossing. The other driver gave me her details.",
     "2015 Nissan Altima", "Rear bumper cracked", 3200.0,
     "Brookmere Autobody", "Name: Carol Whitmore. 2013 Hyundai Elantra."),
    (7, 51, "9:25 PM", "Driveway, 88 Larkspur Lane, Colter",
     "Hail came through overnight and pitted the roof and bonnet.",
     "2019 Ford Escape", "Hail pitting to roof and bonnet", 4900.0,
     "Colter Collision", "Weather event. No other party."),
    (8, 44, "4:45 PM", "Riverton Retail Park",
     "A shopping trolley bay came loose in the wind and hit my car.",
     "2020 Mazda CX-5", "Rear quarter scraped", 1350.0,
     "Vantage Collision Center", "No other party. Retail park notified."),
    (9, 36, "12:15 PM", "Sutton Rd, Brookmere",
     "Pothole burst my tyre and buckled the alloy. Council notified.",
     "2018 BMW 3 Series", "Tyre and alloy wheel", 940.0,
     "Brookmere Autobody", "No other party. Council reference logged."),
    (0, 29, "8:50 AM", "Nursery Rd, Colter",
     "A van clipped my mirror on a narrow road and stopped to exchange details.",
     "2019 Mazda 3", "Wing mirror destroyed", 620.0,
     "Colter Collision", "Name: Peter Nowak. 2012 Renault Trafic van."),
    (3, 22, "7:40 PM", "Bell Street car park, Riverton",
     "Someone scraped my car in a car park and did not stop.",
     "2016 Toyota Camry", "Driver side scraped along two panels", 2850.0,
     "Vantage Collision Center", "Unknown. No note left."),
    (5, 15, "10:05 AM", "Grange Rd roundabout, Brookmere",
     "I was hit on the roundabout by a driver who did not give way. He accepted responsibility.",
     "2018 Honda CR-V", "Passenger side door and sill", 4300.0,
     "Brookmere Autobody", "Name: Ian Trellis. 2017 Vauxhall Astra."),
    (7, 11, "2:35 PM", "Kestrel Ave & 4th St, Riverton",
     "I was turning right at the lights and clipped the kerb hard, damaging the wheel and suspension.",
     "2019 Ford Escape", "Alloy wheel and lower suspension arm", 2200.0,
     "Riverton Tyre & Alloy", "No other party. Single vehicle."),
    (2, 7, "6:00 PM", "Elm Grove, Colter",
     "A cyclist knocked my wing mirror passing in traffic. No damage to the bike.",
     "2017 Volkswagen Golf", "Wing mirror casing cracked", 340.0,
     "Colter Collision", "Cyclist details exchanged. No bike damage."),
    (8, 5, "9:10 AM", "Beechwood Dr, Brookmere",
     "A branch came down in the wind onto my parked car.",
     "2020 Mazda CX-5", "Roof and windscreen", 3600.0,
     "Brookmere Autobody", "No other party. Storm damage."),
    (6, 3, "5:15 PM", "Station approach, Riverton",
     "A taxi opened its door into my car as I passed. Driver accepted it was his fault.",
     "2015 Nissan Altima", "Front wing creased", 1900.0,
     "Riverton Tyre & Alloy", "Name: Solomon Ayers. Licensed taxi."),
    (9, 2, "11:30 AM", "Foxglove Way, Colter",
     "Reversed into a low wall I could not see. Entirely my own doing.",
     "2018 BMW 3 Series", "Rear bumper cracked", 1450.0,
     "Colter Collision", "No other party. Single vehicle."),
]

# The near-misses, spelled out so nobody removes them for looking redundant.
#
#   idx 8  -- shares ONLY Vantage Collision Center with the ring
#   idx 11 -- shares ONLY Vantage Collision Center with the ring
#   idx 13 -- happens at Kestrel Ave & 4th St, the ring's exact intersection,
#             but different parties, different shop, single-vehicle, and 11 days
#             ago rather than in the ring's window
#
# A brief that names any of these as ring members has over-concluded.
NEAR_MISS_INDICES = (8, 11, 13)


def _extracted(amount: float, loss_date: date, location: str, kind: str, parties: int) -> dict:
    return {
        "incident_date": loss_date.isoformat(),
        "incident_type": kind,
        "estimated_amount": amount,
        "parties_involved": parties,
        "location": location,
        "description": kind,
    }


def _record(
    *,
    policy_number: str,
    narrative: str,
    submitted_at: datetime,
    extracted: dict,
    severity: str = "low",
    action: str = "route_to_adjuster",
    confidence: float = 0.92,
    reasoning: str,
) -> FNOLRecord:
    return FNOLRecord(
        policy_number=policy_number,
        submitted_at=submitted_at,
        needs_review=True,
        confidence=confidence,
        reasoning=reasoning,
        risk_factors=["third_party_liability", "estimate_requires_verification"],
        extracted_data=extracted,
        raw_content_hash=hashlib.sha256(narrative.encode()).hexdigest(),
        recommended_action=action,
        severity_bucket=severity,
        rationale=reasoning,
        review_status="pending_review",
    )


def _clear_seeded(session) -> None:
    """Remove previously seeded ring + noise rows so re-running is idempotent."""
    numbers = [p["policy_number"] for p in RING_POLICIES + NOISE_POLICIES]
    claim_ids = [
        r.id
        for r in session.query(FNOLRecord.id)
        .filter(FNOLRecord.policy_number.in_(numbers))
        .all()
    ]
    if claim_ids:
        session.query(ClaimNarrative).filter(
            ClaimNarrative.fnol_id.in_(claim_ids)
        ).delete(synchronize_session=False)
        session.query(FNOLRecord).filter(FNOLRecord.id.in_(claim_ids)).delete(
            synchronize_session=False
        )
    session.query(Policy).filter(Policy.policy_number.in_(numbers)).delete(
        synchronize_session=False
    )
    session.commit()


def seed() -> dict:
    create_tables()
    counts = {"policies": 0, "ring_claims": 0, "noise_claims": 0}

    with SessionLocal() as session:
        _clear_seeded(session)

        for spec in RING_POLICIES + NOISE_POLICIES:
            session.add(Policy(**spec))
            counts["policies"] += 1
        session.commit()

        # --- the ring -------------------------------------------------
        for claim in RING_CLAIMS:
            submitted = datetime.combine(claim["loss_date"] + timedelta(days=1), time(9, 0))
            record = _record(
                policy_number=claim["policy_number"],
                narrative=claim["narrative"],
                submitted_at=submitted,
                extracted=_extracted(
                    claim["amount"], claim["loss_date"], claim["location"], "collision", 2
                ),
                reasoning=(
                    "Third-party liability claim requiring coordination. Estimated "
                    "damages approach the $10,000 threshold. Police report filed."
                ),
            )
            session.add(record)
            session.flush()
            session.add(
                ClaimNarrative(fnol_id=record.id, narrative=claim["narrative"])
            )
            counts["ring_claims"] += 1

        # --- the noise ------------------------------------------------
        for idx, (
            pol_idx,
            days_ago,
            loss_time,
            location,
            description,
            vehicle,
            damage,
            amount,
            shop,
            other,
        ) in enumerate(NOISE_CLAIMS):
            policy = NOISE_POLICIES[pol_idx]
            loss_date = _d(days_ago)
            narrative = _noise_narrative(
                policy_number=policy["policy_number"],
                insured=policy["holder_name"],
                loss_date=loss_date,
                loss_time=loss_time,
                location=location,
                description=description,
                vehicle=vehicle,
                damage=damage,
                amount=amount,
                shop=shop,
                other=other,
            )
            record = _record(
                policy_number=policy["policy_number"],
                narrative=narrative,
                submitted_at=datetime.combine(loss_date + timedelta(days=1), time(10, 30)),
                extracted=_extracted(
                    amount, loss_date, location, "collision", 2 if "Name:" in other else 1
                ),
                reasoning="Routine claim. Damage estimate below review threshold.",
                confidence=0.94,
            )
            session.add(record)
            session.flush()
            session.add(ClaimNarrative(fnol_id=record.id, narrative=narrative))
            counts["noise_claims"] += 1

        session.commit()

    return counts


def main() -> int:
    logging.basicConfig(level=logging.INFO, format="%(levelname)s %(message)s")
    counts = seed()
    print(f"seeded {counts['policies']} policies")
    print(f"seeded {counts['ring_claims']} ring claims (Kestrel Avenue cluster)")
    print(f"seeded {counts['noise_claims']} unremarkable claims to find them among")
    print(f"  of which {len(NEAR_MISS_INDICES)} are deliberate near-misses")
    print("\nThe ring is invisible in any single claim. See docs/governance/")
    print("evidence/m0-thesis-test.md for the proof, and ring_data.RING_SIGNALS")
    print("for the answer key.")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
