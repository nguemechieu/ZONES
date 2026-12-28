from __future__ import annotations

import math
from datetime import datetime, timedelta, timezone
from bisect import bisect_left
from typing import Any, Callable


def _number(value: Any, default: float = 0.0) -> float:
    try:
        if value in (None, ""):
            return default
        number = float(value)
        return number if math.isfinite(number) else default
    except (TypeError, ValueError, OverflowError):
        return default


def _integer(value: Any, default: int = 0) -> int:
    try:
        if value in (None, ""):
            return default
        return int(float(value))
    except (TypeError, ValueError, OverflowError):
        return default


def _text(value: Any, default: str = "") -> str:
    text = str(value or "").strip()
    return text if text else default


def _round(value: float, places: int = 5) -> float:
    return round(float(value), places)


def _timestamp(value: Any) -> datetime | None:
    if not value:
        return None
    text = str(value).strip()
    try:
        parsed = datetime.fromisoformat(text.replace("Z", "+00:00"))
    except ValueError:
        try:
            parsed = datetime.strptime(text, "%Y.%m.%d %H:%M:%S")
        except ValueError:
            return None
    # MT4's unzoned timestamps are broker wall times, compared consistently
    # with the other timestamps in that same feed, not asserted to be UTC.
    return parsed.astimezone(timezone.utc).replace(tzinfo=None) if parsed.tzinfo else parsed


_INTRADAY_MINUTES = {"1M": 1, "5M": 5, "15M": 15, "30M": 30, "1H": 60, "4H": 240}


def _replay_instant(value: Any, offset_minutes: int | None) -> datetime | None:
    """Explicit timezone wins; unzoned MT4 wall time needs an operator-supplied offset."""
    if not value:
        return None
    text = str(value).strip()
    try:
        try:
            parsed = datetime.fromisoformat(text.replace("Z", "+00:00"))
        except ValueError:
            parsed = datetime.strptime(text, "%Y.%m.%d %H:%M:%S")
        if parsed.tzinfo is None:
            if offset_minutes is None:
                return None
            parsed = parsed.replace(tzinfo=timezone(timedelta(minutes=offset_minutes)))
        return parsed.astimezone(timezone.utc)
    except (ValueError, OverflowError):
        return None


def validate_candle_series(raw: Any) -> tuple[list[dict[str, Any]], str]:
    """Never repair, fabricate, drop, or reorder a bar used for research."""
    if not isinstance(raw, list) or not raw:
        return [], "No candle series was supplied."
    normalized: list[dict[str, Any]] = []
    previous = None
    for index, candle in enumerate(raw):
        if not isinstance(candle, dict):
            return [], f"Invalid candle at index {index}."
        time = _text(candle.get("timestamp") or candle.get("time"))
        timestamp = _timestamp(time)
        if timestamp is None or (previous is not None and timestamp <= previous):
            return [], f"Missing, duplicate or non-chronological timestamp at index {index}."
        prices = {key: _number(candle.get(key), float("nan")) for key in ("open", "high", "low", "close")}
        if not all(math.isfinite(value) and value > 0 for value in prices.values()):
            return [], f"Invalid OHLC price at index {index}."
        if prices["high"] < max(prices["open"], prices["close"]) or prices["low"] > min(prices["open"], prices["close"]):
            return [], f"Inconsistent OHLC at index {index}."
        normalized.append({"index": index, "timestamp": time, "parsed_time": timestamp, **prices})
        previous = timestamp
    return normalized, ""


def _normalize_candles(payload: dict[str, Any], timeframe: str) -> tuple[list[dict[str, Any]], str]:
    chart_data = payload.get("chart_data", {}) if isinstance(payload, dict) else {}
    return validate_candle_series(chart_data.get(timeframe, []) if isinstance(chart_data, dict) else [])


