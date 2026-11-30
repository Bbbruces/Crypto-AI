"""Final review, part B/C (2): structure of the frozen candidate's daily returns on the whole development split
(pseudo start 2018-06-30 20:00 UTC, data < 2023-01-01 only), per calendar year: trades, share of zero-return days,
ACF(1), excess kurtosis - the features the type-I calibration must cover. NO performance metric is reported.
Plus provoked hard stops (copy of the spec with lower halt thresholds, review only) to compare the engine flag
with the reconstructed path. Writes review_realdata2_results.json."""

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
sys.path.insert(0, str(Path(__file__).resolve().parent))
from crypto_ai.research import forward_eval as FE, league  # noqa: E402
from review_realdata import load, independent_fills  # noqa: E402

PSEUDO = "2018-06-30 20:00:00+00:00"
OUT = Path(__file__).parent / "review_realdata2_results.json"


def main():
    H = load()
    base = {e.name: e for e in league.load_league()}[FE.CANDIDATE]
    e = dataclasses.replace(base, registered_at=PSEUDO)
    x = FE._extract(e, H)
    log = independent_fills(e, H)
    orig = FE.START
    FE.START = PSEUDO
    try:
        d = FE.daily_returns(x["equity"])
    finally:
        FE.START = orig
    fills = pd.Series(1, index=pd.DatetimeIndex([t for t in log if t > pd.Timestamp(PSEUDO)]))
    per_year = {}
    for y in range(2018, 2023):
        dy = d[d.index.year == y]
        nz = dy[dy.abs() > 1e-12]
        r = dy.to_numpy()
        e_ = r - r.mean()
        acf = float(e_[1:] @ e_[:-1] / (e_ @ e_)) if (e_ @ e_) > 0 else float("nan")
        kurt = float(((nz - nz.mean()) ** 4).mean() / nz.var(ddof=0) ** 2 - 3) if len(nz) > 10 else float("nan")
        per_year[str(y)] = {"days": int(len(dy)), "zero_return_share": float((dy.abs() < 1e-12).mean()),
                            "trades": int((fills.index.year == y).sum()), "acf1": acf, "excess_kurtosis_nonzero_days": kurt}
    res = {"pseudo_start": PSEUDO, "T_obs": int(len(d)), "trades_total_forward_eval": x["trades_forward"],
           "trades_total_independent": int(len(fills)), "per_year": per_year,
           "acf_lags_1_5_all": FE.autocorr(d.to_numpy()), "zero_return_share_all": float((d.abs() < 1e-12).mean()),
           "lr_var_ratio_all": FE.hac_z(d.to_numpy())["lr_var_ratio"]}
    # rolling 365-day windows: how often would the 30-trade floor and an ACF(1) > 0.3 bind?
    roll = []
    for start in pd.date_range("2018-07-01", "2021-12-31", freq="30D", tz="UTC"):
        end = start + pd.Timedelta(days=365)
        w = d[(d.index >= start) & (d.index < end)].to_numpy()
        ee = w - w.mean()
        roll.append({"start": str(start.date()), "trades": int(((fills.index >= start) & (fills.index < end)).sum()),
                     "acf1": float(ee[1:] @ ee[:-1] / (ee @ ee)) if (ee @ ee) > 0 else float("nan"),
                     "zero_share": float((np.abs(w) < 1e-12).mean())})
    res["rolling_365d"] = {"n_windows": len(roll), "share_trades_lt_30": float(np.mean([r["trades"] < 30 for r in roll])),
                           "share_abs_acf1_gt_030": float(np.mean([abs(r["acf1"]) > 0.30 for r in roll])),
                           "share_acf1_gt_030": float(np.mean([r["acf1"] > 0.30 for r in roll])),
                           "zero_share_range": [min(r["zero_share"] for r in roll), max(r["zero_share"] for r in roll)],
                           "trades_range": [min(r["trades"] for r in roll), max(r["trades"] for r in roll)]}
    # provoked halts (review only)
    eq = x["equity"]
    ath = np.maximum.accumulate(np.maximum(eq.to_numpy(), x["initial_cash"]))
    maxdd = float((1 - eq.to_numpy() / ath)[eq.index > pd.Timestamp(PSEUDO)].max())
    res["max_dd_registered_path_rounded"] = round(maxdd, 3)
    prov = {}
    for thr in sorted({round(maxdd * f, 4) for f in (0.3, 0.5, 0.7, 0.9)}):
        spec = copy.deepcopy(base.spec)
        spec.setdefault("config", {}).setdefault("risk", {})["halt_drawdown"] = thr
        xp = FE._extract(dataclasses.replace(base, registered_at=PSEUDO, spec=spec), H)
        oh, os_ = FE.HARM_DRAWDOWN, FE.START
        FE.HARM_DRAWDOWN, FE.START = thr, PSEUDO
        try:
            dm = FE.damage_check(xp["equity"], xp["initial_cash"], xp["halted_bars"])
        finally:
            FE.HARM_DRAWDOWN, FE.START = oh, os_
        eqp = xp["equity"]
        athp = np.maximum.accumulate(np.maximum(eqp.to_numpy(), xp["initial_cash"]))
        ddp = pd.Series(1 - eqp.to_numpy() / athp, index=eqp.index)
        first_e = dm["first_bar_engine_halt"]
        prov[str(thr)] = {"engine_first_halt": first_e, "reconstructed_first": dm["first_bar_drawdown"],
                          "consistent": dm["consistent"],
                          "post_trade_dd_at_engine_halt_bar": None if first_e is None else float(ddp.loc[pd.Timestamp(first_e)]),
                          "max_post_trade_dd_after_halt": None if first_e is None else float(ddp[ddp.index >= pd.Timestamp(first_e)].max())}
    res["provoked_halts_review_only"] = prov
    OUT.write_text(json.dumps(res, indent=1, default=str))
    print(json.dumps(res, indent=1, default=str))


if __name__ == "__main__":
    main()
