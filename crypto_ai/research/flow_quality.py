"""Phase F0 data-quality report (descriptive only: coverage, consistency, timestamps; NO returns,
signals or statistics relating flow to prices). Reads only development-window archives via
`flow_data`, plus the phase-D/E development membership panel (point-in-time members, ends 2022-12-31)."""

from __future__ import annotations

import json
import pickle
from pathlib import Path

import numpy as np
import pandas as pd

from . import flow_data as FD

ROOT = Path(__file__).resolve().parents[2]
LOG = ROOT / "research_log"
PANEL = ROOT / "runs" / "fase_e_panels_development.pkl"
YEARS = {"2020H2": ("2020-07-01", "2021-01-01"), "2021": ("2021-01-01", "2022-01-01"),
         "2022": ("2022-01-01", "2023-01-01")}
MAJORS = ["BTCUSDT", "ETHUSDT", "SOLUSDT"]


def _spot_symbol(perp_col: str) -> tuple[str, float]:
    """Perp column -> (spot symbol, price factor). '1000SHIB' perp quotes 1000 x the SHIBUSDT spot price."""
    for pre, k in (("1000000", 1e6), ("1000", 1e3)):
        if perp_col.startswith(pre) and len(perp_col) > len(pre):
            return perp_col[len(pre):] + "USDT", k
    return perp_col + "USDT", 1.0


def _life(df: pd.DataFrame) -> pd.Series:
    """Bars between the first and last present bar (inside the listing life)."""
    have = df["close"].notna()
    if not have.any():
        return pd.Series(False, index=df.index)
    a, b = have.idxmax(), have[::-1].idxmax()
    return (df.index >= a) & (df.index <= b)


def _year_rows(df: pd.DataFrame) -> dict:
    out = {}
    life = _life(df)
    for y, (a, b) in YEARS.items():
        m = (df.index >= pd.Timestamp(a, tz="UTC")) & (df.index < pd.Timestamp(b, tz="UTC"))
        sub = df[m]
        if sub["close"].notna().sum() == 0:
            continue
        c = FD.kline_checks(sub)
        c["missing_inside_life"] = int((life[m] & sub["close"].isna()).sum())
        out[y] = c
    return out


def run() -> dict:  # pragma: no cover - reporting over the local cache
    P = pickle.loads(PANEL.read_bytes())
    if P["close"].index.max() >= FD.DEV_END:
        raise FD.DevWindowError("membership panel extends beyond development")
    win = (P["close"].index >= FD.DEV_START) & (P["close"].index < FD.DEV_END)
    days = P["close"].index[win]
    members = {n: P[f"members_{n}"].loc[days].astype(bool) for n in (20, 40, 60)}
    report = {"window": [str(FD.DEV_START.date()), str((FD.DEV_END - pd.Timedelta('1D')).date())],
              "perp": {}, "spot": {}, "funding": {}, "pairing": {}, "universe": {}, "intraday": {}, "audit": {}}
    taker_nan = pd.DataFrame(False, index=days, columns=P["close"].columns)
    spot_nan = pd.DataFrame(True, index=days, columns=P["close"].columns)
    fund_nan = pd.DataFrame(True, index=days, columns=P["close"].columns)
    for col in P["close"].columns:
        sym = col + "USDT"
        perp, a_p = FD.klines(sym, "perp", "1d")
        report["perp"][col] = _year_rows(perp)
        report["audit"][f"perp:{col}"] = {k: v for k, v in a_p.items() if k not in ("months_present",)}
        have = perp["close"].notna()
        taker_nan[col] = (have & perp["taker_buy_volume"].isna()).reindex(days).fillna(False) | ~have.reindex(days).fillna(False)
        ssym, k = _spot_symbol(col)
        spot, a_s = FD.klines(ssym, "spot", "1d")
        if spot["close"].notna().any():
            report["spot"][col] = _year_rows(spot)
            both = perp["close"].notna() & spot["close"].notna()
            ratio = (perp["close"] / (k * spot["close"]))[both]
            dev = (ratio - 1).abs()
            report["pairing"][col] = {
                "spot_symbol": ssym, "factor": k, "days_both": int(both.sum()),
                "ratio_median": float(ratio.median()) if len(ratio) else float("nan"),
                "days_abs_dev_gt_5pct": int((dev > 0.05).sum()), "days_abs_dev_gt_20pct": int((dev > 0.20).sum()),
                "perp_days_without_spot": int((perp["close"].notna() & spot["close"].isna()).sum()),
                "spot_taker_missing_on_present": int((spot["close"].notna() & spot["taker_buy_volume"].isna()).sum()),
                "open_time_aligned": bool(a_s["off_grid"] == 0 and a_p["off_grid"] == 0),
                "close_time_ok": bool(a_s["bad_close_time"] == 0 and a_p["bad_close_time"] == 0)}
            spot_nan[col] = spot["close"].isna().reindex(days).fillna(True)
        else:
            report["pairing"][col] = {"spot_symbol": ssym, "factor": k, "days_both": 0, "no_spot_pair": True}
        f, a_f = FD.funding_daily(sym)
        report["audit"][f"funding:{col}"] = {k2: v for k2, v in a_f.items() if k2 != "months_present"}
        inside = have.reindex(f.index).fillna(False)
        report["funding"][col] = {
            "priced_days": int(inside.sum()),
            "priced_days_funding_nan": int((inside & f["funding"].isna()).sum()),
            "priced_days_partial": int((inside & (f["hours_covered"] > 0) & ~np.isclose(f["hours_covered"], 24)).sum()),
            "priced_days_no_events": int((inside & (f["n_events"] == 0)).sum()),
            "months_missing": a_f["months_missing"], "interval_unknown": a_f["interval_unknown"],
            "intervals_seen_hours": sorted({float(x) for x in (f["hours_covered"] / f["n_events"].replace(0, np.nan)).dropna().round(2)})}
        fund_nan[col] = (f["funding"].isna()).reindex(days).fillna(True)
    for n, mem in members.items():
        for y, (a, b) in YEARS.items():
            m = (days >= pd.Timestamp(a, tz="UTC")) & (days < pd.Timestamp(b, tz="UTC"))
            M = mem[m]
            tot = int(M.to_numpy().sum())
            report["universe"][f"top{n}|{y}"] = {
                "member_days": tot,
                "taker_missing": int((M & taker_nan[m]).to_numpy().sum()),
                "spot_missing": int((M & spot_nan[m]).to_numpy().sum()),
                "funding_nan": int((M & fund_nan[m]).to_numpy().sum()),
                "assets": int(M.any().sum())}
        bad = (mem & fund_nan.loc[mem.index]).sum()
        report["universe"][f"top{n}|funding_nan_by_asset"] = {k: int(v) for k, v in bad[bad > 0].sort_values(ascending=False).items()}
    for sym in MAJORS:
        for mk in ("perp", "spot"):
            q, aq = FD.klines(sym, mk, "15m")
            d, _ = FD.klines(sym, mk, "1d")
            report["intraday"][f"{mk}:{sym}"] = {"checks": FD.kline_checks(q), "audit": {k: v for k, v in aq.items() if k != "months_present"},
                                                  "aggregation_vs_daily": FD.aggregation_check(d, q),
                                                  "years": _year_rows(q)}
    LOG.joinpath("fase_f0_datakwaliteit.json").write_text(json.dumps(report, indent=1, default=str))
    return report
