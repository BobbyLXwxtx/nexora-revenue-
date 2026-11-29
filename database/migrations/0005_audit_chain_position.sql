-- Stable append order for the persistent hash-chained audit ledger.
-- Identity values are allocated under a transaction-scoped advisory lock by the sink.
ALTER TABLE audit_events
    ADD COLUMN chain_position BIGINT GENERATED ALWAYS AS IDENTITY;

CREATE UNIQUE INDEX audit_events_chain_position_uq
    ON audit_events (chain_position);
