"""Phase F0: offline, date-bounded loader for Binance order-flow fields (taker volume, trade count)
and funding, plus data-quality checks. NO signals, returns or statistics on returns live here.

Rules (Phase F, approved F0 scope):
* Read window (F1 decision W-a): [READ_START, DEV_END) = [2020-01-01, 2023-01-01); the months before
  2020-07 serve ONLY as warm-up for membership and rolling features. Evaluation window:
  [DEV_START, DEV_END) = [2020-07-01, 2023-01-01). Requests outside the read window raise
  `DevWindowError`; a monthly file whose month is >= 2023-01 (or < 2020-01) is NEVER opened (guarded in
  `_read_month`, the only place that opens archives).
* Offline only: files are read from the local cache; there is no network code in this module.
* Missing is NaN, never 0: a missing month, a missing day, or an incomplete funding day is NaN.
* Kline timestamps: `open_time` is the bar start (UTC); the bar is labelled by its open time and its
  information is complete at `close_time` = open + bar - 1 ms. Funding: an event at T settles the
  interval ending at T and is attributed to day floor(T - 1 ns); a day's funding is only reported when
  the attributed events cover 24 hours.
"""

from __future__ import annotations

import io
import zipfile
from pathlib import Path

import numpy as np
import pandas as pd

ROOT = Path(__file__).resolve().parents[2]
CACHE = ROOT / "data_cache" / "binance"
READ_START = pd.Timestamp("2020-01-01", tz="UTC")         # warm-up only (F1 decision W-a)
DEV_START = pd.Timestamp("2020-07-01", tz="UTC")          # evaluation start (= EVAL_START)
EVAL_START = DEV_START
DEV_END = pd.Timestamp("2023-01-01", tz="UTC")            # exclusive
KLINE_COLS = ["open_time", "open", "high", "low", "close", "volume", "close_time", "quote_volume", "count",
              "taker_buy_volume", "taker_buy_quote_volume", "ignore"]
BAR_MS = {"1d": 86_400_000, "15m": 900_000}
MARKET_ROOT = {"perp": "futures/um", "spot": "spot"}


class DevWindowError(RuntimeError):
    """Raised whenever data outside the Phase F development window would be read."""


def check_window(start: pd.Timestamp, end: pd.Timestamp) -> tuple[pd.Timestamp, pd.Timestamp]:
    start, end = pd.Timestamp(start), pd.Timestamp(end)
    start = start.tz_localize("UTC") if start.tzinfo is None else start
    end = end.tz_localize("UTC") if end.tzinfo is None else end
    if start < READ_START or end > DEV_END or start >= end:
        raise DevWindowError(f"window [{start}, {end}) outside the read window [{READ_START.date()}, {DEV_END.date()})")
    return start, end


def _months(start: pd.Timestamp, end: pd.Timestamp) -> list[str]:
    last = (end - pd.Timedelta("1ns")).tz_convert(None).to_period("M")
    return [str(p) for p in pd.period_range(start.tz_convert(None).to_period("M"), last, freq="M")]


def _read_month(path: Path, month: str) -> bytes | None:
    """The ONLY function that opens a cached archive. Refuses any month at/after the dev end."""
    if pd.Period(month, "M") >= DEV_END.tz_convert(None).to_period("M"):
        raise DevWindowError(f"refusing to open {path.name}: month {month} is not development data")
    if pd.Period(month, "M") < READ_START.tz_convert(None).to_period("M"):
        raise DevWindowError(f"refusing to open {path.name}: month {month} is before the read window")
    return path.read_bytes() if path.exists() else None


def _parse_csv(raw: bytes, names: list[str]) -> pd.DataFrame:
    z = zipfile.ZipFile(io.BytesIO(raw))
    text = z.read(z.namelist()[0])
    first = text.split(b"\n", 1)[0]
    has_header = first[:1].isalpha()
    df = pd.read_csv(io.BytesIO(text), header=0 if has_header else None)
    if len(df.columns) != len(names):
        raise ValueError(f"unexpected column count {len(df.columns)} (expected {len(names)})")
    df.columns = names                          # by position (headers differ between archive vintages)
    return df


