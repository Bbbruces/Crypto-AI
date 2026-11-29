"""Phase D data quality report (before any D1-D4 study; research_log/fase_d_protocol.md).

Layer 1: Binance USD-M perps as research proxy (coverage, gaps, outliers, funding, PIT membership).
Layer 2: Velocity (Drift relaunch) market characteristics vs Binance over the SAME days (Jul-Nov 2026;
         used only to compare market characteristics, never for strategy selection).
Layer 3: executability on Velocity for the order sizes the protocol implies.
Also fixes the stress days (worst 10% of daily returns of "alle 70 gelijk (spot)", 2020-2022).
"""

from __future__ import annotations

import json
from pathlib import Path

import numpy as np
import pandas as pd

ROOT = Path(__file__).resolve().parents[2]
OUT = ROOT / "research_log"
DEV = (pd.Timestamp("2020-01-01", tz="UTC"), pd.Timestamp("2023-01-01", tz="UTC"))
VAL = (pd.Timestamp("2023-01-01", tz="UTC"), pd.Timestamp("2024-07-01", tz="UTC"))


def stress_days() -> dict:
    out = {}
    for period, fname, (a, b) in (("development", "returns_development.csv", DEV), ("validation", "returns_validation.csv", VAL)):
        r = pd.read_csv(ROOT / "runs" / "ensemble" / fname, index_col=0)["M6 alle 70"]
        r.index = pd.to_datetime(r.index, utc=True)
        daily = (1 + r).groupby(r.index.floor("D")).prod() - 1
        daily = daily[(daily.index >= a) & (daily.index < b)]
        thr = daily.quantile(0.10)
        days = daily[daily <= thr]
        out[period] = {"n_days": int(len(daily)), "threshold": float(thr), "stress_days": [str(d.date()) for d in days.index]}
    (OUT / "fase_d_stress_days.json").write_text(json.dumps(out, indent=1))
    return out


def binance_layer() -> tuple[dict, dict]:
    from ..data.sources.binance_listing import futures_listing, spot_listing
    from .phase_d_sources import load_perps_daily, perps_panels
    listing = futures_listing()
    uni = load_perps_daily(listing)
    p = perps_panels(uni)
    close, mem = p["close"], p["members"]
    rep: dict = {"listed_ever": len(listing), "listed_before_holdout": sum(1 for m in listing.values() if m["klines"][0] < "2024-07"),
                 "loaded": len(uni)}
    gaps, outliers, nonpos, fund_cov = {}, 0, 0, []
    for s, d in uni.items():
        full = pd.date_range(d.index[0], d.index[-1], freq="D")
        miss = len(full) - len(d)
        if miss:
            gaps[s] = int(miss)
        r = d["close"].pct_change(fill_method=None).abs()
        outliers += int((r > 0.5).sum())
        nonpos += int((d[["open", "high", "low", "close"]] <= 0).any(axis=1).sum())
        fund_cov.append(float((d["funding"] != 0).mean()))
    rep.update({"symbols_with_gaps": len(gaps), "max_gap_days": max(gaps.values()) if gaps else 0,
                "gap_examples": dict(sorted(gaps.items(), key=lambda kv: -kv[1])[:8]),
                "daily_moves_gt_50pct": outliers, "nonpositive_price_rows": nonpos,
                "funding_nonzero_share_median": float(np.median(fund_cov))})
    delisted = [s.replace("USDT", "") for s, m in listing.items() if m["klines"][-1] < "2026-10" and m["klines"][0] < "2024-07"]
    rep["delisted_before_2026_10"] = len(delisted)
    for name, (a, b) in (("development", DEV), ("validation", VAL)):
        m = mem[(mem.index >= a) & (mem.index < b)]
        ever = m.any()
        ev = list(ever[ever].index)
        died = [s for s in ev if close[s].last_valid_index() is not None and close[s].last_valid_index() < b - pd.Timedelta("2D")]
        adv = p["adv"].where(m)[(p["adv"].index >= a) & (p["adv"].index < b)]
        rep[name] = {"median_members": float(m.sum(axis=1).median()), "min_members": int(m.sum(axis=1).min()),
                     "first_day_with_20_members": str(m.index[(m.sum(axis=1) >= 20).to_numpy()][0].date())
                     if (m.sum(axis=1) >= 20).any() else None,
                     "ever_member": len(ev), "members_delisted_in_period": len(died), "examples_delisted": died[:12],
                     "member_adv_median_usd": float(np.nanmedian(adv.to_numpy())),
                     "member_adv_p10_usd": float(np.nanpercentile(adv.to_numpy()[np.isfinite(adv.to_numpy())], 10))}
    spot = spot_listing()
    have_spot = {s.replace("USDT", "") for s in spot}
    dev_members = rep["development"]["ever_member"]
    rep["members_with_spot_pair_dev"] = int(sum(1 for s in mem.columns if mem[s][(mem.index >= DEV[0]) & (mem.index < DEV[1])].any() and s in have_spot))
    rep["dev_members_total"] = dev_members
    return rep, p


