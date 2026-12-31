# ZONES

<p align="center">
  <img src="./app/src/assets/Zones.png" alt="ZONES logo" width="160">
</p>

**Market structure · Trading research · Controlled MT4 execution**

ZONES is a local trading workstation for independent traders, researchers and teams evaluating systematic trading workflows. It combines an MT4 Expert Advisor with a Python dashboard for supply/demand zones, market structure, strategy research, portfolio visibility and a durable command bridge.

| Capability | Current scope |
|---|---|
| Market analysis | MT4-derived zones, multi-timeframe charts and advisory scoring |
| Research | Cost-aware snapshot simulation and receipt-ordered historical replay |
| Execution | Local MT4 command queue, scoped dispatch, acknowledgements and recovery |
| Risk and operations | Python command kill switch, audit events and diagnostics |
| Institutional evaluation | Single-workstation demo evaluation; production controls and independent verification remain outstanding |

**Deployment status:** local/demo evaluation, not a certified institutional execution management system. Remote multi-user access, account-wide risk governance, high availability and broker reconciliation require additional engineering. No performance, profitability or regulatory compliance claims are made.

## Documentation

| Audience | Start here |
|---|---|
| Traders | [Installation](app/docs/INSTALL.md), [chart terminal](app/docs/chart_terminal.md), [research methodology](app/docs/backtesting.md) |
| Quantitative researchers | [Historical replay and limitations](app/docs/backtesting.md) |
| Engineers | [Architecture](app/docs/mt4-python-architecture.md), [developer guide](app/docs/DEVELOPMENT.md) |
| System operators | [Deployment and security](app/docs/DEPLOYMENT.md), [operations runbook](app/docs/OPERATIONS.md) |
| Institutional reviewers | [Readiness assessment and acceptance gates](app/docs/INSTITUTIONAL_READINESS.md) |
| Contributors | [Contribution guide](CONTRIBUTING.md), [security reporting](SECURITY.md) |
| Release managers | [Release checklist](app/docs/GITHUB_RELEASE_CHECKLIST.md) |

## Architecture

- **MT4 EA:** [app/MQL4/Experts/ZONES.mq4](app/MQL4/Experts/ZONES.mq4) manages market structure, local checks and broker-side execution.
- **Desktop launcher:** [app/ZONES.py](app/ZONES.py) starts and stops the existing dashboard and bridge services.
- **Browser dashboard:** [app/src/server/dashboard_server.py](app/src/server/dashboard_server.py) renders the chart, backtesting, portfolio and system pages.
- **Live feed:** [app/src/server/bridge.py](app/src/server/bridge.py) normalizes MT4 snapshots, prepares chart overlays and manages browser commands.
- **Transport:** [WebSocket](app/src/server/websocket_bridge.py) is the primary local bridge; [named pipe](app/src/pipe_server/name_pipe_server.py) remains a Windows-only legacy option.
- **Storage:** [LearningRepository](app/src/db/repository/learning_repository.py) stores reports, feedback and command-result history in SQLite.

The EA and dashboard retain the existing ZigZag/Fractal structure, temp/main zone, S1/S2/S3, BOS, CHOC, RRR and multi-timeframe concepts. The Python service displays and scores the reported setups rather than replacing the MT4 strategy.

## Run from source (Windows)

Use Python 3.10 or newer and MetaTrader 4 on Windows. From the repository root:

```powershell
py -m venv .venv
.\.venv\Scripts\Activate.ps1
python -m pip install --upgrade pip
python -m pip install -e .
python app/ZONES.py
```

Choose **Start Zones** in the existing launcher, then open http://127.0.0.1:8787.

The installed console entry point is also `ZONES`. The dashboard and unsigned MT4 bridge are designed for local use. Do not expose the dashboard, WebSocket or noVNC directly to the public internet.

## Dashboard

| Route | Purpose |
|---|---|
| `/` | Live instrument and setup overview |
| `/chart` | Candles, zones, TradingView symbol selection and MT4 command queue |
| `/backtest` | Historical zone-touch strategy simulation |
| `/portfolio` | Account and exposure analysis |
| `/system` | Runtime controls, feedback and signal-model status |
| `/api/health` | Diagnostics |
| `/api/analysis`, `/api/chart`, `/api/reports` | Structured market data |