def klines(symbol: str, market: str, interval: str, start=DEV_START, end=DEV_END,
           cache: Path = CACHE) -> tuple[pd.DataFrame, dict]:
    """Bars [start, end) with all 11 fields, on a COMPLETE bar grid: absent bars are NaN rows.
    Returns (frame indexed by open time, audit dict with months present/missing and raw issues)."""
    start, end = check_window(start, end)
    if interval not in BAR_MS:
        raise ValueError(interval)
    root = MARKET_ROOT[market]
    frames, present, missing = [], [], []
    for m in _months(start, end):
        p = cache / root / "monthly" / "klines" / symbol / interval / f"{symbol}-{interval}-{m}.zip"
        raw = _read_month(p, m)
        if raw is None:
            missing.append(m)
            continue
        present.append(m)
        frames.append(_parse_csv(raw, KLINE_COLS))
    grid = pd.date_range(start, end - pd.Timedelta("1ms"), freq=pd.Timedelta(milliseconds=BAR_MS[interval]), tz="UTC")
    audit = {"symbol": symbol, "market": market, "interval": interval, "months_present": present,
             "months_missing": missing, "duplicates": 0, "off_grid": 0, "bad_close_time": 0}
    if not frames:
        out = pd.DataFrame(np.nan, index=grid, columns=KLINE_COLS[1:-1])
        return out, audit
    df = pd.concat(frames, ignore_index=True)
    ot = pd.to_numeric(df["open_time"])
    ct = pd.to_numeric(df["close_time"])
    audit["bad_close_time"] = int((ct - ot != BAR_MS[interval] - 1).sum())
    idx = pd.to_datetime(ot, unit="ms", utc=True)
    audit["off_grid"] = int((ot % BAR_MS[interval] != 0).sum())
    df.index = idx
    audit["duplicates"] = int(df.index.duplicated().sum())
    df = df[~df.index.duplicated(keep="last")].sort_index()
    df = df[(df.index >= start) & (df.index < end)]
    vals = df[KLINE_COLS[1:-1]].drop(columns=["close_time"]).apply(pd.to_numeric, errors="coerce")
    vals["close_time"] = pd.to_numeric(df["close_time"])
    out = vals.reindex(grid)                                     # absent bars stay NaN (never 0)
    return out[[c for c in KLINE_COLS[1:-1]]], audit


