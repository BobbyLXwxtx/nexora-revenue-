"""Hash-chained audit events. In-memory sink is local-test scaffolding only."""
import hashlib
import json
from dataclasses import dataclass
from typing import Any

GENESIS_HASH = "0" * 64


@dataclass(frozen=True, slots=True)
class AuditEvent:
    event_id: str
    event_type: str
    actor_id: str
    payload: dict[str, Any]
    previous_hash: str
    event_hash: str


class InMemoryAuditChain:
    def __init__(self) -> None:
        self._events: list[AuditEvent] = []

    @property
    def events(self) -> tuple[AuditEvent, ...]:
        return tuple(self._events)

    def append(
        self, event_id: str, event_type: str, actor_id: str, payload: dict[str, Any]
    ) -> AuditEvent:
        if not all((event_id, event_type, actor_id)):
            raise ValueError("audit_identity_required")
        if any(event.event_id == event_id for event in self._events):
            raise ValueError("duplicate_audit_event_id")
        previous_hash = self._events[-1].event_hash if self._events else GENESIS_HASH
        body = {
            "event_id": event_id,
            "event_type": event_type,
            "actor_id": actor_id,
            "payload": payload,
            "previous_hash": previous_hash,
        }
        canonical = json.dumps(body, sort_keys=True, separators=(",", ":"), ensure_ascii=False)
        digest = hashlib.sha256(canonical.encode("utf-8")).hexdigest()
        event = AuditEvent(event_id, event_type, actor_id, payload, previous_hash, digest)
        self._events.append(event)
        return event

    def verify(self) -> bool:
        previous_hash = GENESIS_HASH
        for event in self._events:
            body = {
                "event_id": event.event_id,
                "event_type": event.event_type,
                "actor_id": event.actor_id,
                "payload": event.payload,
                "previous_hash": previous_hash,
            }
            canonical = json.dumps(body, sort_keys=True, separators=(",", ":"), ensure_ascii=False)
            expected = hashlib.sha256(canonical.encode("utf-8")).hexdigest()
            if event.previous_hash != previous_hash or event.event_hash != expected:
                return False
            previous_hash = event.event_hash
        return True
