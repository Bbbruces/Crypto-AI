"""Phase D research modules: cost model, neutrality, funding sign, delisting, ADV cap, causality."""

import math

import numpy as np
import pandas as pd
import pytest

from crypto_ai.research.costs import CostModel
from crypto_ai.research.phase_d_sources import carry_v2, pairs_weights, select_pairs
from crypto_ai.research.xs_ls import LSConfig, beta_hedge, quintile_ls, rolling_beta, segment_ls, simulate_ls, summary

N, A = 400, 12
IDX = pd.date_range("2021-01-01", periods=N, freq="D", tz="UTC")
NAMES = ["BTC", "ETH"] + [f"T{i}" for i in range(A - 2)]


def _market(seed=0, drift=None):
    rng = np.random.default_rng(seed)
    mkt = rng.normal(0, 0.03, N)
    beta = np.linspace(0.6, 1.6, A)
    r = np.outer(mkt, beta) + rng.normal(0, 0.02, (N, A))
    close = pd.DataFrame(100 * np.exp(np.cumsum(r, axis=0)), index=IDX, columns=NAMES)
    adv = pd.DataFrame(5e7, index=IDX, columns=NAMES)
    sig = pd.DataFrame(0.04, index=IDX, columns=NAMES)
    mem = pd.DataFrame(True, index=IDX, columns=NAMES)
    return close, adv, sig, mem


# ---- cost model -----------------------------------------------------------------------------------
def test_cost_model_formula_and_cap():
    c = CostModel()
    assert c.cost(10_000, 5e7, 0.04) == pytest.approx(10_000 * (5e-4 + 2e-4 + 0.04 * math.sqrt(10_000 / 5e7)))
    assert c.cost(10_000, 5e7, 0.04, spot=True) == pytest.approx(10_000 * (10e-4 + 2e-4 + 0.04 * math.sqrt(2e-4)))
    assert c.cap(1_500_000, 5e7) == (1_000_000, True)            # 2% of ADV
    assert c.cap(-500, 5e7) == (-500, False)
    assert c.cap(1000, 0) == (0.0, True) and c.cap(1000, float("nan"))[0] == 0.0
    assert "sqrt" in c.describe()["formula"]


# ---- neutrality -------------------------------------------------------------------------------------
def test_quintile_legs_are_dollar_neutral_and_members_only():
    close, adv, sig, mem = _market()
    mem.iloc[:, -1] = False                                     # one non-member
    score = close.pct_change(14, fill_method=None)
    W = quintile_ls(score, mem)
    live = W.abs().sum(axis=1) > 0
    assert np.allclose(W[live].clip(lower=0).sum(axis=1), 0.5) and np.allclose(W[live].clip(upper=0).sum(axis=1), -0.5)
    assert np.allclose(W[live].sum(axis=1), 0.0)
    assert (W[NAMES[-1]] == 0).all()


def test_simulated_sleeve_is_dollar_neutral_but_not_beta_neutral():
    close, adv, sig, mem = _market(1)
    W = quintile_ls(close.pct_change(28, fill_method=None), mem)
    ret = close.pct_change(fill_method=None)
    betas = rolling_beta(ret, ret["BTC"])
    res = simulate_ls(W, close, adv, sig, btc_beta=betas, cfg=LSConfig(target_vol=None), start=IDX[60])
    reb = res.index[60::7]
    assert res.loc[reb, "net_exposure"].abs().max() < 1e-9          # dollar neutral at every rebalance
    # gross 1.0 up to the costs just paid from equity (weights are relative to post-cost equity)
    assert np.allclose(res.loc[reb, "gross_exposure"], 1.0, atol=5e-3)
    assert res["ex_ante_beta"].abs().mean() > 0.05                    # ... yet not beta neutral
    Wh = beta_hedge(W, betas)
    res_h = simulate_ls(Wh, close, adv, sig, btc_beta=betas, cfg=LSConfig(target_vol=None), start=IDX[60])
    assert res_h.loc[reb, "ex_ante_beta"].abs().max() < 1e-6          # beta hedge: ex-ante beta 0
    assert res_h.loc[reb, "net_exposure"].abs().mean() > 0.01         # ... but no longer dollar neutral


def test_segment_ls_neutral():
    close, adv, sig, mem = _market(2)
    lab = pd.DataFrame([["major", "major"] + ["alt"] * (A - 2)] * N, index=IDX, columns=NAMES)
    W = segment_ls(lab, close, mem, 28)
    live = W.abs().sum(axis=1) > 0
    assert live.sum() > 300 and np.allclose(W[live].sum(axis=1), 0) and np.allclose(W[live].abs().sum(axis=1), 1.0)


