"""Daily quality report for Operations: Markdown, one file per trading day."""
from __future__ import annotations

from datetime import date
from pathlib import Path

import pandas as pd

from .rules import ValidationContext
from .validator import ValidationResult


def _table(df: pd.DataFrame, cols: list[str], n: int) -> str:
    if df.empty:
        return "_none_\n"
    d = df[cols].head(n)
    lines = ["| " + " | ".join(cols) + " |", "|" + "---|" * len(cols)]
    for r in d.itertuples(index=False):
        lines.append("| " + " | ".join(f"{v:,.2f}" if isinstance(v, float) else str(v) for v in r) + " |")
    more = f"\n_{len(df) - n} more not shown_\n" if len(df) > n else "\n"
    return "\n".join(lines) + more


def write_daily_report(out_dir: Path, d: date, raw_df: pd.DataFrame, res: ValidationResult,
                       cas: pd.DataFrame, ctx: ValidationContext) -> Path:
    out_dir.mkdir(parents=True, exist_ok=True)
    n = len(raw_df)
    status = "RED" if len(res.quarantine) else ("AMBER" if res.findings or res.rows_warned else "GREEN")
    parts = [
        f"# Data quality report: NSE equities, {d.isoformat()}\n",
        f"**Status: {status}** | rows in {n:,} | clean {len(res.clean):,} | quarantined {len(res.quarantine):,} "
        f"({len(res.quarantine) / max(n, 1):.2%}) | kept with warnings {res.rows_warned:,} | corporate actions {len(cas)}\n",
        "## Rule results\n", "| rule | flagged |", "|---|---|",
        *[f"| {k} | {v:,} |" for k, v in res.rule_counts.items()], "",
        "## File-level findings\n",
        *([f"- **{f.rule}** ({f.severity.value}): {f.message}" + (f" e.g. {', '.join(map(str, f.sample[:15]))}" if f.sample else "")
           for f in res.findings] or ["_none_"]), "",
        "## Quarantined rows (ERROR, not loaded to clean)\n",
        _table(res.quarantine, ["symbol", "series", "open", "high", "low", "close", "volume", "reasons"], 25),
        "## Corporate actions effective today\n",
        _table(cas, [c for c in ["symbol", "action_type", "ratio", "price_factor", "implied", "ratio_to_official", "confirmed"] if c in cas], 25)
        if len(cas) else "_none with a price factor_\n",
    ]
    for rule in [r for r, m in res.masks.items() if r in res.rule_counts and res.rule_counts[r] and r not in ("duplicate_key",)]:
        flagged = raw_df[res.masks[rule]]
        if rule in ("positive_price", "non_negative_volume", "ohlc_consistency"):
            continue
        parts += [f"## WARN sample: {rule}\n", _table(flagged, ["symbol", "series", "prev_close", "open", "high", "low", "close", "volume"], 10)]
    path = out_dir / f"{d.isoformat()}.md"
    path.write_text("\n".join(parts))
    return path
