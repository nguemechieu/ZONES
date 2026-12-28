from __future__ import annotations

import json
import sqlite3
import threading
from contextlib import contextmanager
from dataclasses import dataclass
from datetime import datetime, timezone
from pathlib import Path
from typing import Any, Callable, Iterator

from src.app_paths import default_database_url


def _utc_now_iso() -> str:
    return datetime.now(timezone.utc).replace(microsecond=0).isoformat()


def _observation_clock() -> str:
    return datetime.now(timezone.utc).isoformat(timespec="microseconds")


def _as_of_utc(value: str) -> str:
    """Only compare explicitly zoned instants against the UTC receipt clock."""
    try:
        instant = datetime.fromisoformat(value.strip().replace("Z", "+00:00"))
        if instant.tzinfo is None or instant.utcoffset() is None:
            raise ValueError("Timezone required")
        return instant.astimezone(timezone.utc).isoformat(timespec="microseconds")
    except (ValueError, TypeError, AttributeError, OverflowError) as exc:
        raise ValueError("as_of must be an ISO-8601 timestamp with an explicit timezone.") from exc


def _coerce_json(value: Any) -> str:
    return json.dumps(value, ensure_ascii=False, separators=(",", ":"))


def _from_json(value: str | None, default: Any) -> Any:
    if not value:
        return default
    try:
        return json.loads(value)
    except Exception:
        return default


def _normalize_sqlite_url(database_url: str) -> Path:
    raw = (database_url or "").strip()
    if not raw:
        raw = default_database_url()

    if raw.startswith("sqlite:///"):
        relative = raw[len("sqlite:///") :]
        return Path(relative)
    if raw.startswith("sqlite://"):
        relative = raw[len("sqlite://") :]
        return Path(relative)

    if "://" in raw:
        raise ValueError("The active repository supports SQLite only; set a local SQLite database path.")

    # allow plain filesystem paths too
    return Path(raw)


@dataclass(slots=True)
class RepositoryHealth:
    status: str
    backend: str
    target: str
    report_count: int
    feedback_count: int
    snapshot_count: int
    error: str = ""

    def to_dict(self) -> dict[str, Any]:
        return {
            "status": self.status,
            "backend": self.backend,
            "target": self.target,
            "report_count": self.report_count,
            "feedback_count": self.feedback_count,
            "snapshot_count": self.snapshot_count,
            "error": self.error,
        }