def funding_daily(symbol: str, start=DEV_START, end=DEV_END, cache: Path = CACHE) -> tuple[pd.DataFrame, dict]:
    """Daily funding (sum of settled events attributed to the day) with coverage columns.
    `funding` is NaN unless the day's events cover 24 hours; `hours_covered` and `n_events` are kept.
    The 00:00 event that settles the last hours of the window's final day lives in the next month's
    archive; it is NOT read (window guard), so that final day is reported incomplete (NaN)."""
    start, end = check_window(start, end)
    frames, present, missing = [], [], []
    for m in _months(start, end):
        p = cache / "futures" / "um" / "monthly" / "fundingRate" / symbol / f"{symbol}-fundingRate-{m}.zip"
        raw = _read_month(p, m)
        if raw is None:
            missing.append(m)
            continue
        present.append(m)
        z = zipfile.ZipFile(io.BytesIO(raw))
        df = pd.read_csv(io.BytesIO(z.read(z.namelist()[0])))
        if "funding_interval_hours" not in df.columns:
            df["funding_interval_hours"] = np.nan
        frames.append(df[["calc_time", "funding_interval_hours", "last_funding_rate"]])
    days = pd.date_range(start, end - pd.Timedelta("1D"), freq="D", tz="UTC")
    audit = {"symbol": symbol, "months_present": present, "months_missing": missing, "interval_unknown": 0,
             "duplicates": 0}
    out = pd.DataFrame({"funding": np.nan, "n_events": 0, "hours_covered": 0.0}, index=days)
    if not frames:
        return out, audit
    f = pd.concat(frames, ignore_index=True)
    t = pd.to_datetime(pd.to_numeric(f["calc_time"]), unit="ms", utc=True).dt.floor("s")
    audit["duplicates"] = int(t.duplicated().sum())
    keep = ~t.duplicated(keep="last")
    f, t = f.loc[keep.to_numpy()], t[keep]
    audit["interval_unknown"] = int(f["funding_interval_hours"].isna().sum())
    hours = f["funding_interval_hours"].fillna(8.0).to_numpy(float)   # unknown interval: assume 8h, counted
    day = (t - pd.Timedelta("1ns")).dt.floor("D")
    g = pd.DataFrame({"day": day.to_numpy(), "rate": f["last_funding_rate"].astype(float).to_numpy(), "h": hours})
    agg = g.groupby("day").agg(rate=("rate", "sum"), n=("rate", "size"), h=("h", "sum"))
    agg = agg.reindex(days)
    out["n_events"] = agg["n"].fillna(0).astype(int)
    out["hours_covered"] = agg["h"].fillna(0.0)
    out["funding"] = agg["rate"].where(np.isclose(out["hours_covered"], 24.0))
    return out, audit


# ---- quality checks (descriptive only; no returns, no signals) --------------------------------------
def kline_checks(df: pd.DataFrame) -> dict:
    """Consistency of the flow fields on bars that exist."""
    have = df["close"].notna()
    d = df[have]
    tb, v = d["taker_buy_volume"], d["volume"]
    tq, q = d["taker_buy_quote_volume"], d["quote_volume"]
    share = (tb / v).where(v > 0)
    return {
        "bars": int(len(df)), "bars_present": int(have.sum()), "bars_missing": int((~have).sum()),
        "taker_missing_on_present": int(d["taker_buy_volume"].isna().sum()),
        "count_missing_on_present": int(d["count"].isna().sum()),
        "taker_gt_volume": int((tb > v * (1 + 1e-9)).sum()),
        "taker_quote_gt_quote": int((tq > q * (1 + 1e-9)).sum()),
        "negative_values": int((d[["volume", "quote_volume", "count", "taker_buy_volume", "taker_buy_quote_volume"]] < 0).sum().sum()),
        "zero_volume_bars": int((v == 0).sum()),
        "zero_count_bars": int((d["count"] == 0).sum()),
        "ohlc_inconsistent": int(((d["high"] < d[["open", "close"]].max(axis=1)) | (d["low"] > d[["open", "close"]].min(axis=1))).sum()),
        "taker_share_min": float(share.min()) if share.notna().any() else float("nan"),
        "taker_share_median": float(share.median()) if share.notna().any() else float("nan"),
        "taker_share_max": float(share.max()) if share.notna().any() else float("nan"),
        "taker_share_at_bounds": int(((share <= 0) | (share >= 1)).sum()),
    }


def aggregation_check(daily: pd.DataFrame, intraday: pd.DataFrame) -> dict:
    """Sum of 15m volume / taker volume / count per UTC day versus the daily kline (complete days only)."""
    cols = ["volume", "quote_volume", "count", "taker_buy_volume", "taker_buy_quote_volume"]
    g = intraday.groupby(intraday.index.floor("D"))
    complete = g["close"].count() == 96
    s = g[cols].sum(min_count=96)[complete]
    d = daily.reindex(s.index)[cols]
    rel = ((s - d).abs() / d.abs().where(d.abs() > 0)).max()
    return {"days_compared": int(complete.sum()), "days_incomplete_15m": int((~complete).sum()),
            **{f"max_rel_diff_{c}": float(rel[c]) for c in cols}}
