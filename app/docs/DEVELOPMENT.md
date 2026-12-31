# Developer guide

## Repository map

| Location | Responsibility |
|---|---|
| app/ZONES.py | PySide6 launcher |
| app/MQL4/Experts/ZONES.mq4 | MT4 strategy and broker execution |
| app/MQL4/Include/ | Bridge and supporting MQL4 libraries |
| app/src/server/server_controller.py | Launcher service lifecycle |
| app/src/server/dashboard_server.py | Browser dashboard and API |
| app/src/server/bridge.py | Report/command normalization and orchestration |
| app/src/server/websocket_bridge.py | Primary transport |
| app/src/db/repository/learning_repository.py | SQLite reports, observations and commands |
| app/src/execution/ | Security, risk switch, research, portfolio, metrics, audit |
| tests/ | Python unittest regression suite |

## Source setup and verification

Use a virtual environment. Install the project and the test/build tools from the repository root:
```shell
python -m venv .venv
# Activate the environment using your platform's activation command.
python -m pip install -e .
python -m pip install flake8 build
```

Windows PowerShell:
```powershell
$env:PYTHONPATH = "app"
python -m unittest discover -s tests -v
python -m flake8 app/ZONES.py app/src/server app/src/execution app/src/db/repository tests --count --select=E9,F63,F7,F82 --show-source --statistics
python -m build --wheel
```

Linux/macOS shells: use `export PYTHONPATH=app` instead. Current CI tests Linux and Windows; a broker/MT4 installation is not required for the Python checks. Building an installer or changing MQL4 requires separate Windows/MetaEditor validation.

## Changes to execution contracts

- Maintain backward compatibility explicitly; do not weaken idempotency or account/symbol binding for convenience.
- Add rejection and retry/restart tests alongside happy-path tests. Use synthetic data and temporary databases; never exercise live brokerage in CI.
- Preserve advisory scoring versus broker execution ownership; do not silently change strategy definitions.
- Document API and migration behavior. The local API advertises `/api/schema`; it is not a versioned public remote contract.
- Keep secrets, logs, generated artifacts and user data outside the versioned source tree. Review dependency origin and license notices.

## Review and release

Use a feature branch and pull request targeting master. Include intent, affected interfaces, tests, demo evidence if relevant, known limitations and rollback steps. See [contribution guidelines](../../CONTRIBUTING.md) and [release checklist](GITHUB_RELEASE_CHECKLIST.md).