class LearningRepository:
    """
    SQLite-backed repository for:
    - live report snapshots
    - feedback rows
    - lightweight model registry
    - optional command/result audit storage
    """

    def __init__(self, database_url: str | None = None) -> None:
        self.database_url = str(database_url or default_database_url())
        self.db_path = _normalize_sqlite_url(self.database_url)
        self.db_path.parent.mkdir(parents=True, exist_ok=True)

        self._lock = threading.RLock()
        self._initialize()

    # ============================================================
    # CONNECTION
    # ============================================================

    @contextmanager
    def _connect(self) -> Iterator[sqlite3.Connection]:
        conn = sqlite3.connect(self.db_path)
        conn.row_factory = sqlite3.Row
        try:
            conn.execute("PRAGMA journal_mode=WAL;")
            conn.execute("PRAGMA foreign_keys=ON;")
            yield conn
            conn.commit()
        finally:
            conn.close()

    def _initialize(self) -> None:
        with self._lock:
            with self._connect() as conn:
                conn.executescript(
                    """
                    CREATE TABLE IF NOT EXISTS reports (
                        id INTEGER PRIMARY KEY AUTOINCREMENT,
                        created_at TEXT NOT NULL,
                        account_id TEXT NOT NULL,
                        symbol TEXT NOT NULL,
                        payload_json TEXT NOT NULL,
                        execution_allowed INTEGER NOT NULL DEFAULT 0,
                        execution_direction TEXT NOT NULL DEFAULT '',
                        execution_score REAL NOT NULL DEFAULT 0.0
                    );

                    CREATE INDEX IF NOT EXISTS idx_reports_created_at
                        ON reports(created_at DESC);

                    CREATE INDEX IF NOT EXISTS idx_reports_account_symbol
                        ON reports(account_id, symbol, created_at DESC);

                    -- Reference the already durable report instead of duplicating its candles or zones.
                    CREATE TABLE IF NOT EXISTS zone_observations (
                        report_id INTEGER PRIMARY KEY REFERENCES reports(id) ON DELETE CASCADE,
                        observed_at TEXT NOT NULL,
                        account_id TEXT NOT NULL,
                        symbol TEXT NOT NULL,
                        observation_status TEXT NOT NULL CHECK (
                            observation_status IN ('observed', 'empty', 'unavailable')
                        )
                    );

                    CREATE INDEX IF NOT EXISTS idx_zone_observations_scope_time
                        ON zone_observations(account_id, symbol, observed_at DESC, report_id DESC);

                    CREATE TABLE IF NOT EXISTS feedback (
                        id INTEGER PRIMARY KEY AUTOINCREMENT,
                        created_at TEXT NOT NULL,
                        symbol TEXT NOT NULL,
                        timeframe TEXT NOT NULL,
                        setup_direction TEXT NOT NULL,
                        outcome TEXT NOT NULL,
                        pnl REAL NOT NULL DEFAULT 0.0,
                        notes TEXT NOT NULL DEFAULT ''
                    );

                    CREATE INDEX IF NOT EXISTS idx_feedback_created_at
                        ON feedback(created_at DESC);

                    CREATE INDEX IF NOT EXISTS idx_feedback_symbol_timeframe
                        ON feedback(symbol, timeframe, created_at DESC);

                    CREATE TABLE IF NOT EXISTS models (
                        id INTEGER PRIMARY KEY AUTOINCREMENT,
                        model_name TEXT NOT NULL,
                        created_at TEXT NOT NULL,
                        training_mode TEXT NOT NULL DEFAULT '',
                        summary TEXT NOT NULL DEFAULT '',
                        model_json TEXT NOT NULL
                    );

                    CREATE INDEX IF NOT EXISTS idx_models_name_created
                        ON models(model_name, created_at DESC);

                    CREATE TABLE IF NOT EXISTS command_results (
                        id INTEGER PRIMARY KEY AUTOINCREMENT,
                        command_id TEXT NOT NULL,
                        recorded_at TEXT NOT NULL,
                        status TEXT NOT NULL,
                        message TEXT NOT NULL,
                        extras_json TEXT NOT NULL DEFAULT '{}'
                    );

                    CREATE INDEX IF NOT EXISTS idx_command_results_command_id
                        ON command_results(command_id, recorded_at DESC);

                    CREATE TABLE IF NOT EXISTS mt4_runtime (
                        singleton INTEGER PRIMARY KEY CHECK (singleton = 1),
                        session_id TEXT NOT NULL
                    );

                    CREATE TABLE IF NOT EXISTS mt4_commands (
                        sequence INTEGER PRIMARY KEY AUTOINCREMENT,
                        command_id TEXT NOT NULL UNIQUE,
                        session_id TEXT NOT NULL,
                        created_at TEXT NOT NULL,
                        account_id TEXT NOT NULL,
                        symbol TEXT NOT NULL,
                        command_type TEXT NOT NULL,
                        params_json TEXT NOT NULL,
                        status TEXT NOT NULL DEFAULT 'pending',
                        dispatched_at TEXT NOT NULL DEFAULT '',
                        recorded_at TEXT NOT NULL DEFAULT '',
                        message TEXT NOT NULL DEFAULT '',
                        result_json TEXT NOT NULL DEFAULT '{}'
                    );

                    CREATE TABLE IF NOT EXISTS signed_bridge_receipts (
                        signature TEXT PRIMARY KEY,
                        expires_at INTEGER NOT NULL
                    );

                    CREATE INDEX IF NOT EXISTS idx_signed_bridge_expiry
                        ON signed_bridge_receipts(expires_at);

                    CREATE TABLE IF NOT EXISTS mt4_command_requests (
                        account_id TEXT NOT NULL,
                        symbol TEXT NOT NULL,
                        request_key TEXT NOT NULL,
                        command_id TEXT NOT NULL REFERENCES mt4_commands(command_id),
                        PRIMARY KEY (account_id, symbol, request_key)
                    );

                    CREATE INDEX IF NOT EXISTS idx_mt4_commands_dispatch
                        ON mt4_commands(session_id, account_id, symbol, status, sequence);
                    """
                )

    # ============================================================
    # REPORTS
    # ============================================================

    def save_report(self, payload: dict[str, Any]) -> dict[str, Any]:
        account = payload.get("account", {}) or {}
        execution = payload.get("execution_decision", {}) or {}

        created_at = str(payload.get("created_at") or _utc_now_iso())
        account_id = str(account.get("account_id", ""))
        symbol = str(payload.get("symbol", ""))
        allowed = 1 if bool(execution.get("allowed", False)) else 0
        direction = str(execution.get("direction", ""))
        score = float(execution.get("score", 0.0) or 0.0)

        row = {
            "created_at": created_at,
            "account_id": account_id,
            "symbol": symbol,
            "payload_json": _coerce_json(payload),
            "execution_allowed": allowed,
            "execution_direction": direction,
            "execution_score": score,
        }

        with self._lock:
            with self._connect() as conn:
                cursor = conn.execute(
                    """
                    INSERT INTO reports (
                        created_at,
                        account_id,
                        symbol,
                        payload_json,
                        execution_allowed,
                        execution_direction,
                        execution_score
                    )
                    VALUES (?, ?, ?, ?, ?, ?, ?)
                    """,
                    (
                        row["created_at"],
                        row["account_id"],
                        row["symbol"],
                        row["payload_json"],
                        row["execution_allowed"],
                        row["execution_direction"],
                        row["execution_score"],
                    ),
                )

                provenance = (payload.get("metadata") or {}).get("backtest") or {}
                status = provenance.get("zone_snapshot_status")
                # Never backfill old reports: the actual local receipt instant is unknowable.
                if status in {"observed", "empty", "unavailable"} and account_id and symbol:
                    conn.execute(
                        """
                        INSERT INTO zone_observations (
                            report_id, observed_at, account_id, symbol, observation_status
                        ) VALUES (?, ?, ?, ?, ?)
                        """,
                        (cursor.lastrowid, _observation_clock(), account_id, symbol.upper(), status),
                    )

        return row

    def zone_observation_history(
        self, account_id: str, symbol: str, *, as_of: str | None = None, limit: int = 100,
    ) -> dict[str, Any]:
        """Return receipt-ordered observations; never infer a missing or stale zone state."""
        account_id, symbol = str(account_id).strip(), str(symbol).strip().upper()
        if not account_id or not symbol:
            raise ValueError("An explicit account_id and symbol scope is required.")
        cutoff = _as_of_utc(as_of) if as_of is not None else None
        limit = 1 if cutoff is not None else min(max(int(limit), 1), 500)
        cutoff_sql = "AND o.observed_at <= ?" if cutoff is not None else ""
        params: list[Any] = [account_id, symbol]
        if cutoff is not None:
            params.append(cutoff)
        params.append(limit)
        with self._lock:
            with self._connect() as conn:
                rows = conn.execute(
                    f"""
                    SELECT o.report_id, o.observed_at, o.observation_status,
                           r.created_at, r.payload_json
                    FROM zone_observations AS o
                    JOIN reports AS r ON r.id = o.report_id
                    WHERE o.account_id = ? AND o.symbol = ? {cutoff_sql}
                    ORDER BY o.observed_at DESC, o.report_id DESC
                    LIMIT ?
                    """,
                    params,
                ).fetchall()
        observations = []
        for row in rows:
            payload = _from_json(row["payload_json"], {})
            provenance = (payload.get("metadata") or {}).get("backtest") or {}
            status = row["observation_status"]
            zones = payload.get("zones", []) if status == "observed" else []
            observations.append({
                "report_id": row["report_id"],
                "observed_at": row["observed_at"],
                "reported_at": row["created_at"],
                "status": status,
                "observed_timeframes": provenance.get("observed_timeframes", []),
                "zones": zones,
            })
        return {
            "account_id": account_id,
            "symbol": symbol,
            "as_of": cutoff,
            "clock": "local_utc_receipt",
            "status": "ok" if observations else "no_observations",
            "point_in_time_verified": False,
            "observations": observations,
        }

    def zone_observations_before(
        self, account_id: str, symbol: str, cutoffs: list[str],
    ) -> list[dict[str, Any] | None]:
        """Strictly prior observations for replay openings, in one consistent read transaction."""
        account_id, symbol = str(account_id).strip(), str(symbol).strip().upper()
        if not account_id or not symbol or len(cutoffs) > 1000:
            raise ValueError("Replay requires account/symbol scope and at most 1000 cutoffs.")
        times = [_as_of_utc(cutoff) for cutoff in cutoffs]
        results: list[dict[str, Any] | None] = []
        cache: dict[int, dict[str, Any]] = {}
        with self._lock:
            with self._connect() as conn:
                conn.execute("BEGIN")
                for cutoff in times:
                    row = conn.execute(
                        """
                        SELECT report_id, observed_at, observation_status
                        FROM zone_observations
                        WHERE account_id = ? AND symbol = ? AND observed_at < ?
                        ORDER BY observed_at DESC, report_id DESC LIMIT 1
                        """,
                        (account_id, symbol, cutoff),
                    ).fetchone()
                    if row is None:
                        results.append(None)
                        continue
                    report_id = row["report_id"]
                    if report_id not in cache:
                        report = conn.execute(
                            "SELECT payload_json FROM reports WHERE id = ?", (report_id,)
                        ).fetchone()
                        payload = _from_json(report["payload_json"], {}) if report else {}
                        status = row["observation_status"] if payload else "unavailable"
                        provenance = (payload.get("metadata") or {}).get("backtest") or {}
                        cache[report_id] = {
                            "report_id": report_id,
                            "observed_at": row["observed_at"],
                            "status": status,
                            "observed_timeframes": provenance.get("observed_timeframes", []),
                            "zones": payload.get("zones", []) if status == "observed" else [],
                        }
                    results.append(cache[report_id])
        return results

    def recent_reports(self, limit: int = 5) -> list[dict[str, Any]]:
        limit = max(1, int(limit))

        with self._lock:
            with self._connect() as conn:
                rows = conn.execute(
                    """
                    SELECT payload_json
                    FROM reports
                    ORDER BY datetime(created_at) DESC, id DESC
                    LIMIT ?
                    """,
                    (limit,),
                ).fetchall()

        return [_from_json(row["payload_json"], {}) for row in rows]

    def latest_report(self, account_id: str | None = None, symbol: str | None = None) -> dict[str, Any] | None:
        clauses: list[str] = []
        params: list[Any] = []

        if account_id:
            clauses.append("account_id = ?")
            params.append(account_id)
        if symbol:
            clauses.append("symbol = ?")
            params.append(symbol)

        where_sql = ""
        if clauses:
            where_sql = "WHERE " + " AND ".join(clauses)

        with self._lock:
            with self._connect() as conn:
                row = conn.execute(
                    f"""
                    SELECT payload_json
                    FROM reports
                    {where_sql}
                    ORDER BY datetime(created_at) DESC, id DESC
                    LIMIT 1
                    """,
                    params,
                ).fetchone()

        if not row:
            return None
        return _from_json(row["payload_json"], {})

    def report_rows_for_training(self, limit: int = 1000) -> list[dict[str, Any]]:
        """
        Flattened-ish training rows:
        keeps payload plus a few top-level labels to make model prep easier.
        """
        limit = max(1, int(limit))

        with self._lock:
            with self._connect() as conn:
                rows = conn.execute(
                    """
                    SELECT
                        created_at,
                        account_id,
                        symbol,
                        execution_allowed,
                        execution_direction,
                        execution_score,
                        payload_json
                    FROM reports
                    ORDER BY datetime(created_at) DESC, id DESC
                    LIMIT ?
                    """,
                    (limit,),
                ).fetchall()

        results: list[dict[str, Any]] = []
        for row in rows:
            payload = _from_json(row["payload_json"], {})
            results.append(
                {
                    "created_at": row["created_at"],
                    "account_id": row["account_id"],
                    "symbol": row["symbol"],
                    "execution_allowed": bool(row["execution_allowed"]),
                    "execution_direction": row["execution_direction"],
                    "execution_score": float(row["execution_score"]),
                    "payload": payload,
                }
            )
        return results

    # ============================================================
    # FEEDBACK
    # ============================================================

    def record_feedback(
        self,
        *,
        created_at: str,
        symbol: str,
        timeframe: str,
        setup_direction: str,
        outcome: str,
        pnl: float,
        notes: str = "",
    ) -> dict[str, Any]:
        row = {
            "created_at": created_at or _utc_now_iso(),
            "symbol": str(symbol or "").upper(),
            "timeframe": str(timeframe or "5M").upper(),
            "setup_direction": str(setup_direction or "long").lower(),
            "outcome": str(outcome or "win").lower(),
            "pnl": float(pnl or 0.0),
            "notes": str(notes or ""),
        }

        with self._lock:
            with self._connect() as conn:
                conn.execute(
                    """
                    INSERT INTO feedback (
                        created_at,
                        symbol,
                        timeframe,
                        setup_direction,
                        outcome,
                        pnl,
                        notes
                    )
                    VALUES (?, ?, ?, ?, ?, ?, ?)
                    """,
                    (
                        row["created_at"],
                        row["symbol"],
                        row["timeframe"],
                        row["setup_direction"],
                        row["outcome"],
                        row["pnl"],
                        row["notes"],
                    ),
                )

        return row

    def recent_feedback(self, limit: int = 100) -> list[dict[str, Any]]:
        limit = max(1, int(limit))

        with self._lock:
            with self._connect() as conn:
                rows = conn.execute(
                    """
                    SELECT created_at, symbol, timeframe, setup_direction, outcome, pnl, notes
                    FROM feedback
                    ORDER BY datetime(created_at) DESC, id DESC
                    LIMIT ?
                    """,
                    (limit,),
                ).fetchall()

        return [dict(row) for row in rows]

    def feedback_rows_for_training(self, limit: int = 1000) -> list[dict[str, Any]]:
        return self.recent_feedback(limit=limit)

    # ============================================================
    # MODEL STORAGE
    # ============================================================

    def save_model(
        self,
        *,
        model_name: str,
        model_payload: dict[str, Any],
        training_mode: str = "database-first",
        summary: str = "",
    ) -> dict[str, Any]:
        row = {
            "model_name": model_name,
            "created_at": _utc_now_iso(),
            "training_mode": training_mode,
            "summary": summary,
            "model_json": _coerce_json(model_payload),
        }

        with self._lock:
            with self._connect() as conn:
                conn.execute(
                    """
                    INSERT INTO models (
                        model_name,
                        created_at,
                        training_mode,
                        summary,
                        model_json
                    )
                    VALUES (?, ?, ?, ?, ?)
                    """,
                    (
                        row["model_name"],
                        row["created_at"],
                        row["training_mode"],
                        row["summary"],
                        row["model_json"],
                    ),
                )

        return {
            "status": "ready",
            "model_name": model_name,
            "trained_at": row["created_at"],
            "training_mode": training_mode,
            "summary": summary,
            "sample_count": len(self.feedback_rows_for_training(limit=5000)),
        }

    def load_model(self, model_name: str = "signal_model") -> dict[str, Any] | None:
        with self._lock:
            with self._connect() as conn:
                row = conn.execute(
                    """
                    SELECT model_name, created_at, training_mode, summary, model_json
                    FROM models
                    WHERE model_name = ?
                    ORDER BY datetime(created_at) DESC, id DESC
                    LIMIT 1
                    """,
                    (model_name,),
                ).fetchone()

        if not row:
            return None

        model_payload = _from_json(row["model_json"], {})
        return {
            "status": "ready",
            "model_name": row["model_name"],
            "trained_at": row["created_at"],
            "training_mode": row["training_mode"],
            "summary": row["summary"],
            "sample_count": len(self.feedback_rows_for_training(limit=5000)),
            "model": model_payload,
        }

    # ============================================================
    # COMMAND RESULT STORAGE
    # ============================================================

    # ============================================================
