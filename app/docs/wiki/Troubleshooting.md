# Troubleshooting

- **Launcher starts but no dashboard:** confirm the local process and port 8787. Check ZONES logs for startup errors.
- **MT4 connection unavailable:** confirm the exact localhost bridge URL and port 8090, compile current source with websocket.mqh, and inspect the Experts log. Do not open the port publicly.
- **Uncertain order:** inspect broker orders and history and the command journal. A disconnected bridge does not prove the broker rejected the instruction.
- **Upgrade:** stop the launcher and EA, record outstanding operations and back up the local database and settings outside the install folder. Do not restore a stale journal and blindly replay trades.
- **Installation checksum or signature fails:** stop immediately and report the affected version and checksum without sharing credentials.
- **Support report:** include ZONES version, OS/MT4 build, exact error, timestamp, operation reference and sanitized logs. Do not disclose passwords, bot tokens, broker account details, transaction signing credentials or database contents.

Full guide: [Troubleshooting](https://github.com/nguemechieu/ZONES/blob/master/app/docs/TROUBLESHOOTING.md).