def velocity_layer(p_binance: dict) -> dict:
    from ..data.sources.binance_vision import BinanceVision
    cache = ROOT / "data_cache" / "velocity"
    markets = json.loads((cache / "markets.json").read_text())
    rep: dict = {"markets": [], "note": "Velocity history starts July 2026: no overlap with development or validation"}
    bv = BinanceVision("futures", pause=0.0)
    for m in markets:
        sym = m["symbol"]
        base = m.get("baseAsset") or sym.split("-")[0]
        c = pd.read_csv(cache / f"candles_D_{sym}.csv", index_col=0)
        c.index = pd.to_datetime(c.index, utc=True)
        f = pd.read_csv(cache / f"funding_{sym}.csv", index_col=0)
        f.index = pd.to_datetime(f.index, utc=True, format="mixed")
        row = {"symbol": sym, "first_day": str(c.index[0].date()), "days": int(len(c)),
               "taker_fee_bps": float(m["fees"]["taker"]) * 1e4, "maker_fee_bps": float(m["fees"]["maker"]) * 1e4,
               "max_leverage": m["limits"]["leverage"]["max"],
               "velocity_daily_volume_median_usd": float(c["quoteVolume"].median()),
               "velocity_daily_volume_p90_usd": float(c["quoteVolume"].quantile(0.9)),
               "velocity_oi_long_base": float(m["openInterest"]["long"]),
               "velocity_funding_annual_mean": float(f["hourly_rate"].mean() * 24 * 365),
               "max_order_at_2pct_of_velocity_adv_usd": float(0.02 * c["quoteVolume"].median())}
        start, end = c.index[0], pd.Timestamp("2026-11-01", tz="UTC")
        try:
            k = bv.ohlcv(f"{base}USDT", "1d", start, end)
            fb = bv.funding(f"{base}USDT", start, end)
        except Exception as exc:  # pragma: no cover - network
            k, fb = pd.DataFrame(), pd.DataFrame()
            row["binance_error"] = str(exc)[:120]
        if len(k):
            both = pd.concat([c["oracleClose"], k["close"]], axis=1, join="inner").dropna()
            row["binance_daily_volume_median_usd"] = float(k["quote_volume"].median())
            row["volume_ratio_velocity_to_binance"] = row["velocity_daily_volume_median_usd"] / row["binance_daily_volume_median_usd"]
            row["price_abs_diff_median_pct"] = float(((both.iloc[:, 0] / both.iloc[:, 1]) - 1).abs().median() * 100)
            row["daily_return_corr"] = float(both.pct_change().corr().iloc[0, 1])
        if len(fb):
            fb = fb[(fb.index >= start) & (fb.index < end)]
            hours = (fb.index[-1] - fb.index[0]).total_seconds() / 3600 if len(fb) > 1 else np.nan
            row["binance_funding_annual_mean"] = float(fb["funding_rate"].sum() / hours * 24 * 365) if hours else None
            fv = f[(f.index >= start) & (f.index < end)]["hourly_rate"]
            row["velocity_funding_annual_mean_same_window"] = float(fv.mean() * 24 * 365)
        rep["markets"].append(row)
    syms = {r["symbol"].split("-")[0] for r in rep["markets"]}
    mem = p_binance["members"]
    val_members = set(mem.columns[mem[(mem.index >= VAL[0]) & (mem.index < VAL[1])].any()])
    rep["overlap_with_binance_val_members"] = sorted(syms & val_members)
    rep["binance_val_members_not_on_velocity"] = len(val_members - syms)
    return rep


def run() -> dict:
    stress = stress_days()
    b, p = binance_layer()
    v = velocity_layer(p)
    out = {"stress": {k: {kk: vv for kk, vv in val.items() if kk != "stress_days"} for k, val in stress.items()},
           "binance": b, "velocity": v}
    (OUT / "fase_d_datakwaliteit.json").write_text(json.dumps(out, indent=1, default=str))
    return out


if __name__ == "__main__":
    print(json.dumps(run(), indent=1, default=str))
