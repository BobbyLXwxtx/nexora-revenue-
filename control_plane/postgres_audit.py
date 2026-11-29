"""PostgreSQL append-only hash-chained audit sink for controlled workflows."""
from __future__ import annotations

import hashlib
import json
from typing import Any
from uuid import UUID

GENESIS_HASH = "0" * 64
_AUDIT_LOCK_KEY = (1313165394, 1)


def _digest(body: dict[str, Any]) -> str:
    canonical = json.dumps(
        body, sort_keys=True, separators=(",", ":"), ensure_ascii=False
    )
    return hashlib.sha256(canonical.encode("utf-8")).hexdigest()


class PostgresAuditSink:
    """Serializes appends and verifies the ordered PostgreSQL audit chain.

    Database-owner/superuser separation and external immutable retention remain
    deployment prerequisites; this sink is not a defense against privileged DB owners.
    """

    def __init__(
        self,
        connection: Any,
        *,
        source_system: str = "nexora-control-plane",
        schema_version: str = "1.0",
    ) -> None:
        if not source_system or not schema_version:
            raise ValueError("audit_source_and_schema_required")
        self._connection = connection
        self._source_system = source_system
        self._schema_version = schema_version

    def append(
        self,
        *,
        event_id: str,
        event_type: str,
        actor_id: str,
        payload: dict[str, Any],
    ) -> str:
        if not all((event_id, event_type, actor_id)):
            raise ValueError("audit_identity_required")
        event_uuid = UUID(event_id)
        from psycopg.types.json import Jsonb

        with self._connection.transaction():
            with self._connection.cursor() as cursor:
                cursor.execute(
                    "SELECT pg_advisory_xact_lock(%s, %s)", _AUDIT_LOCK_KEY
                )
                cursor.execute(
                    "SELECT event_hash FROM audit_events "
                    "ORDER BY chain_position DESC LIMIT 1"
                )
                row = cursor.fetchone()
                previous_hash = row[0] if row else GENESIS_HASH
                body = {
                    "event_id": str(event_uuid),
                    "event_type": event_type,
                    "actor_id": actor_id,
                    "source_system": self._source_system,
                    "schema_version": self._schema_version,
                    "payload": payload,
                    "previous_hash": previous_hash,
                }
                event_hash = _digest(body)
                cursor.execute(
                    """
                    INSERT INTO audit_events
                        (audit_event_id, event_type, actor_id, source_system,
                         schema_version, payload, previous_hash, event_hash)
                    VALUES (%s, %s, %s, %s, %s, %s, %s, %s)
                    """,
                    (
                        event_uuid,
                        event_type,
                        actor_id,
                        self._source_system,
                        self._schema_version,
                        Jsonb(payload),
                        previous_hash,
                        event_hash,
                    ),
                )
        return event_hash

    def verify(self) -> bool:
        previous_hash = GENESIS_HASH
        with self._connection.cursor() as cursor:
            cursor.execute(
                """
                SELECT audit_event_id, event_type, actor_id, source_system,
                       schema_version, payload, previous_hash, event_hash
                  FROM audit_events
                 ORDER BY chain_position
                """
            )
            for row in cursor.fetchall():
                (
                    event_id,
                    event_type,
                    actor_id,
                    source,
                    schema,
                    payload,
                    stored_previous,
                    stored_hash,
                ) = row
                body = {
                    "event_id": str(event_id),
                    "event_type": event_type,
                    "actor_id": actor_id,
                    "source_system": source,
                    "schema_version": schema,
                    "payload": payload,
                    "previous_hash": previous_hash,
                }
                if stored_previous != previous_hash or stored_hash != _digest(body):
                    return False
                previous_hash = stored_hash
        return True
