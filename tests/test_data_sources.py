import io
import zipfile

import pandas as pd

from crypto_ai.data.quality import compare, quality_report
from crypto_ai.data.sources import get_source
from crypto_ai.data.sources.binance_vision import BinanceVision, _to_utc


def test_mixed_ms_and_us_timestamps_are_both_parsed():
    ts = pd.Series([1609459200000, 1735689600000000])  # 2021-01-01 (ms), 2025-01-01 (us)
    idx = _to_utc(ts)
    assert list(idx.year) == [2021, 2025]


def _zip(csv: str) -> bytes:
    buf = io.BytesIO()
    with zipfile.ZipFile(buf, "w") as z:
        z.writestr("x.csv", csv)
    return buf.getvalue()


def test_kline_files_with_and_without_header(tmp_path):
    rows = "1609459200000,1,2,0.5,1.5,10,1609473599999,15,3,5,7,0\n"
    for csv in (rows, "open_time,open,high,low,close,volume,close_time,quote_volume,count,tbb,tbq,ignore\n" + rows):
        df = BinanceVision._read_zip(_zip(csv), ["open_time", "open", "high", "low", "close", "volume",
                                               "close_time", "quote_volume", "trades", "a", "b", "c"])
        assert float(df.iloc[0, 4]) == 1.5


def test_quality_report_finds_gaps_and_bad_bars():
    idx = pd.date_range("2024-01-01", periods=100, freq="4h", tz="UTC")
    df = pd.DataFrame({"open": 1.0, "high": 1.1, "low": 0.9, "close": 1.0, "volume": 1.0}, index=idx)
    df = df.drop(idx[10:13])
    df.iloc[20, df.columns.get_loc("high")] = 0.5  # high below open/close
    r = quality_report(df, "4h")
    assert r["missing_bars"] == 3 and r["gap_episodes"] == 1 and r["bad_ohlc"] == 1


def test_compare_identical_sources():
    idx = pd.date_range("2024-01-01", periods=50, freq="4h", tz="UTC")
    df = pd.DataFrame({"open": 1.0, "high": 1.1, "low": 0.9, "close": range(1, 51), "volume": 2.0}, index=idx)
    r = compare(df, df)
    assert r["close_diff_bps_median"] == 0 and r["return_correlation"] == 1


def test_sources_are_pluggable():
    assert get_source("binance_spot").info.free
    assert get_source("binance_futures").info.kind == "cex_perp"
    assert get_source("geckoterminal").info.kind == "dex"
