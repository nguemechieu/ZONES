# ZONES operations runbook

Scope: local/demo evaluation. The MT4 broker statement is the authoritative record of fills, open orders and positions. A queued or dispatched Python command is not a fill.

## Startup checks

- Confirm the intended demo account and server in MT4, exact broker symbol and trading permissions.
- Start ZONES and check `/api/health`, `/api/system/status`, the chart and the newest matching report.
- Verify the expected database and audit paths, available disk space and workstation time. Check the terminal Experts/Journal logs for bridge errors.
- Review outstanding and review-required commands before enabling any execution. A healthy HTTP endpoint alone does not establish feed freshness or broker connectivity.

## Command states and operator response

| State | Meaning | Action |
|---|---|---|
| pending | Not claimed yet | Wait or discard if no longer wanted |
| dispatched | Claimed; broker outcome may be unknown | Reconcile; never submit a replacement blindly |
| ok | Terminal reports success | Verify broker order/history and actual size |
| rejected / error | Terminal or bridge reports failure | Inspect result and broker history before deciding next action |
| review_required | Earlier-session unclaimed command | Re-evaluate; discard obsolete commands |
| cancelled | Unclaimed local command discarded | Not a broker cancellation |

For API retries keep the same idempotency key and identical command parameters; a signed WebSocket retry uses a new envelope nonce with the original command key. Legacy unkeyed submission is not retry-safe.

## Incident response

| Condition | Response |
|---|---|
| Feed stale or disconnected | Pause new trading, verify account and terminal connectivity, resume only after fresh data and reconciliation |
| Uncertain dispatch or lost acknowledgement | Record command ID/account/symbol; inspect terminal order/history and EA journal; do not repeat the order |
| Acknowledgement .review or incomplete file | Preserve the journal; check broker/server/account matching and logs; investigate before manual clearance |
| Kill switch active | Verify entry and modification admission is blocked; separately disable EA/broker trading if required. Already dispatched orders may still execute |
| Disk/database failure | Stop new trading and preserve state. Do not initialize a fresh queue to bypass outstanding commands |
| Suspected credential exposure | Isolate workstation, stop affected execution, revoke/rotate credentials, review broker activity and privately notify maintainers |

The Python kill-switch flag is in memory and is not a restart-persistent broker kill switch. The launcher stop action is not proof that all positions are closed or that MT4 autonomous trading is stopped.

## Backup and recovery

For a consistent local backup, stop new execution, reconcile outstanding work, shut the Python services down and use SQLite's backup mechanism or copy the closed database and any remaining WAL/SHM sidecars together. Protect backups and capture runtime settings, audit files and MT4 acknowledgement journals separately. Never include real credentials in a test restore.

Restore to an isolated demo workstation first; verify correct version/schema, account scope and command history. Do not restore stale command state into an active trading environment until broker reconciliation is completed. Define and test recovery time/data-loss objectives before relying on the system.

## Acceptance drills (demo only)

| Drill | Expected evidence |
|---|---|
| Duplicate submission | Same request key returns the same command; no duplicate dispatch |
| Restart before claim | Old pending command becomes review-required; no auto-dispatch |
| Restart after claim | Dispatched command remains uncertain pending reconciliation |
| Lost acknowledgement reply | Same acknowledgement can complete once; order is not re-executed |
| Account/symbol mismatch | Current EA receipt rejected; legacy behavior separately recorded |
| Kill-switch activation | New exposure and modifications blocked in Python; broker behavior checked independently |
| Missing/stale research observations | Replay reports coverage instead of substituting current zones |

Record tester, date, commit, MT4 build, demo broker, command identifiers (redacted), expected and actual result, screenshots/log references, and remediation. A failed drill is a release blocker for the relevant capability.
