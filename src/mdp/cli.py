"""mdp command line.  e.g.  mdp backfill 2025-12-01 2026-12-04 ; mdp run-day 2026-12-04 ; mdp adjust"""
from __future__ import annotations

import argparse
import json
import logging
import time
from datetime import date

from .config import Config


def _d(s: str) -> date:
    return date.fromisoformat(s)


def main(argv: list[str] | None = None) -> None:
    ap = argparse.ArgumentParser(prog="mdp")
    ap.add_argument("--config", default=None)
    ap.add_argument("-v", "--verbose", action="store_true")
    sub = ap.add_subparsers(dest="cmd", required=True)
    p = sub.add_parser("run-day"); p.add_argument("date", type=_d); p.add_argument("--force", action="store_true")
    p = sub.add_parser("backfill"); p.add_argument("start", type=_d); p.add_argument("end", type=_d)
    sub.add_parser("adjust")
    sub.add_parser("summary")
    p = sub.add_parser("calendar-check"); p.add_argument("start", type=_d); p.add_argument("end", type=_d)
    p = sub.add_parser("reconcile"); p.add_argument("start", type=_d); p.add_argument("end", type=_d)
    sub.add_parser("bench")
    p = sub.add_parser("stream"); p.add_argument("--seconds", type=float, default=60)
    sub.add_parser("stream-reconcile")
    p = sub.add_parser("query"); p.add_argument("sql")
    a = ap.parse_args(argv)
    logging.basicConfig(level=logging.INFO if a.verbose else logging.WARNING, format="%(asctime)s %(levelname)s %(message)s")
    cfg = Config.load(a.config)

    if a.cmd in ("run-day", "backfill"):
        from .factory import build_pipeline
        pipe = build_pipeline(cfg)
        if a.cmd == "run-day":
            r = pipe.run_day(a.date, force=a.force)
            print(json.dumps(r.__dict__, default=str, indent=1))
        else:
            t0 = time.perf_counter()
            todo = pipe.todo(a.start, a.end)
            print(f"{len(todo)} trading days to process (trading days in range minus manifest)")
            res = pipe.backfill(a.start, a.end, progress=True)
            ok = [r for r in res if r.status == "OK"]
            print(f"done: {len(ok)} OK, {len(res) - len(ok)} other, {time.perf_counter() - t0:.1f}s total")
    elif a.cmd == "adjust":
        from .corporate_actions.adjuster import Adjuster
        from .factory import build_ca_store
        store = build_ca_store(cfg, offline=True)
        store.refresh_from_raw()
        store.save()
        print(json.dumps(Adjuster(cfg.data_root).rebuild(store.factors()), indent=1))
    elif a.cmd == "summary":
        from .summary import write_summary
        print(write_summary(cfg))
    elif a.cmd == "calendar-check":
        from .summary import calendar_check
        print(json.dumps(calendar_check(cfg, a.start, a.end), indent=1, default=str))
    elif a.cmd == "reconcile":
        from .reconcile import reconcile_range
        print(json.dumps(reconcile_range(cfg, a.start, a.end), indent=1, default=str))
    elif a.cmd == "bench":
        from .benchmarks import run_benchmarks
        print(json.dumps(run_benchmarks(cfg), indent=1))
    elif a.cmd == "stream":
        from .realtime.run import run_stream
        print(json.dumps(run_stream(cfg, a.seconds), indent=1, default=str))
    elif a.cmd == "stream-reconcile":
        from .realtime.reconcile import reconcile_bars
        print(json.dumps(reconcile_bars(cfg.data_root, cfg.reports_dir / "realtime" / "bars_vs_exchange_klines.json"), indent=1, default=str))
    elif a.cmd == "query":
        from .storage.query import MarketData
        print(MarketData(cfg.data_root).sql(a.sql).to_string())


if __name__ == "__main__":
    main()
