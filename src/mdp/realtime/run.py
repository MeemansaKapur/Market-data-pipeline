"""Run the trade stream for a fixed duration and write a JSON summary."""
from __future__ import annotations

import asyncio
import json
import logging
from datetime import datetime, timezone

from ..config import Config
from .stream import TradeStream


def run_stream(cfg: Config, duration_s: float, out_name: str | None = None) -> dict:
    rt = cfg.section("realtime")
    stream = TradeStream(rt["ws_url"], rt["symbols"], cfg.data_root / "realtime",
                         flush_every_s=rt["flush_every_s"], flush_every_n=rt["flush_every_n"],
                         queue_max=rt["queue_max"], gap_alert_s=rt["gap_alert_s"], bar_lateness_s=rt["bar_lateness_s"])
    started = datetime.now(timezone.utc)
    summary = asyncio.run(stream.run(duration_s))
    summary["started_utc"] = started.isoformat()
    summary["symbols"] = rt["symbols"]
    out = cfg.reports_dir / "realtime"
    out.mkdir(parents=True, exist_ok=True)
    name = out_name or f"stream_{started:%Y%m%dT%H%M%S}.json"
    (out / name).write_text(json.dumps(summary, indent=2))
    return summary


if __name__ == "__main__":
    import sys
    logging.basicConfig(level=logging.INFO, format="%(asctime)s %(levelname)s %(name)s %(message)s")
    s = run_stream(Config.load(), float(sys.argv[1]), sys.argv[2] if len(sys.argv) > 2 else None)
    print(json.dumps({k: v for k, v in s.items() if k not in ("id_gaps",)}, indent=1))
