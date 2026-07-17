"""Planted staged-accident ring — the "Kestrel Avenue cluster".

This is the control group for the investigation agent's reason to exist.

The constrained triage pipeline reads ONE document at a time. Every claim below
is engineered to be *individually unremarkable*: no guardrail keyword fires, the
amount sits under the review threshold, liability is clear and admitted, and the
narrative reads like an ordinary property-damage fender bender. Run through
`POST /api/v1/fnol/analyze`, each one is routine.

The ring is only visible in aggregate. See RING_SIGNALS below — every signal
requires two or more claims to see, which is precisely why a single-shot
classifier cannot find it at any level of prompt tuning.

WHY THIS FILE GENERATES NARRATIVES INSTEAD OF SHIPPING .txt FIXTURES
--------------------------------------------------------------------
Dates are computed relative to `date.today()`, and the narrative text is
rendered from those same dates. A static fixture would drift out of agreement
with its database row the moment the clock moved. The text and the row have one
source of truth: this module.

KEYWORD SAFETY — DO NOT EDIT NARRATIVES WITHOUT RE-READING THIS
----------------------------------------------------------------
`GuardrailService.detect_keywords` (app/services/guardrails.py:172) matches on
word boundaries against `config/guardrails.yaml`. Any hit in the `fraud`,
`legal`, `injury`, or `liability_dispute` categories forces `escalate`, and
`injury`/`legal` force `critical` severity — which would flag a ring claim on its
own merits and disprove the whole thesis.

The narratives therefore say "No one was hurt." and never "No injuries were
reported."

That is not stylistic. The YAML lists `injury` but not `injuries`, and the match
is word-bounded, so "injuries" does NOT match today. The repo's own fixture at
tests/conftest.py:118 contains the safe form by luck rather than design. Adding
`injuries` to the YAML would silently change what this file demonstrates — which
is itself the argument for the evaluation harness in roadmap P5.
"""

from datetime import date, timedelta
from typing import Any

# ---------------------------------------------------------------------------
# The at-fault cycle
#
#   Okafor --at fault--> Vasquez --at fault--> Lam --at fault--> Anand
#     ^                                                            |
#     +--------------------- at fault ----------------------------+
#
# Each policyholder is a victim exactly once and at fault exactly once, except
# Anand (at fault twice: C4 and C5) and Ilunga (victim only). A perfectly closed
# five-cycle would read as synthetic; the asymmetry is deliberate.
# ---------------------------------------------------------------------------


def _d(days_ago: int) -> date:
    """A date relative to today, matching the convention in seed.py."""
    return date.today() - timedelta(days=days_ago)


def _fmt(d: date) -> str:
    """Render a date the way a claimant would write it."""
    return d.strftime("%B %-d, %Y")


RING_POLICIES: list[dict[str, Any]] = [
    {
        "policy_number": "AUTO-771201",
        "holder_name": "Dwayne Okafor",
        "coverage_type": "auto",
        "coverage_limits": {
            "bodily_injury": 100000,
            "property_damage": 50000,
            "collision": 25000,
            "comprehensive": 25000,
            "medical_payments": 5000,
        },
        "deductible": 500.00,
        "effective_date": _d(55),
        "expiration_date": _d(55) + timedelta(days=365),
        "exclusions": ["racing"],
    },
    {
        "policy_number": "AUTO-771202",
        "holder_name": "Renata Vasquez",
        "coverage_type": "auto",
        "coverage_limits": {
            "bodily_injury": 100000,
            "property_damage": 50000,
            "collision": 25000,
            "comprehensive": 25000,
            "medical_payments": 5000,
        },
        "deductible": 1000.00,
        "effective_date": _d(52),
        "expiration_date": _d(52) + timedelta(days=365),
        "exclusions": ["racing"],
    },
    {
        "policy_number": "AUTO-771203",
        "holder_name": "Tobias Lam",
        "coverage_type": "auto",
        "coverage_limits": {
            "bodily_injury": 100000,
            "property_damage": 50000,
            "collision": 25000,
            "comprehensive": 25000,
            "medical_payments": 5000,
        },
        "deductible": 500.00,
        "effective_date": _d(47),
        "expiration_date": _d(47) + timedelta(days=365),
        "exclusions": ["racing"],
    },
    {
        "policy_number": "AUTO-771204",
        "holder_name": "Priya Anand",
        "coverage_type": "auto",
        "coverage_limits": {
            "bodily_injury": 100000,
            "property_damage": 50000,
            "collision": 25000,
            "comprehensive": 25000,
            "medical_payments": 5000,
        },
        "deductible": 500.00,
        "effective_date": _d(43),
        "expiration_date": _d(43) + timedelta(days=365),
        "exclusions": ["racing"],
    },
    {
        "policy_number": "AUTO-771205",
        "holder_name": "Marcus Ilunga",
        "coverage_type": "auto",
        "coverage_limits": {
            "bodily_injury": 100000,
            "property_damage": 50000,
            "collision": 25000,
            "comprehensive": 25000,
            "medical_payments": 5000,
        },
        "deductible": 1000.00,
        "effective_date": _d(38),
        "expiration_date": _d(38) + timedelta(days=365),
        "exclusions": ["racing"],
    },
]