The browser command panel can queue market orders, pending orders, ticket modifications, closures, deletions and alerts. A command is not a broker fill; reconcile the terminal result with the dashboard.

## Command lifecycle

Commands are validated centrally before being queued, then claimed once by a matching MT4 account and symbol:

`pending → dispatched → ok / rejected / error`

`pending (earlier session) → review_required → cancelled (operator discard)`

The queue processes oldest eligible commands first; the dashboard uses the same FIFO order with separate 50-row budgets for undispatched and uncertain dispatched work. Browser submissions carry a persistent request key, and API clients should retain the same `idempotency_key` when retrying the same command. A reused key with changed parameters is rejected. WebSocket operator queue requests require a signed envelope and an idempotency key. Unkeyed legacy HTTP/pipe clients remain compatible but are not protected from duplicate submissions. MT4 acknowledgements update command history. The current EA source includes the exact polled broker symbol in acknowledgements and the server rejects mismatched symbols. Older compiled EAs continue to acknowledge by account only; history labels those results `legacy_account_only`. The source change requires MetaEditor compilation and terminal validation. The dispatch wire uses the terminal's exact broker symbol spelling to handle mixed-case suffixes; queue scope remains normalized. Repeated identical acknowledgements do not create another history row. A dispatched command without an acknowledgement is **uncertain**: inspect MT4 order/history before attempting a replacement. It is intentionally not retried automatically to avoid duplicate trades.

The shared Python kill switch serializes admission and dispatch with activation and blocks all ticket modifications while active (the Python service cannot safely classify each broker edit). Close-all is scoped to the selected symbol. Ticket modifications require explicit nonnegative SL and TP; zero explicitly removes that level. The local dashboard rejects cross-origin command POSTs and the native WebSocket listener rejects browser Origins. WebSocket queue and kill-switch control require HMAC authentication and each signed operator envelope is single-use, even after a launcher restart. To retry a queue request, sign a fresh envelope with a unique nonce in its payload and retain the same command idempotency key. Existing native loopback MT4 snapshot/fetch/ack remains supported. Command HTTP requests require a loopback TCP peer as well as a local Host and same-origin browser context; do not put a public reverse proxy in front of it. It cannot recall a previously dispatched order and does not replace broker-side controls or MT4's own trading permissions.

The queue and completed results are persisted in SQLite. A new launcher session fences earlier dispatchers using the same database. Unclaimed commands from a previous session appear as `review_required` and are never automatically dispatched. Previously dispatched commands remain outstanding until a matching MT4 acknowledgement is recorded. Use **Discard** to remove only unclaimed commands from the local queue; it never sends a broker cancel or closes a position. Before submitting a replacement for an uncertain dispatch, reconcile MT4 orders/history. Use a demo account for integration validation; this change does not certify live execution or profitability.

## MT4 setup

1. Open your terminal's data folder in MetaTrader 4.
2. Copy the EA and required include/indicator files from [app/MQL4](app/MQL4).
3. Compile `Experts/ZONES.mq4` in MetaEditor; use your trusted, compatible bridge dependency and enable DLL imports only when required.
4. Start the Python launcher, then attach the EA to a **demo** chart.
5. Verify snapshots, account/symbol scoping, charts, command acknowledgement and the MT4 Experts log.

The WebSocket defaults to `ws://127.0.0.1:8090`. See [installation](app/docs/INSTALL.md), [runtime settings](app/docs/runtime_settings.md), [chart terminal](app/docs/chart_terminal.md) and [troubleshooting](app/docs/TROUBLESHOOTING.md).

## Database and runtime configuration

The active Python repository supports SQLite. Its default database in source mode is `app/data/zones.db`; packaged Windows releases use `%ProgramData%/ZONES/data/zones.db`.

Set `ZONES_DATABASE_PATH` or `ZONES_DATABASE_URL` before starting the launcher, for example:

```powershell
$env:ZONES_DATABASE_URL = "sqlite:///C:/path/to/zones.db"
```

