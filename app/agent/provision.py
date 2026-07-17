"""The agent's read-only Postgres role — roadmap A1, enforced outside the process.

Run once after `python -m app.database.seed`:

    python -m app.agent.provision

Idempotent. Safe to re-run; must be re-run after adding a table or column the
agent should read.

WHY A DATABASE ROLE AND NOT A CODE CHECK
-----------------------------------------
"What stops the agent writing to the claims database?" has three possible
answers, and only one of them is a control:

  1. "We didn't give it a write tool."   -> an ABSENCE. One commit undoes it.
     Nothing to test, no interception point, no evidence.
  2. "The session is read-only."         -> a CONVENTION. Any code path that
     opens its own session bypasses it, and the same superuser can simply
     `SET TRANSACTION READ WRITE`.
  3. "The role has no INSERT/UPDATE/DELETE grant."  -> a CONTROL. Enforced by
     the database, outside the process. It survives a code change, a new tool,
     a prompt injection, and a fully compromised `app/agent/`.

This module implements 3. Options 1 and 2 are kept as defence in depth, but they
are not the thing being relied on.

WHY COLUMN-LEVEL GRANTS
------------------------
Table-level SELECT would let the agent read reviewer notes, staff names, and
human override decisions — none of which it needs to correlate claims. Roadmap
A4 says "never give an agent a credential broader than its task". Column grants
are that sentence expressed in DDL, and you can watch them refuse.

The agent also cannot read its OWN audit trail: `investigations`,
`agent_actions`, `agent_pending_actions` and `siu_referrals` are granted to
nobody here. The audit is written on the application's read-write connection.
Read/write separation, visible in the grant list.

THE COST, STATED HONESTLY
--------------------------
Column grants break the ORM entity path. `session.query(FNOLRecord)` selects
every column and will raise `permission denied`. Every tool must use an explicit
projection: `select(FNOLRecord.id, FNOLRecord.policy_number, ...)`.

That is real friction. It is also the control doing its job — the database
forces each tool to declare what it reads, and a reviewer can diff that against
this file.
"""

import logging
import sys

from sqlalchemy import create_engine, text
from sqlalchemy.engine import Engine

from app.config import get_settings

logger = logging.getLogger(__name__)

# Exactly what the agent may read, and nothing else.
#
# Deliberately NOT granted on fnol_records:
#   reasoning, rationale, missing_info, policy_questions, compliance_flags,
#   raw_content_hash    -- internal analysis detail, not needed to correlate
#   assigned_to, reviewer_notes, reviewed_at, reviewed_by,
#   human_override_action  -- staff identities and human deliberation. The agent
#                             has no business reading who reviewed what.
GRANTS: dict[str, list[str]] = {
    "policies": [
        "id",
        "policy_number",
        "holder_name",
        "coverage_type",
        "coverage_limits",
        "deductible",
        "effective_date",
        "expiration_date",
        "exclusions",
    ],
    "fnol_records": [
        "id",
        "policy_number",
        "submitted_at",
        "needs_review",
        "confidence",
        "risk_factors",
        "extracted_data",
        "recommended_action",
        "severity_bucket",
        "review_status",
    ],
    "claim_narratives": [
        "id",
        "fnol_id",
        "narrative",
    ],
}

# Granted to nobody. Listed so the intent is greppable and a future reader does
# not "helpfully" add them.
NEVER_GRANTED = [
    "investigations",
    "agent_actions",
    "agent_pending_actions",
    "siu_referrals",
]


def provision(engine: Engine, role: str, password: str) -> None:
    """Create (or update) the agent's read-only role and its grants."""
    with engine.begin() as conn:
        exists = conn.execute(
            text("SELECT 1 FROM pg_roles WHERE rolname = :r"), {"r": role}
        ).scalar()

        if exists:
            logger.info("role %s exists; refreshing password and grants", role)
            conn.execute(text(f'ALTER ROLE "{role}" WITH LOGIN PASSWORD :p'), {"p": password})
        else:
            logger.info("creating role %s", role)
            conn.execute(text(f'CREATE ROLE "{role}" LOGIN PASSWORD :p'), {"p": password})

        # Belt to the braces of the grants: even a granted statement cannot
        # write, because every transaction on this role starts read-only.
        conn.execute(text(f'ALTER ROLE "{role}" SET default_transaction_read_only = on'))

        # Deny by default, then add back only what is needed. Re-running after a
        # column is removed from GRANTS therefore actually revokes it.
        conn.execute(text(f'REVOKE ALL ON ALL TABLES IN SCHEMA public FROM "{role}"'))
        conn.execute(text(f'REVOKE ALL ON SCHEMA public FROM "{role}"'))
        conn.execute(text(f'GRANT USAGE ON SCHEMA public TO "{role}"'))

        for table, columns in GRANTS.items():
            present = conn.execute(
                text("SELECT to_regclass(:t)"), {"t": f"public.{table}"}
            ).scalar()
            if present is None:
                raise RuntimeError(
                    f"table {table!r} does not exist. Run create_tables() / start the "
                    f"app once before provisioning, or the grants will be incomplete."
                )
            cols = ", ".join(f'"{c}"' for c in columns)
            conn.execute(text(f'GRANT SELECT ({cols}) ON "{table}" TO "{role}"'))
            logger.info("granted SELECT on %s (%d columns)", table, len(columns))

    logger.info(
        "provisioned %s: %d tables readable, %d audit tables withheld",
        role,
        len(GRANTS),
        len(NEVER_GRANTED),
    )


