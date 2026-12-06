"""Prefect orchestration.

Retry policy: ONLY the network fetch retries (3x, 30s / 2min / 8min), and only for transient errors or
'not published yet'. Parsing/validation never retry: a parse error is a code or format problem and
retrying just repeats it (and hides the bug). After the last retry the flow fails and an alert is written.

    python -m mdp.flows run 2026-12-04      # one day, now
    python -m mdp.flows backfill 2025-12-01 2026-12-04
    python -m mdp.flows serve               # schedule: 19:00 IST Mon-Fri (+ calendar check inside)
"""
from __future__ import annotations

import json
import logging
import sys
from datetime import date, datetime, timedelta, timezone
from zoneinfo import ZoneInfo

from prefect import flow, get_run_logger, task

from .config import Config
from .corporate_actions.adjuster import Adjuster
from .factory import build_ca_store, build_pipeline
from .sources.base import NotPublished, TransientFetchError
from .sources.factory import build_ca_source, build_sources

IST = ZoneInfo("Asia/Kolkata")
RETRY_DELAYS = [30, 120, 480]


def _retry_only_transient(task, task_run, state) -> bool:
    try:
        state.result()
    except (TransientFetchError, NotPublished):
        return True
    except Exception:
        return False
    return False


def _alert(cfg: Config, kind: str, d: date | None, detail: str) -> None:
    out = cfg.reports_dir / "alerts"
    out.mkdir(parents=True, exist_ok=True)
    now = datetime.now(timezone.utc)
    (out / f"{now:%Y%m%dT%H%M%S}_{kind}.json").write_text(json.dumps(
        {"kind": kind, "trade_date": str(d) if d else None, "detail": detail, "at": now.isoformat()}, indent=1))
    logging.getLogger("mdp.alerts").critical("ALERT %s %s: %s", kind, d, detail)


@task(retries=len(RETRY_DELAYS), retry_delay_seconds=RETRY_DELAYS, retry_condition_fn=_retry_only_transient)
def fetch_raw(d: date, config_path: str | None = None) -> str:
    cfg = Config.load(config_path)
    bhav, _, http = build_sources(cfg)
    raw = bhav.fetch(d, recheck_missing=True)
    try:
        build_ca_source(cfg, http).fetch(d, recheck_missing=True)   # corporate actions bundle (best effort)
    except NotPublished:
        get_run_logger().warning("PR bundle for %s not published yet", d)
    return raw.checksum


@task(retries=0)
def process_day(d: date, config_path: str | None = None) -> dict:
    cfg = Config.load(config_path)
    pipe = build_pipeline(cfg)
    r = pipe.run_day(d)
    if pipe.ca_store is not None:
        pipe.ca_store.save()
    if r.status == "FAILED":
        raise RuntimeError(f"processing failed for {d}: {r.error}")
    return {k: v for k, v in r.__dict__.items() if k != "rule_counts"} | {"rule_counts": r.rule_counts}


@task(retries=0)
def rebuild_gold(config_path: str | None = None) -> dict:
    cfg = Config.load(config_path)
    store = build_ca_store(cfg, offline=True)
    store.refresh_from_raw()
    store.save()
    return Adjuster(cfg.data_root).rebuild(store.factors())


@flow(name="nse-eod-daily")
def daily_eod_flow(trade_date: date | None = None, config_path: str | None = None) -> dict:
    log = get_run_logger()
    cfg = Config.load(config_path)
    d = trade_date or datetime.now(IST).date()
    pipe = build_pipeline(cfg)
    if not pipe.calendar.is_trading_day(d):
        log.info("%s is not a trading day; nothing to do", d)
        return {"trade_date": str(d), "status": "HOLIDAY"}
    try:
        fetch_raw(d, config_path)
    except Exception as e:
        _alert(cfg, "fetch_failed_after_retries", d, f"{type(e).__name__}: {e}")
        raise
    try:
        result = process_day(d, config_path)
    except Exception as e:
        _alert(cfg, "processing_failed", d, str(e))
        raise
    result["gold"] = rebuild_gold(config_path)
    log.info("done %s: %s", d, {k: result[k] for k in ("status", "rows_in", "rows_quarantined", "rows_warned")})
    return result


@flow(name="nse-eod-backfill")
def backfill_flow(start: date, end: date, config_path: str | None = None) -> dict:
    cfg = Config.load(config_path)
    pipe = build_pipeline(cfg)
    todo = pipe.todo(start, end)
    get_run_logger().info("%d days to do (set difference)", len(todo))
    statuses = {}
    for d in todo:
        fetch_raw(d, config_path)
        statuses[str(d)] = process_day(d, config_path)["status"]
    gold = rebuild_gold(config_path)
    return {"processed": statuses, "gold": gold}


if __name__ == "__main__":
    cmd = sys.argv[1]
    if cmd == "run":
        print(daily_eod_flow(date.fromisoformat(sys.argv[2]) if len(sys.argv) > 2 else None))
    elif cmd == "backfill":
        print(backfill_flow(date.fromisoformat(sys.argv[2]), date.fromisoformat(sys.argv[3])))
    elif cmd == "serve":
        daily_eod_flow.serve(name="nse-eod-19ist", cron="0 19 * * 1-5", parameters={})