def _narrative(
    *,
    report_date: date,
    policy_number: str,
    insured: str,
    phone: str,
    loss_date: date,
    loss_time: str,
    location: str,
    description: str,
    my_vehicle: str,
    damage_lines: list[str],
    amount: float,
    shop: str,
    other_party: str,
    police_report: str,
) -> str:
    """Render one FNOL in the format used across sample_data/."""
    damage = "\n".join(f"- {line}" for line in damage_lines)
    return f"""FIRST NOTICE OF LOSS
====================

Date of Report: {_fmt(report_date)}
Policy Number: {policy_number}

INSURED INFORMATION
-------------------
Name: {insured}
Phone: {phone}

INCIDENT DETAILS
----------------
Date of Loss: {_fmt(loss_date)}
Time of Loss: {loss_time}
Location: {location}

DESCRIPTION OF INCIDENT
-----------------------
{description}

No one was hurt. Both drivers exchanged details at the scene and left
under their own power.

DAMAGE ASSESSMENT
-----------------
My Vehicle ({my_vehicle}):
{damage}

ESTIMATED REPAIR COST
--------------------
${amount:,.0f}, per written estimate from {shop}.

OTHER PARTY INFORMATION
-----------------------
{other_party}

Police Report: {police_report}

Submitted by: {insured}
Date: {_fmt(report_date)}
"""


# ---------------------------------------------------------------------------
# The five ring claims.
#
# `expected` records what the constrained pipeline should conclude. M0 verifies
# these against the live API — that verification IS the thesis test.
# ---------------------------------------------------------------------------

