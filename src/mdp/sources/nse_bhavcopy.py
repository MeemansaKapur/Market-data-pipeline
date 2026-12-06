"""NSE capital-market bhavcopy in the UDiFF format (introduced July 2024).

Column names below were read from a real downloaded file (BhavCopy_NSE_CM_0_0_0_20251204_F_0000.csv),
not from blog posts. If NSE changes the format, only this file changes; the schema check fails loudly first."""
from __future__ import annotations

import io
import zipfile
from datetime import date

import pandas as pd

from ..schema import CANONICAL, CANONICAL_COLUMNS
from .base import Parser, RawFile, SchemaError, Source
from .http import PoliteHttp

# UDiFF column -> canonical column
COLUMN_MAP = {
    "TckrSymb": "symbol",
    "SctySrs": "series",
    "ISIN": "isin",
    "FinInstrmId": "instrument_id",
    "FinInstrmNm": "name",
    "OpnPric": "open",
    "HghPric": "high",
    "LwPric": "low",
    "ClsPric": "close",
    "LastPric": "last",
    "PrvsClsgPric": "prev_close",
    "SttlmPric": "settle",
    "TtlTradgVol": "volume",
    "TtlTrfVal": "turnover",
    "TtlNbOfTxsExctd": "trades",
    "NewBrdLotQty": "lot_size",
}
REQUIRED_RAW = ["TradDt", "Sgmt", "FinInstrmTp", *COLUMN_MAP]


class NseBhavcopySource(Source):
    name = "nse_bhavcopy"

    def __init__(self, http: PoliteHttp, url_template: str):
        self.http, self.url_template = http, url_template

    def url_for(self, d: date) -> str:
        return self.url_template.format(yyyymmdd=f"{d:%Y%m%d}")

    def fetch(self, trade_date: date) -> RawFile:
        url = self.url_for(trade_date)
        content = self.http.get(url)
        return RawFile(self.name, trade_date, url.rsplit("/", 1)[1], content)


class NseBhavcopyParser(Parser):
    def read_raw_csv(self, raw: RawFile) -> pd.DataFrame:
        data = raw.content
        if data[:2] == b"PK":
            try:
                with zipfile.ZipFile(io.BytesIO(data)) as zf:
                    names = [n for n in zf.namelist() if n.lower().endswith(".csv")]
                    if len(names) != 1:
                        raise SchemaError(f"expected exactly one CSV in zip, got {zf.namelist()}")
                    data = zf.read(names[0])
            except zipfile.BadZipFile as e:      # truncated/corrupt download: a content problem, never retried
                raise SchemaError(f"corrupt zip: {e}") from e
        try:
            return pd.read_csv(io.BytesIO(data), dtype=str, keep_default_na=False)
        except Exception as e:  # malformed CSV is a format problem, not a network one
            raise SchemaError(f"unreadable CSV: {e}") from e

    def parse(self, raw: RawFile) -> pd.DataFrame:
        df = self.read_raw_csv(raw)
        missing = [c for c in REQUIRED_RAW if c not in df.columns]
        if missing:
            raise SchemaError(f"missing columns {missing}; got {list(df.columns)}")
        dates = set(df["TradDt"].unique())
        if dates != {raw.trade_date.isoformat()}:
            raise SchemaError(f"file trade dates {sorted(dates)[:3]} != requested {raw.trade_date}")
        df = df[(df["Sgmt"] == "CM") & (df["FinInstrmTp"] == "STK")]
        out = df[list(COLUMN_MAP)].rename(columns=COLUMN_MAP)
        for col in CANONICAL.names:
            t = CANONICAL.field(col).type
            s = out[col].str.strip()
            if str(t) == "string":
                out[col] = s
            else:
                num = pd.to_numeric(s.replace("", None), errors="coerce")
                bad = num.isna() & (s != "")
                if bad.any():
                    raise SchemaError(f"non-numeric values in {col}: {s[bad].head(3).tolist()}")
                out[col] = num.astype("Int64") if str(t) == "int64" else num.astype("float64")
        return out[CANONICAL_COLUMNS].reset_index(drop=True)


class NseFullBhavdataSource(NseBhavcopySource):
    """sec_bhavdata_full_DDMMYYYY.csv: a second, independently produced NSE file. Used for reconciliation."""
    name = "nse_full_bhavdata"

    def url_for(self, d: date) -> str:
        return self.url_template.format(ddmmyyyy=f"{d:%d%m%Y}")


def parse_full_bhavdata(raw: RawFile) -> pd.DataFrame:
    df = pd.read_csv(io.BytesIO(raw.content), dtype=str, keep_default_na=False)
    df.columns = [c.strip() for c in df.columns]
    df = df.apply(lambda s: s.str.strip())
    # Found in real data: on holidays NSE serves the PREVIOUS day's file under the holiday's name.
    dates = set(pd.to_datetime(df["DATE1"], format="%d-%b-%Y").dt.date)
    if dates != {raw.trade_date}:
        raise SchemaError(f"file contains dates {[str(x) for x in sorted(dates)]} but was requested for {raw.trade_date}")
    out = pd.DataFrame({
        "symbol": df["SYMBOL"], "series": df["SERIES"],
        "close": pd.to_numeric(df["CLOSE_PRICE"], errors="coerce"),
        "volume": pd.to_numeric(df["TTL_TRD_QNTY"], errors="coerce"),
        "turnover": pd.to_numeric(df["TURNOVER_LACS"], errors="coerce") * 1e5,
        "trades": pd.to_numeric(df["NO_OF_TRADES"], errors="coerce"),
        "deliv_qty": pd.to_numeric(df["DELIV_QTY"].replace("-", None), errors="coerce"),
    })
    return out