# COMMAND RESULT STORAGE
# ============================================================

    def record_command_result(
        self,
        *,
        command_id: str,
        status: str,
        message: str,
        extras: dict[str, Any] | None = None,
) -> dict[str, Any]:
     row = {
        "command_id": str(command_id or ""),
        "recorded_at": _utc_now_iso(),
        "status": str(status or ""),
        "message": str(message or ""),
        "extras_json": _coerce_json(extras or {}),
    }

     with self._lock:
        with self._connect() as conn:
            conn.execute(
                """
                INSERT INTO command_results (
                    command_id,
                    recorded_at,
                    status,
                    message,
                    extras_json
                )
                VALUES (?, ?, ?, ?, ?)
                """,
                (
                    row["command_id"],
                    row["recorded_at"],
                    row["status"],
                    row["message"],
                    row["extras_json"],
                ),
            )

     return {
        "command_id": row["command_id"],
        "recorded_at": row["recorded_at"],
        "status": row["status"],
        "message": row["message"],
        "extras": extras or {},
    }

    # ============================================================
    # DURABLE MT4 COMMAND JOURNAL
    # ============================================================

    @staticmethod
    def _command_payload(row: sqlite3.Row, session_id: str | None = None) -> dict[str, Any]:
        status = row["status"]
        if status == "pending" and session_id is not None and row["session_id"] != session_id:
            status = "review_required"
        return {
            "id": row["command_id"],
            "created_at": row["created_at"],
            "account_id": row["account_id"],
            "symbol": row["symbol"],
            "type": row["command_type"],
            "status": status,
            "params": json.loads(row["params_json"]),
            "dispatched_at": row["dispatched_at"],
            "recorded_at": row["recorded_at"],
            "message": row["message"],
        }

    def start_command_session(self, session_id: str) -> None:
        """Fence prior launchers sharing this database; no stale dispatcher may send."""
        with self._lock, self._connect() as conn:
            conn.execute("BEGIN IMMEDIATE")
            conn.execute(
                """
                INSERT INTO mt4_runtime (singleton, session_id) VALUES (1, ?)
                ON CONFLICT(singleton) DO UPDATE SET session_id = excluded.session_id
                """,
                (session_id,),
            )

    @staticmethod
    def _active_session(conn: sqlite3.Connection) -> str:
        row = conn.execute("SELECT session_id FROM mt4_runtime WHERE singleton = 1").fetchone()
        return row["session_id"] if row else ""

    def claim_signed_bridge_receipt(self, signature: str, expires_at: int, now: int) -> bool:
        """Consume a verified envelope once, durably across launcher restarts."""
        with self._lock, self._connect() as conn:
            conn.execute("BEGIN IMMEDIATE")
            conn.execute("DELETE FROM signed_bridge_receipts WHERE expires_at < ?", (now,))
            if expires_at < now:
                return False
            result = conn.execute(
                "INSERT OR IGNORE INTO signed_bridge_receipts(signature, expires_at) VALUES (?, ?)",
                (signature, expires_at),
            )
            return result.rowcount == 1

    def store_queued_command(
        self, command: dict[str, Any], session_id: str, *,
        request_key: str | None = None, authorize: Callable[[], None] | None = None,
    ) -> dict[str, Any]:
        """Persist a command and optional request identity in one transaction."""
        with self._lock, self._connect() as conn:
            conn.execute("BEGIN IMMEDIATE")
            if self._active_session(conn) != session_id:
                raise RuntimeError("This ZONES runtime has been superseded; restart the launcher.")
            if request_key is not None:
                existing = conn.execute(
                    """
                    SELECT c.* FROM mt4_command_requests AS r JOIN mt4_commands AS c
                    ON c.command_id = r.command_id
                    WHERE r.account_id = ? AND r.symbol = ? AND r.request_key = ?
                    """,
                    (command["account_id"], command["symbol"], request_key),
                ).fetchone()
                if existing is not None:
                    if (existing["command_type"] != command["type"] or
                        json.loads(existing["params_json"]) != command["params"]):
                        raise ValueError("Idempotency key already used for different command parameters.")
                    return self._command_payload(existing, session_id)
            if authorize is not None:
                authorize()
            conn.execute(
                """
                INSERT INTO mt4_commands (
                    command_id, session_id, created_at, account_id, symbol,
                    command_type, params_json
                ) VALUES (?, ?, ?, ?, ?, ?, ?)
                """,
                (
                    command["id"], session_id, command["created_at"],
                    command["account_id"], command["symbol"], command["type"],
                    json.dumps(command["params"], ensure_ascii=False, allow_nan=False),
                ),
            )
            if request_key is not None:
                conn.execute(
                    """
                    INSERT INTO mt4_command_requests (account_id, symbol, request_key, command_id)
                    VALUES (?, ?, ?, ?)
                    """,
                    (command["account_id"], command["symbol"], request_key, command["id"]),
                )
            return {**command, "params": dict(command["params"])}

    def claim_queued_command(
        self,
        *,
        session_id: str,
        account_id: str,
        symbol: str,
        allows: Callable[[str], bool],
    ) -> dict[str, Any] | None:
        """Claim FIFO within this runtime; commit before returning the dispatch."""
        with self._lock, self._connect() as conn:
            # SQLite write lock also coordinates independent repository instances.
            conn.execute("BEGIN IMMEDIATE")
            if self._active_session(conn) != session_id:
                return None
            rows = conn.execute(
                """
                SELECT * FROM mt4_commands
                WHERE session_id = ? AND account_id = ? AND symbol = ? AND status = 'pending'
                ORDER BY sequence ASC
                """,
                (session_id, account_id, symbol),
            ).fetchall()
            for row in rows:
                if not allows(row["command_type"]):
                    continue
                command = self._command_payload(row)
                dispatched_at = _utc_now_iso()
                changed = conn.execute(
                    """
                    UPDATE mt4_commands SET status = 'dispatched', dispatched_at = ?
                    WHERE command_id = ? AND status = 'pending'
                    """,
                    (dispatched_at, row["command_id"]),
                )
                if changed.rowcount != 1:
                    raise RuntimeError("Command claim changed unexpectedly.")
                command.update(status="dispatched", dispatched_at=dispatched_at)
                return command
        return None

    @staticmethod
    def _outstanding_rows(conn, account_id: str, symbol: str, limit: int, status: str = ""):
        return conn.execute(
            """
            SELECT * FROM mt4_commands WHERE status IN ('pending', 'dispatched')
            AND (? = '' OR account_id = ?) AND (? = '' OR symbol = ?)
            AND (? = '' OR status = ?)
            ORDER BY sequence ASC LIMIT ?
            """,
            (account_id, account_id, symbol, symbol, status, status, max(1, int(limit))),
        ).fetchall()

    def outstanding_commands(
        self, *, account_id: str = "", symbol: str = "", limit: int = 50,
    ) -> list[dict[str, Any]]:
        with self._lock, self._connect() as conn:
            conn.execute("BEGIN")
            rows = self._outstanding_rows(conn, account_id, symbol, limit)
            session = self._active_session(conn)
            return [self._command_payload(row, session) for row in rows]

    def command_queue_snapshot(self, account_id: str, symbol: str) -> tuple[list, list]:
        """Read active commands and results at a single database snapshot."""
        with self._lock, self._connect() as conn:
            conn.execute("BEGIN")
            # Give undispatched work and uncertain dispatches independent display budgets.
            pending = self._outstanding_rows(conn, account_id, symbol, 50, "pending")
            dispatched = self._outstanding_rows(conn, account_id, symbol, 50, "dispatched")
            pending = sorted([*pending, *dispatched], key=lambda row: row["sequence"])
            session = self._active_session(conn)
            history = conn.execute(
                """
                SELECT command_id, recorded_at, status, message, extras_json
                FROM command_results
                ORDER BY id DESC LIMIT 200
                """
            ).fetchall()
            return ([self._command_payload(row, session) for row in pending], [
                {"command_id": row["command_id"], "recorded_at": row["recorded_at"],
                 "status": row["status"], "message": row["message"],
                 "extras": _from_json(row["extras_json"], {})}
                for row in history
            ])

    def cancel_unclaimed_command(
        self, *, command_id: str, account_id: str, symbol: str
    ) -> dict[str, Any]:
        """Discard a queued command locally; never cancel or alter a broker order."""
        if not account_id or not symbol:
            raise ValueError("Account and symbol are required.")
        with self._lock, self._connect() as conn:
            conn.execute("BEGIN IMMEDIATE")
            row = conn.execute(
                """
                SELECT * FROM mt4_commands
                WHERE command_id = ? AND account_id = ? AND symbol = ?
                """,
                (command_id, account_id, symbol),
            ).fetchone()
            if row is None:
                raise ValueError("Unknown command for this account and symbol.")
            if row["status"] == "cancelled":
                return json.loads(row["result_json"])
            if row["status"] != "pending":
                raise ValueError("Only unclaimed commands can be discarded; reconcile MT4 first.")
            recorded_at = _utc_now_iso()
            message = "Discarded locally before dispatch."
            extras = {
                "account_id": account_id,
                "symbol": symbol,
                "command_type": row["command_type"],
                "params": json.loads(row["params_json"]),
            }
            result = {
                "command_id": command_id, "recorded_at": recorded_at,
                "status": "cancelled", "message": message, "extras": extras,
            }
            conn.execute(
                """
                INSERT INTO command_results (
                    command_id, recorded_at, status, message, extras_json
                ) VALUES (?, ?, 'cancelled', ?, ?)
                """,
                (command_id, recorded_at, message, _coerce_json(extras)),
            )
            conn.execute(
                """
                UPDATE mt4_commands SET status = 'cancelled', message = ?,
                    recorded_at = ?, result_json = ?
                WHERE command_id = ? AND status = 'pending'
                """,
                (message, recorded_at, _coerce_json(result), command_id),
            )
            return result

    def complete_queued_command(
        self,
        *,
        command_id: str,
        status: str,
        message: str,
        extras: dict[str, Any],
    ) -> dict[str, Any]:
        """Apply one terminal acknowledgement and history row atomically."""
        with self._lock, self._connect() as conn:
            conn.execute("BEGIN IMMEDIATE")
            row = conn.execute(
                "SELECT * FROM mt4_commands WHERE command_id = ?", (command_id,)
            ).fetchone()
            if row is None:
                raise ValueError("Unknown command ID; reconcile with the terminal.")
            account = str(extras.get("account_id", ""))
            symbol = str(extras.get("symbol", "")).upper()
            if not account or account != row["account_id"]:
                raise ValueError("Acknowledgement account does not match command.")
            if symbol and symbol != row["symbol"]:
                raise ValueError("Acknowledgement symbol does not match command.")
            if row["status"] == "pending":
                raise ValueError("Command was not dispatched.")
            if row["status"] != "dispatched":
                if row["status"] == status and row["message"] == message:
                    return json.loads(row["result_json"])
                raise ValueError("Conflicting acknowledgement for completed command.")

            metadata = dict(extras)
            metadata.update(
                account_id=row["account_id"],
                symbol=row["symbol"],
                command_type=row["command_type"],
                params=json.loads(row["params_json"]),
                acknowledgement_scope="account_symbol" if symbol else "legacy_account_only",
            )
            recorded_at = _utc_now_iso()
            result = {
                "command_id": command_id,
                "recorded_at": recorded_at,
                "status": status,
                "message": message,
                "extras": metadata,
            }
            conn.execute(
                """
                INSERT INTO command_results (
                    command_id, recorded_at, status, message, extras_json
                ) VALUES (?, ?, ?, ?, ?)
                """,
                (command_id, recorded_at, status, message, _coerce_json(metadata)),
            )
            conn.execute(
                """
                UPDATE mt4_commands
                SET status = ?, message = ?, recorded_at = ?, result_json = ?
                WHERE command_id = ? AND status = 'dispatched'
                """,
                (status, message, recorded_at, _coerce_json(result), command_id),
            )
            return result

    def command_rows(
        self,
        *,
        command_id: str | None = None,
        status: str | None = None,
        limit: int = 100,
) -> list[dict[str, Any]]:
      limit = max(1, int(limit))

      clauses: list[str] = []
      params: list[Any] = []

      if command_id:
        clauses.append("command_id = ?")
        params.append(str(command_id))

      if status:
        clauses.append("status = ?")
        params.append(str(status))

      where_sql = ""
      if clauses:
        where_sql = "WHERE " + " AND ".join(clauses)

      with self._lock:
        with self._connect() as conn:
            rows = conn.execute(
                f"""
                SELECT command_id, recorded_at, status, message, extras_json
                FROM command_results
                {where_sql}
                ORDER BY datetime(recorded_at) DESC, id DESC
                LIMIT ?
                """,
                (*params, limit),
            ).fetchall()

      return [
        {
            "command_id": row["command_id"],
            "recorded_at": row["recorded_at"],
            "status": row["status"],
            "message": row["message"],
            "extras": _from_json(row["extras_json"], {}),
        }
        for row in rows
    ]

    def recent_command_results(self, limit: int = 5000) -> list[dict[str, Any]]:
     return self.command_rows(limit=limit)

    def connection_health(self) -> dict[str, Any]:
        try:
            with self._lock:
                with self._connect() as conn:
                    report_count = conn.execute("SELECT COUNT(*) FROM reports").fetchone()[0]
                    feedback_count = conn.execute("SELECT COUNT(*) FROM feedback").fetchone()[0]
                    snapshot_count = report_count

            return {
                "status": "ok",
                "backend": "sqlite",
                "target": str(self.db_path),
                "report_count": int(report_count),
                "feedback_count": int(feedback_count),
                "snapshot_count": int(snapshot_count),
                "error": "",
            }
        except Exception as exc:
            return {
                "status": "error",
                "backend": "sqlite",
                "target": str(self.db_path),
                "report_count": 0,
                "feedback_count": 0,
                "snapshot_count": 0,
                "error": str(exc),
            }