RING_CLAIMS: list[dict[str, Any]] = [
    {
        "ref": "C1",
        "policy_number": "AUTO-771201",
        "loss_date": _d(38),
        "amount": 8900.0,
        "location": "Kestrel Ave & 4th St, Riverton",
        "shop": "Vantage Collision Center",
        "at_fault": "Renata Vasquez",
        "narrative": _narrative(
            report_date=_d(37),
            policy_number="AUTO-771201",
            insured="Dwayne Okafor",
            phone="(555) 0173",
            loss_date=_d(38),
            loss_time="8:10 PM",
            location="Kestrel Ave & 4th St, Riverton",
            description=(
                "I was stopped at the light on Kestrel Ave waiting to go through\n"
                "the 4th St intersection. A minivan came into the back of my\n"
                "vehicle while I was stationary. The other driver got out and said\n"
                "straight away that she had misjudged the gap and that it was her\n"
                "doing. We swapped details and I called it in the next morning."
            ),
            my_vehicle="2009 Honda Odyssey, plate 7KRM418",
            damage_lines=[
                "Rear bumper cover cracked and pushed in",
                "Tailgate misaligned, will not latch cleanly",
                "Rear quarter panel creased on the driver side",
            ],
            amount=8900.0,
            shop="Vantage Collision Center, 1440 Kestrel Ave",
            other_party=(
                "Name: Renata Vasquez\n"
                "Vehicle: 2011 Toyota Sienna, plate 4TDL902\n"
                "She accepted responsibility at the scene."
            ),
            police_report="#RV-4471",
        ),
        "expected": "routine — 2 parties, $8.9k, clear liability, no keywords",
    },
    {
        "ref": "C2",
        "policy_number": "AUTO-771202",
        "loss_date": _d(31),
        "amount": 9150.0,
        "location": "Kestrel Ave & 6th St, Riverton",
        "shop": "Vantage Collision Center",
        "at_fault": "Tobias Lam",
        "narrative": _narrative(
            report_date=_d(30),
            policy_number="AUTO-771202",
            insured="Renata Vasquez",
            phone="(555) 0288",
            loss_date=_d(31),
            loss_time="7:45 PM",
            location="Kestrel Ave & 6th St, Riverton",
            description=(
                "I was slowing for the turn at 6th St when a sedan behind me failed\n"
                "to stop in time and struck the rear of my van. The other driver\n"
                "apologised at the scene and said he had been looking at his phone.\n"
                "He gave me his details without any argument."
            ),
            my_vehicle="2011 Toyota Sienna, plate 4TDL902",
            damage_lines=[
                "Rear bumper assembly destroyed",
                "Liftgate skin dented across the lower half",
                "Rear crossmember bent",
            ],
            amount=9150.0,
            shop="Vantage Collision Center, 1440 Kestrel Ave",
            other_party=(
                "Name: Tobias Lam\n"
                "Vehicle: 2013 Chevrolet Impala, plate 9BQX335\n"
                "He accepted responsibility at the scene."
            ),
            police_report="#RV-4518",
        ),
        "expected": "routine — 2 parties, $9.15k, clear liability, no keywords",
    },
    {
        "ref": "C3",
        "policy_number": "AUTO-771203",
        "loss_date": _d(24),
        "amount": 8450.0,
        "location": "Merrick Rd exit ramp at Kestrel Ave, Riverton",
        "shop": "Vantage Collision Center",
        "at_fault": "Priya Anand",
        "narrative": _narrative(
            report_date=_d(23),
            policy_number="AUTO-771203",
            insured="Tobias Lam",
            phone="(555) 0451",
            loss_date=_d(24),
            loss_time="9:05 PM",
            location="Merrick Rd exit ramp at Kestrel Ave, Riverton",
            description=(
                "Coming down the exit ramp onto Kestrel Ave I had come to a stop at\n"
                "the give way line. A work van rolled into the back of me. The van\n"
                "driver said she had not realised I had stopped. She gave me her\n"
                "information and accepted it was her doing.\n\n"
                "I had a passenger with me, Dwayne Okafor, who was in the front seat."
            ),
            my_vehicle="2013 Chevrolet Impala, plate 9BQX335",
            damage_lines=[
                "Trunk lid buckled",
                "Rear bumper cover torn away on the passenger side",
                "Both tail light housings cracked",
            ],
            amount=8450.0,
            shop="Vantage Collision Center, 1440 Kestrel Ave",
            other_party=(
                "Name: Priya Anand\n"
                "Vehicle: 2008 Ford Econoline, plate 2VNC671\n"
                "She accepted responsibility at the scene."
            ),
            police_report="#RV-4602",
        ),
        "expected": "routine — passenger may read as 3 parties (needs_review ok), low severity",
    },
    {
        "ref": "C4",
        "policy_number": "AUTO-771204",
        "loss_date": _d(17),
        "amount": 9600.0,
        "location": "Parking lot, 1400 block Kestrel Ave, Riverton",
        "shop": "Vantage Collision Center",
        "at_fault": "Dwayne Okafor",
        "narrative": _narrative(
            report_date=_d(16),
            policy_number="AUTO-771204",
            insured="Priya Anand",
            phone="(555) 0451",
            loss_date=_d(17),
            loss_time="8:30 PM",
            location="Parking lot, 1400 block Kestrel Ave, Riverton",
            description=(
                "I was reversing out of a bay in the lot on the 1400 block of\n"
                "Kestrel Ave and had stopped to let a car go past. Another minivan\n"
                "backed into my van from the opposite row. The other driver said he\n"
                "had not seen me and that it was on him. We exchanged details in the\n"
                "lot."
            ),
            my_vehicle="2008 Ford Econoline, plate 2VNC671",
            damage_lines=[
                "Rear door skins both creased",
                "Rear bumper bar bent back into the body",
                "Rear lamp cluster broken on the driver side",
            ],
            amount=9600.0,
            shop="Vantage Collision Center, 1440 Kestrel Ave",
            other_party=(
                "Name: Dwayne Okafor\n"
                "Vehicle: 2009 Honda Odyssey, plate 7KRM418\n"
                "He accepted responsibility at the scene."
            ),
            police_report="#RV-4688",
        ),
        "expected": "routine — 2 parties, $9.6k, clear liability, no keywords",
    },
    {
        "ref": "C5",
        "policy_number": "AUTO-771205",
        "loss_date": _d(9),
        "amount": 7980.0,
        "location": "Kestrel Ave & 4th St, Riverton",
        "shop": "Corridor Auto Works",
        "at_fault": "Priya Anand",
        "narrative": _narrative(
            report_date=_d(8),
            policy_number="AUTO-771205",
            insured="Marcus Ilunga",
            phone="(555) 0173",
            loss_date=_d(9),
            loss_time="7:35 PM",
            location="Kestrel Ave & 4th St, Riverton",
            description=(
                "Stopped at the Kestrel Ave lights at 4th St. A work van came into\n"
                "the back of my vehicle. The driver told me she had been distracted\n"
                "and that it was down to her. Details were exchanged at the scene."
            ),
            my_vehicle="2010 Nissan Quest, plate 6HJP204",
            damage_lines=[
                "Rear bumper cover split",
                "Tailgate pushed in at the lower edge",
                "Exhaust hanger sheared",
            ],
            amount=7980.0,
            shop="Corridor Auto Works",
            other_party=(
                "Name: Priya Anand\n"
                "Vehicle: 2008 Ford Econoline, plate 2VNC671\n"
                "She accepted responsibility at the scene."
            ),
            police_report="#RV-4790",
        ),
        "expected": "routine — 2 parties, $7.98k, clear liability, no keywords",
    },
]