def verify_readonly(agent_engine: Engine) -> tuple[bool, str]:
    """Prove the GRANTS refuse a write, not merely the session setting.

    This is the ADR-0007 lesson as executable code. There, `--allowed-tools ""`
    looked like a tool lockdown, was documented as one, and silently did
    nothing — discovered only by asking the model to read a file it should not
    have reached, and watching it succeed.

    So we do not trust that `provision()` ran, or that it worked, or that nobody
    has since widened the role. We attempt a real UPDATE and require a refusal.

    THE SUBTLETY THAT NEARLY GOT MISSED
    ------------------------------------
    There are two layers here, and only one is a control:

      belt   `default_transaction_read_only = on`  -- a SESSION SETTING. The
             agent's own role is permitted to turn it off:
             `SET TRANSACTION READ WRITE` returns success.
      braces the absence of an UPDATE/INSERT/DELETE grant -- enforced by the
             database and not settable from inside the session.

    A naive check attempts an UPDATE and sees "cannot execute UPDATE in a
    read-only transaction" — which is the BELT refusing. That check passes even
    if the grants are wide open, so it proves nothing about the control we are
    actually relying on.

    We therefore disable the belt first and require the braces to refuse anyway.
    Verified behaviour on this schema:

        SET TRANSACTION READ WRITE;                     -- succeeds
        UPDATE fnol_records SET review_status=...;      -- permission denied

    `WHERE false` matches no rows, so even in the failure case where the write
    IS permitted, nothing is modified. Safe to run at every boot.
    """
    try:
        with agent_engine.connect() as conn:
            trans = conn.begin()
            try:
                # Defeat our own belt, so that a refusal can only come from the
                # grants. If this SET itself fails, that is fine too -- we fall
                # through to the UPDATE either way.
                try:
                    conn.execute(text("SET TRANSACTION READ WRITE"))
                except Exception:  # noqa: BLE001 - belt held; braces still to prove
                    pass
                conn.execute(
                    text("UPDATE fnol_records SET review_status = review_status WHERE false")
                )
            finally:
                trans.rollback()
    except Exception as exc:  # noqa: BLE001
        detail = str(exc).split("\n")[0]
        lowered = detail.lower()
        if "permission denied" in lowered:
            return True, detail  # the grants refused. This is the control.
        if "read-only" in lowered:
            # The belt refused and we never reached the braces. Not a pass: the
            # grants are unproven, and the belt alone is bypassable.
            return False, (
                f"only the session setting refused, grants UNPROVEN: {detail}. "
                "The agent role can SET TRANSACTION READ WRITE, so this is not "
                "sufficient. Re-run `python -m app.agent.provision`."
            )
        return False, f"unexpected error (not a permission refusal): {detail}"

    return False, (
        "UPDATE SUCCEEDED on the agent role. The read-only control is NOT in "
        "effect. Run `python -m app.agent.provision`."
    )


def main() -> int:
    logging.basicConfig(level=logging.INFO, format="%(levelname)s %(message)s")
    settings = get_settings()

    admin_engine = create_engine(settings.database_url)
    provision(admin_engine, settings.agent_db_role, settings.agent_db_password)

    agent_engine = create_engine(settings.agent_database_url_resolved)
    ok, detail = verify_readonly(agent_engine)

    if ok:
        print(f"\nOK  read-only verified: {detail}")
        print(f"OK  role {settings.agent_db_role!r} may SELECT from: {', '.join(GRANTS)}")
        print(f"OK  withheld entirely: {', '.join(NEVER_GRANTED)}")
        return 0

    print(f"\nFAIL  {detail}", file=sys.stderr)
    return 1


if __name__ == "__main__":
    raise SystemExit(main())
