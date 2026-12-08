# Autonomous engineering cycle operations

## Intended cadence

The continuous engineering process is intended to run every 15 minutes and on registered engineering events. The host invokes:

```python
from control_plane.continuous_cycle import ContinuousCycleRunner

# Construct only with the approved event source, persistent decision ledger,
# deduplicating work queue, and registered execution gateway.
runner = ContinuousCycleRunner(
    source=observation_source,
    ledger=decision_ledger,
    executor=approved_action_gateway,
    max_observations=100,
)
cycle_result = runner.run_once(trigger_source="interval")
```

The runner is scheduler-neutral; this example is an integration contract, not a deployed service or a credential-bearing startup script. The repository includes a one-shot host command, `python -m control_plane.continuous_cycle_cli`, which builds the PostgreSQL ledger and inbox adapters from `NEXORA_DECISION_DATABASE_URL` and evaluates one bounded batch.

## Cycle sequence

1. Collect a bounded batch of pending, version-pinned engineering observations.
2. Evaluate each request against the deterministic decision authority engine.
3. Append the complete decision snapshot and audit event.
4. Append only safe, sourced implementation assumptions; assumptions never satisfy policy or release gates.
5. Generate stable, deduplicated work items for missing evidence, consensus, executive advisory, human approval, validation, or reconciliation.
6. Invoke an action executor only when the engine returns `execute_allowed=true`. The trusted executor must revalidate policy, workflow, identity, approval, budget, data and idempotency before dispatch; it must return verifiable completion evidence.
7. Acknowledge an observation only after the decision and all required work/assumption records have been durably written.
8. Append a cycle summary with counts and failure IDs. An incomplete observation remains pending for idempotent retry.

## Scheduling and event delivery

A production host should provide:
- a durable interval schedule at 15 minutes;
- event triggers for `engineering.story.created`, `engineering.story.approved`, `engineering.design.completed`, `engineering.implementation.started`, `engineering.pr.created`, `engineering.code.reviewed`, `engineering.test.completed`, `engineering.security.scanned`, `engineering.build.completed`, `engineering.deployment.started`, `engineering.deployment.completed`, `engineering.incident.opened`, and `engineering.incident.closed`;
- a bounded queue with idempotent delivery and dead-letter/retry handling;
- separate worker identities for observation, decision, task, review, and execution functions;
- scheduler/worker health checks, dead-letter alerts and duplicate-delivery tests.

The current NEXORA repository now includes an append-only PostgreSQL engineering-event inbox. Only registered event topics are accepted; each event is tied to a policy version and artifact digest, deduplicated by publisher key, and acknowledged through an append-only state event after the cycle record is persisted. A session-level PostgreSQL advisory lock allows one active cycle runner per database; if another runner is active, the second invocation fails explicitly. If a process crashes, PostgreSQL releases its session lock and unacknowledged observations remain pending. The queue does not provide external event-bus delivery or a scheduler by itself.

The one-shot CLI is ready to be invoked by a host scheduler every 15 minutes, but the current NEXORA repository does not have a deployed scheduler, event bus, agent cluster, worker host, or action executor. Do not claim continuous operation until those services are provisioned, monitored, and independently tested.

## Safe failure behavior

- Missing source or evidence: create an evidence task; do not fabricate facts.
- Version drift: suspend the affected item and enqueue revalidation.
- Policy/security/compliance failure: stop and escalate; do not retry around the gate.
- Human/legal/financial authority required: prepare the approval package; do not ask an AI agent to approve it.
- Executor unavailable: create a handler-availability task; do not mark the action complete.
- Timeout/ambiguous external result: reconcile before retry; never assume it failed or succeeded.
- Ledger/audit unavailable: do not acknowledge the observation or execute an external action.

## Operational acceptance criteria

Before activating a scheduled runner, verify:
- duplicate event delivery produces one stable inbox observation and one stable work item;
- failed writes leave observations pending;
- decision, assumption, work-item and audit records persist atomically where required;
- state transitions are finite and append-only;
- service identity has only the decision-runtime role;
- policy and artifact version drift blocks execution;
- executor handlers are action-key allowlisted and idempotent;
- no worker can access arbitrary SQL, production credentials or external network access outside approved adapters;
- alerts and incident response are exercised.


## Backlog queue and task assignment

The PostgreSQL decision ledger exposes a priority-ordered work-item listing and an atomic claim operation. Claims are serialized with a transaction-scoped advisory lock and append only a `queued → triaged` event naming the worker. The decision runtime does not need UPDATE privilege on the immutable work-item row.

Agents may advance bounded working states and attach validation evidence. PostgreSQL rejects `approved`, `merged`, `completed`, `reverted` and `rejected` transitions unless the authenticated database session inherits the separate `nexora_engineering_approver` group. That role currently has no login, no assigned membership and no grants; therefore terminal states remain unavailable in the current runtime. It is a reserved future role, not an active credential.