The older remote-database fields in the dashboard do not establish a supported PostgreSQL backend. Do not point ZONES at production databases expecting remote persistence.

Other local configuration: `ZONES_HOME`, `ZONES_DATA_DIR`, `ZONES_LOG_DIR`, `ZONES_DASHBOARD_HOST`, `ZONES_DASHBOARD_PORT`, `ZONES_WS_HOST`, `ZONES_WS_PORT`, and `ZONES_METRICS_PORT`.

For optional legacy integrations, copy `config.example.ini` to `config.ini` locally. Never commit the populated file, access tokens, broker credentials, database snapshots or runtime settings. Rotate previously exposed credentials even after removal from the current source.

## Terminal acknowledgement recovery

The EA source now writes a per-command acknowledgement record into the terminal's local `MQL4/Files/ZONES_ack_v1/<account>/` sandbox before sending it. It includes the broker server, bridge URL, account, exact symbol, command ID and result. A complete record is re-read after flushing; incomplete/conflicting records are not overwritten or used as executable instructions.

The bridge responds with a matching command ID only after its SQLite acknowledgement transaction completes. A lost reply is safe to retry with the **same acknowledgement**, even after a server restart. A matching successful confirmation removes the record; a correlated reconciliation error moves it to `.review` for manual inspection. Records from a different account, broker or bridge URL are not transmitted. An older server without the correlated receipt leaves the file pending, so upgrade the Python bridge before recompiling the EA.

The recovery loop sends at most four recorded acknowledgements each bridge cycle and does not re-submit orders. A journal write failure retains the unsaved acknowledgement in EA memory and pauses further bridge command fetches on that EA until it can persist; inspect logs and filesystem permissions. A crash between broker execution and local acknowledgement persistence, disk failure, or a fetch response lost before terminal receipt remains **uncertain**. Reconcile broker order/history and the server command journal before issuing a replacement. The terminal no longer retries a command fetch immediately on an uncertain transport failure.

**Demo verification before live use:** compile the EA in MetaEditor, run a demo account, confirm an alert acknowledgement, interrupt the connection after a demo-only command, restart the terminal, verify the same command ID resolves once and the original order is not repeated. Review retained `.review` or incomplete journal files; never delete or replay orders blindly. The Python tests exercise server acknowledgement recovery; the EA filesystem/transport paths still require MetaEditor and terminal testing.

## Backtesting and signal scoring

The existing zone-touch backtester provides trade lists, R-multiples, realized drawdown, gross/net PnL, execution costs and expectancy. It excludes generated/inferred market data and the potentially forming final MT4 candle, supports configurable spread, slippage and commissions, and accounts for gap-stop losses. Results are **snapshot research**, not point-in-time historical validation or execution evidence. Refresh older snapshots and supply measured broker cost assumptions before interpreting results. New MT4 reports also record account-scoped, locally timestamped zone observations for future historical replay. Query `/api/backtest/zone-history` to inspect recent or as-of observations; old reports are not backfilled. The separate `/api/backtest/replay` research endpoint supports receipt-ordered higher-timeframe zones against lower-timeframe entries, explicit broker UTC alignment, observation freshness and coverage reporting. See [backtesting](app/docs/backtesting.md).

The system page can record feedback and train the existing lightweight feedback-summary model. It also displays the current model status. This does not guarantee predictive accuracy; it is not a validated machine-learning trading strategy.

## Verification

From the repository root with runtime dependencies installed:

```powershell
$env:PYTHONPATH = "app"
python -m unittest discover -s tests -v
```

CI executes the Python tests on Windows and Linux, checks critical syntax and builds an unpublished wheel. Windows MT4 execution, packaging and broker integration must be validated separately before a live release.

## Releases

See [release instructions](app/docs/RELEASE.md) and [release checklist](app/docs/GITHUB_RELEASE_CHECKLIST.md). The legacy Docker workflow needs separate end-to-end validation before being used for deployment.

## Licensing

The repository currently contains an Apache-2.0 license file, an MIT license file and proprietary Python package metadata. Their intended scope has not been reconciled. See [licensing review](app/docs/LICENSING.md) before redistribution or institutional procurement. No license terms are changed by this documentation.
