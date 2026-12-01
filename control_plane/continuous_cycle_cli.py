"""One-shot scheduler entry point for the autonomous engineering cycle.

A host scheduler invokes this module once per interval. It deliberately does not
create a daemon, schedule jobs, provision resources, or execute external actions.
"""

from __future__ import annotations

import json
import os
import sys
from dataclasses import asdict

from control_plane.continuous_cycle import ContinuousCycleRunner
from control_plane.postgres_decisions import PostgresDecisionLedger
from control_plane.postgres_event_normalizer import PostgresExternalEventNormalizer
from control_plane.postgres_observations import PostgresEngineeringObservationSource


def main() -> int:
    auth_mode = os.environ.get("NEXORA_DECISION_AUTH_MODE", "").strip().lower()
    if auth_mode not in {"entra", "password"}:
        print('{"status":"blocked","reason":"decision_database_auth_mode_not_configured"}')
        return 2
    if auth_mode == "password" and not os.environ.get(
        "NEXORA_DECISION_DATABASE_URL", ""
    ).strip():
        print('{"status":"blocked","reason":"decision_database_not_configured"}')
        return 2

    try:
        limit_text = os.environ.get("NEXORA_CYCLE_MAX_OBSERVATIONS", "100")
        limit = int(limit_text)
        if not 1 <= limit <= 100:
            raise ValueError("cycle_limit_out_of_range")
    except ValueError:
        print('{"status":"blocked","reason":"cycle_limit_invalid"}')
        return 2

    trigger = os.environ.get("NEXORA_CYCLE_TRIGGER_SOURCE", "interval")
    try:
        from integrations.shared.postgres_connection import connect_decision_database

        connection = connect_decision_database()
        with connection:
            source = PostgresEngineeringObservationSource(connection)
            ledger = PostgresDecisionLedger(connection)
            normalized_receipts = PostgresExternalEventNormalizer(
                connection
            ).process_pending(limit=limit)
            result = ContinuousCycleRunner(
                source=source,
                ledger=ledger,
                max_observations=limit,
            ).run_once(trigger_source=trigger)
            payload = asdict(result)
            payload["failures"] = list(result.failures)
        payload["external_receipts_normalized"] = normalized_receipts
        # Emit success only after the connection context has committed the cycle,
        # event acknowledgements, audit records and backlog changes.
        print(json.dumps(payload, sort_keys=True, separators=(",", ":")))
        return 1 if result.status in {"failed", "partial"} else 0
    except Exception as exc:
        print(
            json.dumps(
                {
                    "status": "failed",
                    "reason": type(exc).__name__,
                },
                sort_keys=True,
                separators=(",", ":"),
            )
        )
        return 1


if __name__ == "__main__":
    sys.exit(main())
