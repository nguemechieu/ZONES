# Release and security

ZONES has an existing historical Windows installer from April 2026. Its published digest identifies the bytes, not current code or safety. It must not be promoted to TradeAdviser as a verified current release.

Use a clean exact commit, check mandatory Python CI, run the unpublished Windows candidate build, compare the detached SHA-256 manifest, and test installation and removal on a clean Windows machine. MetaEditor compilation and controlled demo acceptance must also pass before public distribution. An independent security review and authorized approval are required. No automatic package publishing or production deployment is part of candidate verification.

Protect local SQLite records, runtime settings, Telegram tokens and command signing credentials using OS access permissions. Do not copy them into installer packages or expose dashboard, WebSocket or metrics ports. A local dashboard is not a remotely authenticated multi-user platform.

Report vulnerabilities privately via [GitHub Security](https://github.com/nguemechieu/ZONES/security). Do not paste credentials, account data or exploit details into a public issue.

Full guides: [Release guide](https://github.com/nguemechieu/ZONES/blob/master/app/docs/RELEASE.md), [Checklist](https://github.com/nguemechieu/ZONES/blob/master/app/docs/GITHUB_RELEASE_CHECKLIST.md), [Security policy](https://github.com/nguemechieu/ZONES/blob/master/SECURITY.md).
