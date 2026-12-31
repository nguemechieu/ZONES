# Deployment and security boundaries

## Supported evaluation topology

Use a dedicated Windows workstation, a trusted MT4 installation and a broker demo account. Python 3.10+ is declared; the existing CI tests Python 3.10/3.12 on Linux and 3.12 on Windows. Linux test success does not prove MT4 compatibility. Follow [installation](INSTALL.md) for source and packaged workflows.

```mermaid
flowchart LR
  O["Operator / local browser"] --> D["Dashboard :8787"]
  D --> Q["Python command queue / risk checks"]
  Q <--> DB[("Local SQLite")]
  Q <--> W["Local WebSocket :8090"]
  W <--> E["MT4 EA"]
  E <--> B["Broker demo account"]
  Q --> A["Local audit / diagnostics"]
  E --> J["Acknowledgement journal"]
```

## Network and data controls

| Component | Default / location | Boundary |
|---|---|---|
| Dashboard | 127.0.0.1:8787 | Local operator only; no remote user authentication |
| WebSocket | 127.0.0.1:8090 | Native MT4 messages are not fully authenticated; signed operator requests use HMAC |
| Named pipe | Windows only, legacy | Local compatibility path; validate separately |
| Prometheus | 127.0.0.1:9108 | Local metrics; not an authenticated endpoint |
| SQLite | Source: app/data/zones.db; packaged: %ProgramData%/ZONES/data/zones.db | Sensitive account, report and command state |
| EA outbox | MQL4/Files/ZONES_ack_v1/<account>/ | Sensitive execution receipts; do not delete blindly |

Do not proxy the dashboard as a public site. Loopback is an exposure reduction, not user authentication; untrusted local processes may still access services. Restrict OS accounts, firewall inbound access, encrypt the workstation disk and apply updates. Do not share an OS profile or a database with an independent desk. Shared-instance tenant isolation is not established.

Configure `ZONES_DASHBOARD_HOST` and `ZONES_WS_HOST` as loopback and use port overrides only to avoid collisions. Store `ZONES_HMAC_SECRET` outside source control in a restricted secret store or protected process environment; use a unique strong random value per instance. Do not put secrets in screenshots or shell history. See [runtime settings](runtime_settings.md).

## Demo deployment checklist

1. Record source commit, package checksum, Python version, terminal build and broker demo server.
2. Review EA source and third-party dependencies; compile using MetaEditor. Do not assume bundled binaries match source.
3. Enable only the broker demo account and keep automatic execution disabled. Verify the terminal global trading control.
4. Launch Python, open the loopback dashboard and review health, metrics and fresh reports for the exact account and broker symbol.
5. Run the acknowledgement and restart drills in [operations](OPERATIONS.md).
6. Document results, discrepancies and rollback plan. Stop if a required check fails.

## Docker: experimental legacy path

The existing Dockerfile downloads an older v1 archive and starts a Wine/noVNC desktop. The Compose file contains legacy MySQL configuration although the active repository uses SQLite. Host port bindings are restricted to loopback by default, but the container desktop uses unauthenticated VNC and same-host access is not an authentication boundary. Do not use it for live orders, credentials, production databases or remote access. Docker image build success alone is not runtime verification. A supported source-built image, authenticated desktop access, least privilege and a tested persistent-state/backup configuration are outstanding.

## Institutional deployment gate

Before any shared or live deployment, require authenticated identities and authorization, per-account isolation, centrally enforced risk policy, independent broker reconciliation, durable recovery, immutable audit export, secrets management and documented operational ownership. See [readiness assessment](INSTITUTIONAL_READINESS.md).
