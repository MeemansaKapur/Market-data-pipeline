"""Golden-file tests on real NSE files: detect parser regressions and upstream format changes, offline."""
import io
import zipfile
from datetime import date

import pandas as pd
import pytest

from mdp.schema import CANONICAL_COLUMNS
from mdp.sources.base import RawFile, SchemaError
from mdp.sources.nse_bhavcopy import NseBhavcopyParser, parse_full_bhavdata

from .conftest import FIXTURES, fixture_raw


@pytest.mark.parametrize("d", [date(2026, 12, 3), date(2026, 12, 4)])
def test_parser_matches_golden(d):
    got = NseBhavcopyParser().parse(fixture_raw("nse_bhavcopy", d))
    expected = pd.read_parquet(FIXTURES / "golden" / f"nse_bhavcopy_{d:%Y%m%d}.parquet")
    assert list(got.columns) == CANONICAL_COLUMNS
    pd.testing.assert_frame_equal(got, expected, check_dtype=False)


def test_known_row_from_real_file():
    df = NseBhavcopyParser().parse(fixture_raw("nse_bhavcopy", date(2026, 12, 4)))
    r = df[(df.symbol == "RELIANCE") & (df.series == "EQ")].iloc[0]
    assert (r.open, r.high, r.low, r.close, r.volume) == (1335.5, 1346.7, 1322.6, 1341.6, 16641669)


def _rezip(raw: RawFile, transform) -> RawFile:
    with zipfile.ZipFile(io.BytesIO(raw.content)) as zf:
        name = zf.namelist()[0]
        text = zf.read(name).decode()
    buf = io.BytesIO()
    with zipfile.ZipFile(buf, "w") as zf:
        zf.writestr(name, transform(text))
    return RawFile(raw.source, raw.trade_date, raw.filename, buf.getvalue())


def test_renamed_column_fails_whole_file():
    raw = _rezip(fixture_raw("nse_bhavcopy", date(2026, 12, 4)), lambda t: t.replace("ClsPric", "ClosePrice", 1))
    with pytest.raises(SchemaError, match="ClsPric"):
        NseBhavcopyParser().parse(raw)


def test_file_for_wrong_date_is_rejected():
    raw = fixture_raw("nse_bhavcopy", date(2026, 12, 4))
    with pytest.raises(SchemaError, match="trade dates"):
        NseBhavcopyParser().parse(RawFile(raw.source, date(2026, 12, 7), raw.filename, raw.content))


def test_non_numeric_price_is_a_schema_error():
    raw = _rezip(fixture_raw("nse_bhavcopy", date(2026, 12, 4)), lambda t: t.replace(",1341.60,", ",13A1.60,", 1))
    with pytest.raises(SchemaError, match="non-numeric"):
        NseBhavcopyParser().parse(raw)


def test_full_bhavdata_holiday_file_is_yesterdays_data():
    """Real behaviour: requesting 26-Jan-2026 (Republic Day) returns 23-Jan's file under the new name."""
    with pytest.raises(SchemaError, match="2026-01-23"):
        parse_full_bhavdata(fixture_raw("nse_full_bhavdata", date(2026, 1, 26)))
    ok = parse_full_bhavdata(fixture_raw("nse_full_bhavdata", date(2026, 12, 4)))
    assert len(ok) > 3000