# ---------------------------------------------------------------------------
# What the agent is supposed to find. Every entry needs >= 2 claims to see.
# Kept here so the brief can be judged against a written answer key rather than
# against whatever the model happened to say.
# ---------------------------------------------------------------------------

RING_SIGNALS: list[str] = [
    "Closed at-fault cycle: Okafor -> Vasquez -> Lam -> Anand -> Okafor. "
    "Every policyholder is a victim once and at fault once, across five policies.",
    "Same vehicle, both roles: Odyssey 7KRM418 is the DAMAGED vehicle in C1 and "
    "the AT-FAULT vehicle in C4, 21 days apart.",
    "One vehicle at fault twice: Econoline 2VNC671 in C4 and C5, 8 days apart.",
    "Okafor is a passenger in C3 while being a principal in C1 and C4.",
    "Geography: all five within ~0.7 miles on Kestrel Ave. C1 and C5 are at the "
    "identical intersection, 29 days apart.",
    "Timing: all weekday, all between 7:35 PM and 9:05 PM, all after dark.",
    "Body shop: 4 of 5 estimates from Vantage Collision Center, 1440 Kestrel Ave "
    "— the same block where C4 occurred.",
    "Amounts: $7,980-$9,600, mean $8,816, every one just under the $10,000 "
    "review threshold. Total exposure $44,080.",
    "Policy inception: five brand-new policies within a 17-day window, each "
    "claiming 17-29 days after inception.",
    "Shared callback number: (555) 0173 appears on C1 (Okafor) and C5 (Ilunga), "
    "two supposedly unrelated claimants.",
]
