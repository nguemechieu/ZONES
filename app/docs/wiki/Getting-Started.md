# Getting started

## Requirements and setup

Use Windows x64, MetaTrader 4 and a demo broker account. The maintained Python application uses Python 3.10+; Python 3.12 is the current Windows CI target. The desktop launcher starts only local services.

1. Obtain an explicitly approved release from TradeAdviser downloads or clone the exact reviewed source commit.
2. Match the installer or ZIP SHA-256 to its published checksum and check the Windows Authenticode signer. Do not ignore a mismatch or untrusted signer.
3. Launch ZONES from its Start Menu shortcut, then click **Start Zones**.
4. Open http://127.0.0.1:8787 and confirm /api/health shows a healthy local dashboard.
5. Open MT4's data folder. Copy the packaged MQL4 source files into the corresponding Experts, Include and Indicators folders.
6. In MetaEditor compile ZigZag.mq4 and ZONES.mq4 from the exact release source. The active EA uses websocket.mqh and Windows' system winhttp.dll; do not install unreviewed third-party DLLs.
7. Attach the EA to a demo chart with automatic trading disabled initially. Check reports, exact broker symbol, account, chart and timestamps; see the MT4 Experts log.
8. Do not enable live trading until the demo acceptance steps and risk review pass.

The default bridge is ws://127.0.0.1:8090/ws. Keep the dashboard and bridge restricted to the local computer.

Full guides: [Installation](https://github.com/nguemechieu/ZONES/blob/master/app/docs/INSTALL.md), [Architecture](https://github.com/nguemechieu/ZONES/blob/master/app/docs/mt4-python-architecture.md), [Runtime settings](https://github.com/nguemechieu/ZONES/blob/master/app/docs/runtime_settings.md).