# ---- funding, delisting, ADV cap, vol scaling -------------------------------------------------------
def test_funding_sign_long_pays_short_receives():
    close = pd.DataFrame(100.0, index=IDX[:10], columns=["A", "B"])
    W = pd.DataFrame({"A": 0.5, "B": -0.5}, index=close.index)
    fund = pd.DataFrame({"A": 0.001, "B": 0.001}, index=close.index)
    res = simulate_ls(W, close, close * 0 + 1e9, close * 0, funding=fund,
                      cfg=LSConfig(target_vol=None, rebalance_every=1000, costs=CostModel(0, 0, 0, 0)))
    assert res["funding"].iloc[1:].abs().max() == pytest.approx(0.0, abs=1e-15)  # +0.5*f -0.5*f = 0
    W2 = pd.DataFrame({"A": 0.0, "B": -1.0}, index=close.index)
    res2 = simulate_ls(W2, close, close * 0 + 1e9, close * 0, funding=fund,
                       cfg=LSConfig(target_vol=None, rebalance_every=1000, costs=CostModel(0, 0, 0, 0)))
    assert res2["funding"].iloc[1] == pytest.approx(0.001)              # short receives positive funding


def test_delisting_forces_exit_with_haircut():
    close, adv, sig, mem = _market(3)
    W = pd.DataFrame(0.0, index=IDX, columns=NAMES)
    W["T5"], W["T6"] = 0.5, -0.5
    close.loc[IDX[200]:, "T5"] = np.nan
    res = simulate_ls(W, close, adv, sig, cfg=LSConfig(target_vol=None, rebalance_every=1000, costs=CostModel(0, 0, 0, 0)))
    assert res.loc[IDX[200]:IDX[201], "delist_loss"].sum() == 0          # first missing days: just a gap
    assert res.loc[IDX[202], "delist_loss"] < 0                         # third missing day: delisted
    assert res.loc[IDX[202]:, "n_long"].max() == 0


def test_one_day_data_gap_is_not_a_delisting_and_the_move_is_caught_up():
    close, adv, sig, mem = _market(7)
    W = pd.DataFrame(0.0, index=IDX, columns=NAMES)
    W["T5"] = 1.0
    gap = close.copy()
    gap.loc[IDX[150], "T5"] = np.nan
    cfg = LSConfig(target_vol=None, rebalance_every=1000, costs=CostModel(0, 0, 0, 0))
    a = simulate_ls(W, close, adv, sig, cfg=cfg)
    b = simulate_ls(W, gap, adv, sig, cfg=cfg)
    assert b["delist_loss"].sum() == 0 and b.loc[IDX[150], "ret"] == 0.0
    assert (1 + b["ret"]).prod() == pytest.approx((1 + a["ret"]).prod(), rel=1e-12)   # same end result


def test_orders_never_exceed_the_adv_cap():
    close, adv, sig, mem = _market(4)
    adv.loc[:, "T3"] = 1e5                                             # thin: 2% = $2,000
    W = quintile_ls(close.pct_change(7, fill_method=None), mem)
    res = simulate_ls(W, close, adv, sig, cfg=LSConfig(target_vol=None), start=IDX[30])
    assert res["order_pct_adv_max"].max() <= 0.02 + 1e-12
    assert res["capped"].sum() > 0 and summary(res)["capped_share"] > 0


def test_vol_scaling_uses_only_past_returns():
    close, adv, sig, mem = _market(5)
    W = quintile_ls(close.pct_change(14, fill_method=None), mem)
    a = simulate_ls(W, close, adv, sig, cfg=LSConfig(), start=IDX[30])
    c2 = close.copy()
    c2.iloc[251:] *= np.exp(np.cumsum(np.random.default_rng(9).normal(0, 0.1, (N - 251, A)), axis=0))
    b = simulate_ls(quintile_ls(c2.pct_change(14, fill_method=None), mem), c2, adv, sig, cfg=LSConfig(), start=IDX[30])
    pd.testing.assert_frame_equal(a.iloc[:251], b.iloc[:251])


# ---- pairs and carry ------------------------------------------------------------------------------------
def test_pairs_chosen_on_formation_only_and_dollar_neutral():
    close, adv, sig, mem = _market(6)
    W1, log1 = pairs_weights(close, mem, adv, "distance", IDX[200], formation=180, trading=30, n_pairs=4)
    c2 = close.copy()
    c2.iloc[200:] *= 1.7 ** np.arange(A)                               # rewrite everything after formation
    W2, log2 = pairs_weights(c2, mem, adv, "distance", IDX[200], formation=180, trading=30, n_pairs=4)
    assert log1[0]["pairs"] == log2[0]["pairs"]
    assert np.allclose(W1.sum(axis=1), 0.0)
    assert select_pairs(np.log(close.iloc[:180]), [NAMES], "coint", 3) is not None


