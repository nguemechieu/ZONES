# ZONES install guide

## Release availability

The official distribution destination is planned at https://www.tradeadviser.org/download. Do not use the old historical "prod" 1.0.0 installer as if it represented the current source. Current development targets an unpublished 1.0.1 Windows candidate; public distribution requires review and actual Windows/MT4 acceptance.

Use Windows x64 with MetaTrader 4 and a demo broker account. No macOS, Linux MT4 or Docker release is certified.

## Verify before opening

Compare the exact file name and SHA-256 against the approved release manifest. On Windows PowerShell:

```powershell
Get-FileHash .\ZONES-Setup-1.0.1.exe -Algorithm SHA256
Get-AuthenticodeSignature .\ZONES-Setup-1.0.1.exe | Format-List Status,SignerCertificate
```

A checksum is integrity evidence, not a publisher signature. Stop on discrepancies, unsigned/untrusted publisher results, unapproved candidate status or a release not matching the published version. Only download from the official catalog and its approved immutable release URL.

## Windows installer

1. Stop an existing launcher and EA; reconcile any outstanding trades and back up local state before upgrading.
2. Run the verified installer (administrator privileges needed for Program Files).
3. Choose the installation folder or keep C:\Program Files\ZONES.
4. Select the optional desktop shortcut, finish, and launch from the Start Menu.
5. Click **Start Zones**. Open http://127.0.0.1:8787 and verify /api/health.

The installer includes the desktop utility, docs and current MT4 sources in C:\Program Files\ZONES\MQL4. It does not automatically install an EA into an existing MetaTrader instance or enable live trading.

## ZIP alternative

Verify the ZIP's SHA-256 against the approved release manifest, then extract it. Keep the complete app\ZONES folder intact, including _internal and resources. Launch app\ZONES\ZONES.exe and copy MQL4 source into the terminal manually. A ZIP is not an installer or evidence of payment/trading authorization.

## MT4 demo setup

Open MT4's data folder and place these exact release files in corresponding MQL4 locations:

- Experts\ZONES.mq4
- Include\websocket.mqh
- Indicators\ZigZag.mq4

Compile the indicator and EA in MetaEditor. The reviewed websocket include uses the Windows system winhttp.dll; allow DLL imports only for a trusted reviewed EA. Do not load old presets, old EX4 files or unknown bridge DLLs. The candidate intentionally omits stale compiled EAs and third-party DLLs.

Use ws://127.0.0.1:8090/ws. Attach to a demo chart; automatic EA execution starts disabled, but manual queued commands are a separate path. Keep MT4 auto trading disabled until read-only monitoring is verified. Validate exact broker symbol/account scope, charts, journal and acknowledgements, then review demo results before any live usage.

## Local runtime state

- Database: %ProgramData%\ZONES\data\zones.db
- Runtime settings: %ProgramData%\ZONES\logs\runtime_settings.json
- Signal model: %ProgramData%\ZONES\logs\signal_model.json
- Audit log: %ProgramData%\ZONES\logs\ai_decisions.jsonl

These paths are for frozen Windows builds. Source mode defaults to the app directory. Treat runtime settings as sensitive, including Telegram credentials; do not publish them. Installer setup preserves these directories. Restrict access using your OS permissions. Use ZONES_HOME, ZONES_DATA_DIR, ZONES_LOG_DIR, ZONES_DATABASE_PATH and other documented environment overrides if required.

The launcher, WebSocket and metrics are local tools; do not expose them to the internet.