def _normalize_zones(
        payload: dict[str, Any],
        timeframe: str,
        *,
        family: str,
        kind: str,
        min_strength: float,
        candles: list[dict[str, Any]],
        require_origin_time: bool = False,
) -> list[dict[str, Any]]:
    zones: list[dict[str, Any]] = []
    raw_zones = payload.get("zones", []) if isinstance(payload, dict) else []
    family_filter = family.lower()
    kind_filter = kind.lower()
    times = [candle["parsed_time"] for candle in candles]

    for index, zone in enumerate(raw_zones if isinstance(raw_zones, list) else []):
        if not isinstance(zone, dict):
            continue
        zone_timeframe = _text(zone.get("timeframe"), timeframe).upper()
        if zone_timeframe != timeframe.upper():
            continue
        if _text(zone.get("status"), "fresh").lower() in {"deleted", "waiting", "invalidated"}:
            continue

        zone_family = _text(zone.get("family"), "main").lower()
        zone_kind = _text(zone.get("kind"), "demand").lower()
        strength = _number(zone.get("strength"), 1.0)
        if zone_kind not in {"demand", "supply", "support", "resistance"}:
            continue
        if family_filter != "all" and zone_family != family_filter:
            continue
        if kind_filter != "all" and zone_kind != kind_filter:
            continue
        if strength < min_strength:
            continue

        lower = _number(zone.get("lower") or zone.get("low"), 0.0)
        upper = _number(zone.get("upper") or zone.get("high"), 0.0)
        if lower <= 0 or upper <= 0 or lower == upper:
            continue
        origin_time = _timestamp(zone.get("origin_time"))
        if origin_time is not None:
            # MT4 origin_index is a reverse shift and may be on the H1 anchor.
            origin_index = bisect_left(times, origin_time)
        elif require_origin_time:
            continue
        else:
            origin_index = _integer(zone.get("origin_index"), -1)
        if origin_index < 0 or origin_index >= len(candles):
            continue
        zones.append(
            {
                "id": _text(zone.get("id"), f"zone-{index}"),
                "timeframe": zone_timeframe,
                "kind": zone_kind,
                "family": zone_family,
                "strength": strength,
                "strength_label": _text(zone.get("strength_label"), f"S{int(strength)}"),
                "lower": min(lower, upper),
                "upper": max(lower, upper),
                "origin_index": origin_index,
                "mode_bias": _text(zone.get("mode_bias"), "neutral"),
            }
        )

    return zones


def _zone_direction(zone: dict[str, Any]) -> str:
    return "long" if zone.get("kind") in {"demand", "support"} else "short"


def _touches_zone(candle: dict[str, Any], zone: dict[str, Any]) -> bool:
    return _number(candle.get("low")) <= _number(zone.get("upper")) and _number(candle.get("high")) >= _number(zone.get("lower"))


def _choose_zone(candle: dict[str, Any], zones: list[dict[str, Any]], index: int) -> dict[str, Any] | None:
    touched = [
        zone
        for zone in zones
        if _integer(zone.get("origin_index"), 0) <= index and _touches_zone(candle, zone)
    ]
    if not touched:
        return None
    touched.sort(
        key=lambda item: (
            _number(item.get("strength"), 0.0),
            1 if item.get("family") == "main" else 0,
            _integer(item.get("origin_index"), 0),
        ),
        reverse=True,
    )
    return touched[0]


def _exit_trade(
        *,
        candles: list[dict[str, Any]],
        entry_index: int,
        direction: str,
        stop_loss: float,
        take_profit: float,
        max_hold_bars: int,
        spread: float,
) -> tuple[int, dict[str, Any], str, float]:
    final_index = min(len(candles) - 1, entry_index + max_hold_bars - 1)
    offset = spread if direction == "short" else 0.0
    for index in range(entry_index, final_index + 1):
        candle = candles[index]
        opening = candle["open"] + offset
        high = candle["high"] + offset
        low = candle["low"] + offset
        if direction == "long":
            if opening <= stop_loss:
                return index, candle, "stop_gap", opening
            if opening >= take_profit:
                return index, candle, "take_profit", take_profit
            hit_stop, hit_target = low <= stop_loss, high >= take_profit
        else:
            if opening >= stop_loss:
                return index, candle, "stop_gap", opening
            if opening <= take_profit:
                return index, candle, "take_profit", take_profit
            hit_stop, hit_target = high >= stop_loss, low <= take_profit
        # Unknown intrabar path: assume the stop first.
        if hit_stop:
            return index, candle, "stop_loss", stop_loss
        if hit_target:
            return index, candle, "take_profit", take_profit
    candle = candles[final_index]
    return final_index, candle, "time_exit", candle["close"] + offset


