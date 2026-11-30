"""Final review, part B/C: validate forward_eval's extraction, trade count, missing-bar count, daily returns and
hard-stop reconstruction on REAL historical market data, without forward observations.

Data: local cache data_cache/binance_spot_{BTC,ETH,SOL}USDT_4h.csv, truncated to < 2023-01-01 (development split;
no validation / holdout / forward data is used). A PSEUDO start (2022-06-30 20:00 UTC) replaces the registration
time on an in-memory COPY of the entry; the league, the spec and the protocol are not modified. Nothing is
reported about performance (only parity / counts). Writes review_realdata_results.json."""

from __future__ import annotations

import copy
import dataclasses
import json
import sys
from pathlib import Path

import numpy as np
import pandas as pd

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT))
from crypto_ai.core import venue as V  # noqa: E402
from crypto_ai import orchestrator as O  # noqa: E402
from crypto_ai.research import forward_eval as FE, league  # noqa: E402

DEV_END = pd.Timestamp("2023-01-01", tz="UTC")
PSEUDO = "2022-06-30 20:00:00+00:00"
OUT = Path(__file__).parent / "review_realdata_results.json"


def load():
    H = {}
    for s in ("BTC", "ETH", "SOL"):
        df = pd.read_csv(ROOT / "data_cache" / f"binance_spot_{s}USDT_4h.csv")
        df.index = pd.to_datetime(df["timestamp"], utc=True)
        df = df[df.index < DEV_END][["open", "high", "low", "close", "volume"]]
        assert df.index.max() < DEV_END
        H[s] = df[~df.index.duplicated(keep="last")].sort_index()
    return H


def independent_fills(entry, H):
    """Count fills with a log independent of venue.trades: wrap SimSpotVenue.rebalance and stamp each fill with the
    timestamp of the orchestrator step in progress."""
    log, cur = [], {"ts": None}
    orig_reb, orig_step = V.SimSpotVenue.rebalance, O.Orchestrator._step

    def reb(self, *a, **k):
        r = orig_reb(self, *a, **k)
        if r is not None:
            log.append(cur["ts"])
        return r

    def step(self, book, hist, ts, trade=True):
        cur["ts"] = pd.Timestamp(ts)
        return orig_step(self, book, hist, ts, trade)

    V.SimSpotVenue.rebalance, O.Orchestrator._step = reb, step
    try:
        league.engine_run(entry, H)
    finally:
        V.SimSpotVenue.rebalance, O.Orchestrator._step = orig_reb, orig_step
    return log


def independent_missing(H, first, end):
    grid = pd.date_range(first, end - pd.Timedelta(hours=4), freq="4h", tz="UTC")
    return sum(len(grid) - int(H[s].index[H[s]["close"].notna()].isin(grid).sum()) for s in H), 3 * len(grid)


def main():
    res = {"pseudo_start": PSEUDO, "data_end_exclusive": str(DEV_END)}
    H = load()
    res["bars"] = {s: [str(H[s].index.min()), str(H[s].index.max()), len(H[s])] for s in H}
    base = {e.name: e for e in league.load_league()}[FE.CANDIDATE]
    e = dataclasses.replace(base, registered_at=PSEUDO)          # in-memory copy; league untouched

    # B1 equity parity and B2 trade count
    a = league.engine_run(e, H)
    b = FE._extract(e, H)
    res["parity_max_abs_equity_diff"] = float(np.max(np.abs(a["equity"].to_numpy() - b["equity"].to_numpy())))
    log = independent_fills(e, H)
    res["trades"] = {"forward_eval": b["trades_forward"], "independent_fill_log_after_start": sum(1 for t in log if t > pd.Timestamp(PSEUDO)),
                     "fills_before_start": sum(1 for t in log if t <= pd.Timestamp(PSEUDO)), "engine_run_traded_notional": a["traded"]}

    # B3 missing bars on real data (FE.FIRST_DAY re-pointed to the pseudo window, review only)
    first = pd.Timestamp("2022-07-01", tz="UTC")
    orig_first = FE.FIRST_DAY
    FE.FIRST_DAY = "2022-07-01"
    try:
        mb = FE.missing_bar_share(H, DEV_END)
    finally:
        FE.FIRST_DAY = orig_first
    im, ie = independent_missing(H, first, DEV_END)
    res["missing_bars"] = {"forward_eval": {k: mb[k] for k in ("expected", "present", "missing", "share")},
                           "independent": {"missing": im, "expected": ie},
                           "per_symbol": mb["per_symbol"]}
    # whole-day gaps in the portfolio equity index (days without any bar) in the window
    eqf = b["equity"][b["equity"].index > pd.Timestamp(PSEUDO)]
    days = pd.date_range(first, DEV_END - pd.Timedelta(days=1), freq="D", tz="UTC")
    res["days_without_any_bar"] = int((~days.isin(eqf.index.floor("D").unique())).sum())

    # B4 daily returns on real equity (structure only)
    orig_start = FE.START
    FE.START = PSEUDO
    try:
        d = FE.daily_returns(b["equity"])
        res["daily_returns"] = {"T_obs": int(len(d)), "first": str(d.index.min()), "last": str(d.index.max()),
                                "zero_return_days_share": float((d.abs() < 1e-12).mean()),
                                "acf1_rounded": round(float(FE.autocorr(d.to_numpy(), 1)[0]), 2)}
        # C damage reconstruction vs engine flag at the registered 25% (expected: no trigger in this window)
        dmg = FE.damage_check(b["equity"], b["initial_cash"], b["halted_bars"])
        res["damage_25"] = {k: dmg[k] for k in ("triggered", "consistent", "first_bar_drawdown", "first_bar_engine_halt")}
        # provoked halts (review only): copy of the spec with lower halt thresholds; compare engine flag and
        # reconstruction at the same threshold
        prov = {}
        for thr in (0.02, 0.03, 0.05, 0.08):
            spec = copy.deepcopy(base.spec)
            spec.setdefault("config", {}).setdefault("risk", {})["halt_drawdown"] = thr
            ep = dataclasses.replace(base, registered_at=PSEUDO, spec=spec)
            x = FE._extract(ep, H)
            orig_h = FE.HARM_DRAWDOWN
            FE.HARM_DRAWDOWN = thr
            try:
                dm = FE.damage_check(x["equity"], x["initial_cash"], x["halted_bars"])
            finally:
                FE.HARM_DRAWDOWN = orig_h
            eq = x["equity"]
            ath = np.maximum.accumulate(np.maximum(eq.to_numpy(), x["initial_cash"]))
            prov[str(thr)] = {"engine_first_halt": dm["first_bar_engine_halt"], "reconstructed_first": dm["first_bar_drawdown"],
                              "consistent": dm["consistent"], "max_dd_post_trade_path": float((1 - eq.to_numpy() / ath)[eq.index > pd.Timestamp(PSEUDO)].max())}
        res["provoked_halts_review_only"] = prov
    finally:
        FE.START = orig_start
    OUT.write_text(json.dumps(res, indent=1, default=str))
    print(json.dumps(res, indent=1, default=str))


if __name__ == "__main__":
    main()
