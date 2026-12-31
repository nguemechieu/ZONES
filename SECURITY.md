# Security policy

ZONES is designed for a trusted local workstation and demo-account evaluation. It is not currently supported as an internet-facing, multi-tenant service. Do not expose the dashboard, bridge or remote desktop directly to the internet.

## Reporting a vulnerability

Report security issues privately through the repository's [Security tab](https://github.com/nguemechieu/ZONES/security) if private reporting is enabled. Otherwise use the maintainer contact listed in [package metadata](pyproject.toml) to request a private reporting channel; do not send credentials or confidential trading information in the initial message.

Include the affected commit/version, environment, impact, minimal safe reproduction and suggested mitigation if known. Redact broker identifiers, tokens and account data. Do not test against other people's accounts, terminals or systems. Maintainer acknowledgement and resolution timelines are not yet formally published.

## Supported releases

The current Python source declares version 1.0.0. A supported-release window and severity-based patch SLA have not yet been established. Report issues against the latest source and identify the installed artifact precisely.

## Deployment boundaries

- Keep all listeners within a trusted workstation or explicitly isolated test environment.
- The dashboard and native MT4 exchange are not a general remote authenticated API; HMAC protection covers signed operator WebSocket requests, not every message.
- Protect SQLite, runtime settings, acknowledgement journals, logs and secrets with OS access controls. Rotate secrets after exposure.
- Leave EA automatic execution disabled while validating; queued commands can still execute if MT4 allows trading.
- The Python kill switch does not undo already dispatched orders or stop autonomous MT4 behavior.
- If execution is uncertain, reconcile with the broker before issuing a replacement.

See [deployment guidance](app/docs/DEPLOYMENT.md), [incident runbook](app/docs/OPERATIONS.md) and [institutional gates](app/docs/INSTITUTIONAL_READINESS.md).
