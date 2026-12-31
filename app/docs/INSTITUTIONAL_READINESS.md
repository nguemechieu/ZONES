# Institutional evaluation and readiness

ZONES is intended to grow into a professional market-structure research and controlled execution workstation. This document is an engineering assessment of the current repository, not a regulatory certification or live trading approval.

## Current control inventory

| Domain | Repository evidence | Status / gap |
|---|---|---|
| Market structure | MT4 EA, report normalization, chart | Implemented; validate data provenance and broker symbols |
| Execution correctness | SQLite FIFO queue, idempotency keys, account/symbol checks, dispatcher fencing | Python tests exist; legacy unkeyed path and live broker behaviour remain gaps |
| Recovery | Terminal acknowledgement outbox and durable server acknowledgement | Source implemented; MetaEditor and fault-injection drills required; crash before journal remains uncertain |
| Risk | Shared Python kill switch and command validation | Partial; no proven account-wide exposure, margin or loss-limit policy; autonomous EA not governed by Python |
| Research | Cost-aware zone-touch simulation and receipt-ordered replay | Research only; broker clocks, coverage, out-of-sample validation and lot/margin/currency modeling remain gaps |
| Identity and isolation | Local peer/origin checks; HMAC operator messages | Local only; no established multi-user RBAC, tenant isolation or fully authenticated terminal protocol |
| Audit and monitoring | SQLite history, JSONL audit, Prometheus metrics | Local, not immutable; retention, UTC correlation, alert routing and audit completeness need testing |
| Deployment | Windows launcher/installer scripts, CI wheel build | Current source is v1.0.0; installer/MT4 demo proof and dependency licensing needed |
| High availability | Restart fencing and local persistence | No established HA, failover or disaster recovery service |
| Licensing | Apache/MIT documents and proprietary metadata | Conflicting declarations; require rights and dependency inventory review |

## Proposed future architecture

Keep the MT4 strategy's established zone semantics separate from risk policy, execution ownership and broker results. Proposed components, not present capabilities:

- A versioned canonical trade intent and execution event contract with unique IDs and explicit units.
- An execution supervisor with explicit startup, degraded, blocked, stopping and recovery states.
- A central policy engine for per-order, per-symbol, per-account and portfolio limits; fail closed when limits or data are unavailable.
- Independently reconciled broker records and an operator work queue for unknown outcomes.
- Authenticated identities, least privilege, isolated credentials/data and approval controls.
- Append-only audit export with UTC timestamps and correlated events; monitoring of queue age, stale feed and reconciliation failures.

## Delivery stages and acceptance gates

| Stage | Deliverables | Gate |
|---|---|---|
| 1 — Local research workstation | Document architecture, safe setup, research limitations, tests and release evidence | Python CI, clean install, demo feed validation; no new live claims |
| 2 — Controlled demo execution | Authenticated terminal protocol, risk limits, broker reconciliation, lifecycle supervisor, recovery tests | Fault injection, duplicates prevented, stale feed blocked, exposure limits enforced, review queue tested |
| 3 — Institutional pilot | RBAC, account and strategy isolation, secrets lifecycle, audit retention and alerts, security review | Independent security and operations sign-off, tested backup/restore and access revocation |
| 4 — Production review | Release provenance, capacity and failover tests, support commitments and applicable legal/compliance approval | Written institution-specific acceptance and monitored rollout with rollback |

Stage 1 is the current target. Stages 2–4 are proposed. No stage is accepted merely because code exists or CI passes.

## Evaluation evidence package

Each candidate release should include a commit/version manifest, hashed artifacts, dependency inventory and license review, CI results, demo test transcripts, risk-policy test matrix, incident drill evidence, known limits, and named operator/reviewer sign-offs. Do not publish broker credentials, live account data or customer records. Obtain the institution's own security, legal and operational review before any live pilot.