def test_carry_v2_entry_rule_funding_and_liquidation():
    idx = IDX[:60]
    perp = pd.DataFrame({"A": 100.0}, index=idx)
    spot = perp.copy()
    fund = pd.DataFrame({"A": 0.0}, index=idx)
    fund.iloc[10:40] = 0.003                                          # 2.1% per week >> 2 x round trip
    fund.iloc[40:] = -0.001                                           # then negative: exit once the 7-day sum < 0
    mem = pd.DataFrame(True, index=idx, columns=["A"])
    adv = pd.DataFrame(1e9, index=idx, columns=["A"])
    sig = pd.DataFrame(0.0, index=idx, columns=["A"])
    res = carry_v2(perp, spot, fund, mem, perp, adv, sig, CostModel(), idx[0], max_positions=1)
    # 7-day funding passes 2 x round trip (fees + spreads, both legs, in and out = 0.76%) on day 12
    assert res["positions"].iloc[:10].max() == 0 and res["positions"].iloc[13] == 1
    assert res["funding"].iloc[20] > 0                                 # short perp receives positive funding
    assert res["positions"].iloc[-1] == 0                              # exits when 7-day funding turns negative
    assert res["positions"].iloc[42] == 1                              # ... not before
    high = perp.copy()
    high.iloc[25] = 150.0                                              # +50% wick: liquidation at +45%
    res2 = carry_v2(perp, spot, fund, mem, high, adv, sig, CostModel(), idx[0], max_positions=1)
    assert res2["liquidations"].sum() >= 1


def test_market_wide_gap_is_a_data_outage_not_a_delisting():
    close, adv, sig, mem = _market(8)
    W = pd.DataFrame(0.0, index=IDX, columns=NAMES)
    W["T5"], W["T6"] = 0.5, -0.5
    gap = close.copy()
    gap.loc[IDX[150]:IDX[153], :] = np.nan                    # 4 days, every asset: exchange data outage
    cfg = LSConfig(target_vol=None, rebalance_every=1000, costs=CostModel(0, 0, 0, 0))
    a, b = simulate_ls(W, close, adv, sig, cfg=cfg), simulate_ls(W, gap, adv, sig, cfg=cfg)
    assert b["delist_loss"].sum() == 0 and b.loc[IDX[150], "data_outage"]
    assert b.loc[IDX[150]:IDX[153], "missing_held"].min() == 2
    assert (1 + b["ret"]).prod() == pytest.approx((1 + a["ret"]).prod(), rel=1e-9)   # move booked on return
    solo = close.copy()
    solo.loc[IDX[150]:IDX[153], "T5"] = np.nan                  # the same 4 days for ONE asset: delisting
    assert simulate_ls(W, solo, adv, sig, cfg=cfg)["delist_loss"].sum() < 0


def test_no_signal_or_trade_on_a_stale_price():
    close, adv, sig, mem = _market(9)
    gap = close.copy()
    gap.loc[IDX[100], "T4"] = np.nan
    score = gap.pct_change(7, fill_method=None)
    assert np.isnan(score.loc[IDX[100], "T4"]) and np.isnan(score.loc[IDX[107], "T4"])   # gap day and lag day
    W = quintile_ls(score, mem)
    assert W.loc[IDX[100], "T4"] == 0 and W.loc[IDX[107], "T4"] == 0                     # not ranked
    held = pd.DataFrame(0.0, index=IDX, columns=NAMES)
    held["T4"] = 0.5
    held.loc[IDX[100]:, "T4"] = 0.0                                                    # wants to exit ON the gap day
    res = simulate_ls(held, gap, adv, sig, cfg=LSConfig(target_vol=None, rebalance_every=1, costs=CostModel(0, 0, 0, 0)))
    assert res.loc[IDX[100], "n_long"] == 1                    # no trade at a stale price
    assert res.loc[IDX[101], "n_long"] == 0                    # exits when a real price is back


def test_catchup_returns_book_the_gap_on_return_but_never_on_the_gap_day():
    from crypto_ai.research.xs_ls import catchup_returns
    c = pd.DataFrame({"A": [100.0, np.nan, np.nan, 121.0, 133.1]}, index=IDX[:5])
    r = catchup_returns(c)["A"]
    assert np.isnan(r.iloc[1]) and np.isnan(r.iloc[2])
    assert r.iloc[3] == pytest.approx(0.21) and r.iloc[4] == pytest.approx(0.10)
    long_gap = pd.DataFrame({"A": [100.0] + [np.nan] * 8 + [150.0]}, index=IDX[:10])
    assert np.isnan(catchup_returns(long_gap, max_gap=5)["A"].iloc[-1])     # no catch-up over long gaps


def test_partial_simultaneous_gap_like_feb_2022_is_an_outage():
    close, adv, sig, mem = _market(10)
    W = pd.DataFrame(0.0, index=IDX, columns=NAMES)
    W["T5"], W["T6"] = 0.5, -0.5
    gap = close.copy()
    gap.loc[IDX[150]:IDX[152], NAMES[2:7]] = np.nan          # 3 days, 5 of 12 assets (~40%), like 26-28 Feb 2022
    cfg = LSConfig(target_vol=None, rebalance_every=1000, costs=CostModel(0, 0, 0, 0))
    b = simulate_ls(W, gap, adv, sig, cfg=cfg)
    assert b["delist_loss"].sum() == 0 and b.loc[IDX[150]:IDX[152], "data_outage"].all()
    a = simulate_ls(W, close, adv, sig, cfg=cfg)
    assert (1 + b["ret"]).prod() == pytest.approx((1 + a["ret"]).prod(), rel=1e-9)
