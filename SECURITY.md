# ZONES security policy

## Supported builds

The current source is under active development for a reviewed 1.0.1 candidate. No production-ready binary is attested by this repository patch. An older installer labeled 1.0.0 remains in the historical GitHub release archive; its digest does not establish provenance or current security. Do not use it for live accounts or redistribute it as an approved TradeAdviser installer.

Supported development validation currently covers Python 3.10 and 3.12 on Linux, Python 3.12 on Windows, and separate manual MT4 integration on Windows. Actual Windows installer, MetaEditor compilation, broker settlement and independent security acceptance remain release requirements.

## Security boundaries

- Keep the dashboard (8787), WebSocket (8090), metrics and any named-pipe access local. Do not expose them through public reverse proxies; the application is not a remote multi-tenant service.
- MT4 performs broker execution; retain broker permissions and risk controls. Automatic EA execution is disabled by default, but the manual command queue is separate.
- Do not retry uncertain financial instructions. Reconcile MT4 order history and persisted command evidence; retry only the existing acknowledgement through the supported outbox mechanism.
- Protect persisted runtime settings, SQLite databases and logs with OS access controls. Masking in UI is not encryption at rest. Never share broker credentials, bot tokens, signing secrets or account records.
- Rotate any previously exposed secrets, regardless of removal from the current revision. Keep private data, historical archives and unverified compiled terminal binaries out of releases.
- Require signed, independently verified release assets and exact artifact hashes before publication.

## Reporting vulnerabilities

Use the repository's [Security tab](https://github.com/nguemechieu/ZONES/security) and the private reporting option if available. If private reporting is not available, open a public issue containing only a request for a confidential channel; do not disclose exploit steps or secrets publicly. Include the affected version/commit, sanitized evidence and the impact in the private report. Do not test on other people's accounts or real customer funds.

No public security response SLA or production certification is claimed.