def build_backtest_analysis(
        payload: dict[str, Any],
        *,
        timeframe: str = "5M",
        initial_balance: float = 10000.0,
        risk_per_trade_pct: float = 1.0,
        risk_reward: float = 2.0,
        max_hold_bars: int = 48,
        max_trades: int = 50,
        min_strength: float = 1.0,
        zone_family: str = "all",
        zone_kind: str = "all",
        stop_buffer: float = 0.0,
        spread: float = 0.0,
        slippage: float = 0.0,
        commission_bps: float = 0.0,
        replay_lookup: Callable[[list[str]], list[dict[str, Any] | None]] | None = None,
        zone_timeframe: str | None = None,
        broker_utc_offset_minutes: int | None = None,
        max_zone_age_seconds: int = 600,
) -> dict[str, Any]:
    """Run a deterministic zone-touch backtest against the current candle payload."""
    timeframe = _text(timeframe, "5M").upper()
    initial_balance = max(_number(initial_balance, 10000.0), 1.0)
    risk_per_trade_pct = min(max(_number(risk_per_trade_pct, 1.0), 0.01), 25.0)
    risk_reward = max(_number(risk_reward, 2.0), 0.1)
    max_hold_bars = max(_integer(max_hold_bars, 48), 1)
    max_trades = max(_integer(max_trades, 50), 1)
    min_strength = max(_number(min_strength, 1.0), 0.0)
    stop_buffer = max(_number(stop_buffer, 0.0), 0.0)

    spread = max(_number(spread), 0.0)
    slippage = max(_number(slippage), 0.0)
    commission_bps = min(max(_number(commission_bps), 0.0), 10000.0)
    commission_rate = commission_bps / 10000.0

    replay = replay_lookup is not None
    zone_timeframe = _text(zone_timeframe, timeframe).upper()
    candles, data_error = _normalize_candles(payload, timeframe)
    metadata = payload.get("metadata", {}) or {}
    ingest = metadata.get("ingest", {}) or {}
    provenance = metadata.get("backtest", {}) or {}
    source = str(ingest.get("source", "")).lower()
    if source in {"waiting", "demo", "synthetic"} or (payload.get("bridge") or {}).get("transport") == "waiting":
        data_error = "Waiting/demo candles are not eligible for backtesting."
    elif ingest:
        if timeframe not in provenance.get("observed_timeframes", []):
            data_error = "This timeframe lacks verified input candles; refresh the MT4 snapshot."
        elif not replay and not provenance.get("observed_zones"):
            data_error = "This snapshot lacks observed zones; generated placeholders are excluded."
        elif provenance.get("exclude_last_candle"):
            candles = candles[:-1]
    if replay and not data_error:
        if not ingest or timeframe not in provenance.get("observed_timeframes", []) or not provenance.get("exclude_last_candle"):
            data_error = "Replay requires provenance-verified MT4 candle input."
        elif (timeframe not in _INTRADAY_MINUTES or zone_timeframe not in _INTRADAY_MINUTES
              or _INTRADAY_MINUTES[zone_timeframe] < _INTRADAY_MINUTES[timeframe]):
            data_error = "Replay requires supported intraday entry and equal-or-higher zone timeframes."
        elif broker_utc_offset_minutes is not None and (
            not isinstance(broker_utc_offset_minutes, int) or not -840 <= broker_utc_offset_minutes <= 840
        ):
            data_error = "Broker UTC offset must be an integer between -840 and 840 minutes."
        elif not isinstance(max_zone_age_seconds, int) or not 1 <= max_zone_age_seconds <= 86400:
            data_error = "Zone observation freshness must be between 1 and 86400 seconds."
        elif len(candles) > 1001:
            data_error = "Replay supports at most 1001 closed candles per request."
    if len(candles) < 2 and not data_error:
        data_error = "At least two closed candles are required."
    if data_error:
        candles = []

    schedule: dict[int, list[dict[str, Any]]] = {}
    coverage = {"signal_bars": 0, "covered": 0, "missing": 0, "stale": 0, "unavailable": 0,
                "missing_zone_timeframe": 0, "empty": 0, "eligible_zone_bars": 0}
    replay_zone_ids: set[str] = set()
    zones: list[dict[str, Any]] = []
    if replay and candles:
        instants = [_replay_instant(candle["timestamp"], broker_utc_offset_minutes) for candle in candles]
        if any(instant is None for instant in instants):
            data_error = "MT4 wall-clock timestamps require a known broker UTC offset; no offset is guessed."
        elif any((later - earlier).total_seconds() != _INTRADAY_MINUTES[timeframe] * 60
                 for earlier, later in zip(instants, instants[1:])):
            data_error = "Replay requires a contiguous candle series; missing bars or session gaps are not reconstructed."
        else:
            for candle, instant in zip(candles, instants):
                candle["parsed_time"] = instant.replace(tzinfo=None)
            cutoffs = [instant.isoformat(timespec="microseconds") for instant in instants[:-1]]
            records = replay_lookup(cutoffs)
            if len(records) != len(cutoffs):
                data_error = "Historical lookup returned incomplete coverage metadata."
            else:
                coverage["signal_bars"] = len(cutoffs)
                for idx, (instant, record) in enumerate(zip(instants[:-1], records)):
                    if not record:
                        coverage["missing"] += 1
                        continue
                    observed = _replay_instant(record.get("observed_at"), None)
                    if observed is None or observed >= instant:
                        coverage["unavailable"] += 1
                        continue
                    if (instant - observed).total_seconds() > max_zone_age_seconds:
                        coverage["stale"] += 1
                        continue
                    if record.get("status") not in {"observed", "empty"}:
                        coverage["unavailable"] += 1
                        continue
                    if zone_timeframe not in record.get("observed_timeframes", []):
                        coverage["missing_zone_timeframe"] += 1
                        continue
                    coverage["covered"] += 1
                    if record["status"] == "empty":
                        coverage["empty"] += 1
                        continue
                    # Only zones already received before signal-bar open may be touched.
                    raw = []
                    for zone in record.get("zones", []):
                        origin = _replay_instant(zone.get("origin_time"), broker_utc_offset_minutes)
                        if origin is None or origin > instant or not zone.get("timeframe"):
                            continue
                        raw.append({**zone, "origin_time": origin.isoformat()})
                    eligible = _normalize_zones(
                        {"zones": raw}, zone_timeframe,
                        family=_text(zone_family, "all"), kind=_text(zone_kind, "all"),
                        min_strength=min_strength, candles=candles, require_origin_time=True,
                    )
                    if eligible:
                        coverage["eligible_zone_bars"] += 1
                    for zone in eligible:
                        zone["observation_id"] = record.get("report_id")
                        zone["observed_at"] = record["observed_at"]
                        replay_zone_ids.add(zone["id"])
                    schedule[idx] = eligible
        if data_error:
            candles = []
        elif not coverage["covered"]:
            data_error = "No fresh, previously observed zone data covers the requested signal bars."
    elif not replay:
        zones = _normalize_zones(
            payload, timeframe, family=_text(zone_family, "all"), kind=_text(zone_kind, "all"),
            min_strength=min_strength, candles=candles, require_origin_time=bool(ingest),
        )

    equity = initial_balance
    peak_equity = initial_balance
    max_drawdown = 0.0
    equity_curve = [
        {
            "trade": 0,
            "equity": _round(equity, 2),
            "drawdown_pct": 0.0,
        }
    ]
    trades: list[dict[str, Any]] = []
    index = 0
    net_results: list[float] = []
    r_results: list[float] = []
    gross_before_costs = 0.0
    total_costs = 0.0
    gap_exits = 0

    while equity > 0 and index < len(candles) - 1 and len(trades) < max_trades:
        signal_candle = candles[index]
        zone = _choose_zone(signal_candle, schedule.get(index, []) if replay else zones, index)
        if zone is None:
            index += 1
            continue

        entry_index = index + 1
        entry_candle = candles[entry_index]
        direction = _zone_direction(zone)
        reference_entry = entry_candle["open"]
        side = 1 if direction == "long" else -1
        entry_price = reference_entry + (spread if side == 1 else 0.0) + side * slippage

        if direction == "long":
            stop_loss = _number(zone.get("lower")) - stop_buffer
            risk_distance = entry_price - stop_loss
            if risk_distance <= 0:
                index += 1
                continue
            take_profit = entry_price + risk_distance * risk_reward
        else:
            stop_loss = _number(zone.get("upper")) + stop_buffer
            risk_distance = stop_loss - entry_price
            if risk_distance <= 0:
                index += 1
                continue
            take_profit = entry_price - risk_distance * risk_reward

        # Size normalized quote units so an ordinary stop includes estimated
        # adverse exit slippage and both commissions. A gap can exceed this risk.
        planned_stop_fill = stop_loss - side * slippage
        if min(entry_price, stop_loss, take_profit, planned_stop_fill) <= 0:
            index += 1
            continue
        if (side == 1 and reference_entry <= stop_loss) or (
            side == -1 and reference_entry + spread >= stop_loss
        ):
            index += 1
            continue
        risk_per_unit = side * (entry_price - planned_stop_fill) + commission_rate * (
            entry_price + planned_stop_fill
        )
        if risk_per_unit <= 0:
            index += 1
            continue
        exit_index, exit_candle, exit_reason, exit_quote = _exit_trade(
            candles=candles,
            entry_index=entry_index,
            direction=direction,
            stop_loss=stop_loss,
            take_profit=take_profit,
            max_hold_bars=max_hold_bars,
            spread=spread,
        )
        exit_price = max(0.0, exit_quote - side * slippage)
        risk_amount = equity * (risk_per_trade_pct / 100.0)
        units = risk_amount / risk_per_unit
        commission = units * commission_rate * (entry_price + exit_price)
        pnl_points = side * (exit_price - entry_price)
        pnl_amount = units * pnl_points - commission
        r_multiple = pnl_amount / risk_amount
        reference_exit = exit_quote - (spread if side == -1 else 0.0)
        gross_amount = units * side * (reference_exit - reference_entry)
        costs = gross_amount - pnl_amount
        gross_before_costs += gross_amount
        total_costs += costs
        gap_exits += int(exit_reason == "stop_gap")
        net_results.append(pnl_amount)
        r_results.append(r_multiple)
        equity += pnl_amount
        peak_equity = max(peak_equity, equity)
        drawdown_pct = 0.0 if peak_equity <= 0 else (peak_equity - equity) / peak_equity * 100.0
        max_drawdown = max(max_drawdown, drawdown_pct)

        trade = {
            "number": len(trades) + 1,
            "symbol": _text(payload.get("symbol"), ""),
            "timeframe": timeframe,
            "direction": direction,
            "zone_kind": zone.get("kind"),
            "zone_family": zone.get("family"),
            "zone_strength": zone.get("strength_label"),
            "signal_index": index,
            "entry_index": entry_index,
            "exit_index": exit_index,
            "entry_time": entry_candle.get("timestamp"),
            "exit_time": exit_candle.get("timestamp"),
            "entry": _round(entry_price),
            "stop_loss": _round(stop_loss),
            "take_profit": _round(take_profit),
            "exit": _round(exit_price),
            "exit_reason": exit_reason,
            "pnl_points": _round(pnl_points),
            "r_multiple": _round(r_multiple, 3),
            "pnl_amount": _round(pnl_amount, 2),
            "gross_pnl": _round(gross_amount, 2),
            "execution_cost": _round(costs, 2),
            "commission": _round(commission, 2),
            "normalized_units": _round(units, 4),
            "planned_risk": _round(risk_amount, 2),
            "equity": _round(equity, 2),
        }
        if replay:
            trade.update({"zone_timeframe": zone["timeframe"], "zone_id": zone["id"],
                          "zone_observation_id": zone["observation_id"], "zone_observed_at": zone["observed_at"],
                          "signal_open_utc": signal_candle["parsed_time"].replace(tzinfo=timezone.utc).isoformat(),
                          "entry_open_utc": entry_candle["parsed_time"].replace(tzinfo=timezone.utc).isoformat()})
        trades.append(trade)
        equity_curve.append(
            {
                "trade": len(trades),
                "equity": _round(equity, 2),
                "drawdown_pct": _round(drawdown_pct, 3),
            }
        )
        index = max(exit_index + 1, entry_index + 1)

    wins = [value for value in net_results if value > 1e-9]
    losses = [value for value in net_results if value < -1e-9]
    gross_profit = sum(wins)
    gross_loss = -sum(losses)
    net_pnl = equity - initial_balance
    total_r = sum(r_results)
    average_r = total_r / len(trades) if trades else 0.0
    profit_factor = gross_profit / gross_loss if gross_loss > 0 else None

    summary = {
        "symbol": _text(payload.get("symbol"), ""),
        "timeframe": timeframe,
        "initial_balance": _round(initial_balance, 2),
        "ending_balance": _round(equity, 2),
        "net_pnl": _round(net_pnl, 2),
        "return_pct": _round(net_pnl / initial_balance * 100.0, 3),
        "trades": len(trades),
        "wins": len(wins),
        "losses": len(losses),
        "win_rate_pct": _round((len(wins) / len(trades) * 100.0) if trades else 0.0, 2),
        "profit_factor": _round(profit_factor, 3) if profit_factor is not None else None,
        "profit_factor_status": "defined" if profit_factor is not None else (
            "no_losing_trades" if wins else "undefined"
        ),
        "breakeven": len(trades) - len(wins) - len(losses),
        "gross_pnl_before_costs": _round(gross_before_costs, 2),
        "execution_costs": _round(total_costs, 2),
        "gap_stop_exits": gap_exits,
        "max_drawdown_pct": _round(max_drawdown, 3),
        "net_r": _round(total_r, 3),
        "expectancy_r": _round(average_r, 3),
        "average_trade": _round(net_pnl / len(trades), 2) if trades else 0.0,
    }

    result_status = "ok" if candles and (coverage["covered"] if replay else zones) and not data_error else "insufficient_data"
    if replay and result_status == "ok" and coverage["covered"] < coverage["signal_bars"]:
        result_status = "partial_coverage"
    if replay:
        coverage["covered_pct"] = _round(100 * coverage["covered"] / coverage["signal_bars"], 2) if coverage["signal_bars"] else 0.0

    return {
        "status": result_status,
        "data_quality": {
            "mode": "receipt_ordered_replay" if replay else "snapshot_research",
            "point_in_time_verified": False,
            "reason": data_error or ("No eligible observed zones." if not (replay_zone_ids if replay else zones) else ""),
            **({"coverage": coverage, "clock_verified": False,
                "zone_selection": "strictly_before_signal_open"} if replay else {}),
            "source": source or "supplied_fixture_or_unverified",
        },
        "strategy": "zone_touch_next_open",
        "assumptions": [
            "Entry occurs at the next candle open after price touches an eligible zone.",
            "If stop and target are both touched in one candle, stop-loss is applied first.",
            "Bid candles, full spread and fixed adverse slippage are modeled in price units.",
            "Commission is charged per side in basis points of normalized quote notional.",
            "Ordinary stop risk includes estimated costs; opening gaps may exceed planned risk.",
            "Drawdown uses closed-trade equity, not intrabar mark-to-market equity.",
            ("Zone status/strength uses strictly prior local receipt observations; broker clock offset and historical candle revisions are not independently verified." if replay else
             "Latest snapshot zone strength and status may contain future information; not point-in-time validated."),
            "Historical swaps, actual contract sizes, currency conversion, margin and partial fills are not modeled.",
        ],
        "parameters": {
            "timeframe": timeframe,
            **({"zone_timeframe": zone_timeframe, "broker_utc_offset_minutes": broker_utc_offset_minutes,
                "max_zone_age_seconds": max_zone_age_seconds} if replay else {}),
            "initial_balance": _round(initial_balance, 2),
            "risk_per_trade_pct": _round(risk_per_trade_pct, 3),
            "risk_reward": _round(risk_reward, 3),
            "max_hold_bars": max_hold_bars,
            "max_trades": max_trades,
            "min_strength": _round(min_strength, 3),
            "zone_family": _text(zone_family, "all").lower(),
            "zone_kind": _text(zone_kind, "all").lower(),
            "stop_buffer": stop_buffer,
            "spread": spread,
            "slippage": slippage,
            "commission_bps": commission_bps,
        },
        "data": {
            "candles": len(candles),
            "eligible_zones": len(replay_zone_ids) if replay else len(zones),
        },
        "summary": summary,
        "equity_curve": equity_curve,
        "trades": trades,
    }
