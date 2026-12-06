"""NSE corporate actions from the daily PR bundle (PRddmmyy.zip -> bcDDMMYYYY.csv).

Columns (read from a real file): SERIES,SYMBOL,SECURITY,RECORD_DT,BC_STRT_DT,BC_END_DT,EX_DT,ND_STRT_DT,ND_END_DT,PURPOSE
PURPOSE is free text, e.g. 'FVSPLT FRM RS 10 TO RE 1', 'BONUS 1:1', 'DIVIDEND - RS 5 PER SHARE'.
Only splits, bonuses and consolidations get a price factor; everything else is kept as 'other'."""
from __future__ import annotations

import io
import re
import zipfile
from datetime import date
from fractions import Fraction

import pandas as pd

from .base import Parser, RawFile, SchemaError, Source
from .http import PoliteHttp

BC_REQUIRED = ["SERIES", "SYMBOL", "EX_DT", "PURPOSE"]
_NUM = r"(\d+(?:\.\d+)?)"
_CUR = r"(?:(?:RS|RE)\.?\s*)?"     # currency is optional: real files contain 'FV SPLT FRM RS 10 TO 1'
SPLIT_RE = re.compile(rf"(?:FV\s*SPLT|SPLIT|SUB[- ]?DIVISION).*?(?:RS|RE)\.?\s*{_NUM}.*?\bTO\s*{_CUR}{_NUM}", re.I)
CONSOL_RE = re.compile(rf"(?:CONSOL|CONSL).*?(?:RS|RE)\.?\s*{_NUM}.*?\bTO\s*{_CUR}{_NUM}", re.I)
# NSE abbreviates freely; every pattern below was seen in the 2025-26 bc files.
KEYWORD_RULES = [(k, re.compile(rx)) for k, rx in (
    ("demerger", r"DEMERGER"),
    ("merger", r"\bMERGER|AMALGAMATION"),
    ("rights", r"RIGHTS|\bRGHTS?\b|\bRHTS\b|\bRGTS\b"),
    ("capital_reduction", r"CAPITAL REDUCTION|CAP RED"),
    ("call_money", r"FSTCAL|FSTFINCL|FIRST CL|FRSTFINCAL|SECNDFINCAL|SCNDFINCL|CALL MONEY"),
    ("dividend", r"DIVIDEND|\bDIV\b|DIV\s*-|DIV/|INTDIV|INTDV|SPDV|SPDIV|DIVSPDIV|DIVSPDV"),
    ("buyback", r"BUY\s*BACK"),
    ("distribution", r"DISTRI?B?U?T?I?O?N|DISTRBUTN|DISTRIBTN|DISTRIBTIN"),
    ("debt_service", r"INTEREST|INTRST|INT\s*PA?YM|INTPAYMENT|REDEMPTION|REDMPTN|RDMPTN"),
)]
BONUS_RE = re.compile(rf"BONUS\s*{_NUM}\s*:\s*{_NUM}", re.I)


def classify_purpose(purpose: str) -> tuple[str, float | None, str]:
    """-> (action_type, price_factor, ratio). price_factor multiplies prices BEFORE the ex-date.
    One purpose string can hold several actions (e.g. 'FVSPLT FRM RS 10 TO RE 1/BONUS 1:2'): factors multiply."""
    p = " ".join(str(purpose).split())
    kinds, factor, ratios = [], Fraction(1), []
    for m in BONUS_RE.finditer(p):
        a, b = Fraction(m.group(1)), Fraction(m.group(2))     # a new shares for every b held
        if a > 0 and b > 0:
            kinds.append("bonus"); factor *= b / (a + b); ratios.append(f"{m.group(1)}:{m.group(2)}")
    for rx, kind in ((CONSOL_RE, "consolidation"), (SPLIT_RE, "split")):
        for m in rx.finditer(p):
            old, new = Fraction(m.group(1)), Fraction(m.group(2))
            if old > 0 and new > 0:
                kinds.append(kind); factor *= new / old; ratios.append(f"FV {m.group(1)}->{m.group(2)}")
        if kind == "consolidation" and "consolidation" in kinds:
            break                                              # 'CONSL ... TO' also matches the split pattern
    if kinds:
        return "+".join(sorted(set(kinds))), float(factor), " & ".join(ratios)
    u = p.upper()
    for kind, rx in KEYWORD_RULES:
        if rx.search(u):
            return kind, None, ""
    return "other", None, ""


class NsePrBundleSource(Source):
    name = "nse_pr_bundle"

    def __init__(self, http: PoliteHttp, url_template: str):
        self.http, self.url_template = http, url_template

    def url_for(self, d: date) -> str:
        return self.url_template.format(ddmmyy=f"{d:%d%m%y}")

    def fetch(self, trade_date: date) -> RawFile:
        url = self.url_for(trade_date)
        return RawFile(self.name, trade_date, url.rsplit("/", 1)[1], self.http.get(url))


class NseCorporateActionsParser(Parser):
    def parse(self, raw: RawFile) -> pd.DataFrame:
        try:
            with zipfile.ZipFile(io.BytesIO(raw.content)) as zf:
                names = [n for n in zf.namelist() if re.fullmatch(r"bc\d{8}\.csv", n.rsplit("/", 1)[-1], re.I)]
                if len(names) != 1:
                    raise SchemaError(f"expected one bc*.csv in PR bundle, got {zf.namelist()}")
                data = zf.read(names[0])
        except zipfile.BadZipFile as e:
            raise SchemaError(f"bad PR zip: {e}") from e
        df = pd.read_csv(io.BytesIO(data), dtype=str, keep_default_na=False)
        df.columns = [c.strip() for c in df.columns]
        if missing := [c for c in BC_REQUIRED if c not in df.columns]:
            raise SchemaError(f"bc file missing columns {missing}")
        df = df.apply(lambda s: s.str.strip())
        df = df[df["EX_DT"] != ""]
        cls = df["PURPOSE"].map(classify_purpose)
        out = pd.DataFrame({
            "symbol": df["SYMBOL"], "series": df["SERIES"],
            "ex_date": pd.to_datetime(df["EX_DT"], errors="coerce").dt.date,
            "purpose": df["PURPOSE"],
            "action_type": cls.str[0], "price_factor": cls.str[1].astype("float64"), "ratio": cls.str[2],
            "announced_in": raw.trade_date,
        })
        return out.dropna(subset=["ex_date"]).reset_index(drop=True)
