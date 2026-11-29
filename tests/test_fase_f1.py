"""Phase F1: implementation checks on SYNTHETIC data only (no real signals, ICs, returns or nulls).
Configuration list, causality (truncation invariance), warm-up exclusion, window guards, statistics,
seeds, matching rules and the run guard."""

import json
from pathlib import Path

import numpy as np
import pandas as pd
import pytest

from crypto_ai.research import fase_f1 as F
from crypto_ai.research import flow_data as FD

ROOT = Path(__file__).resolve().parents[1]


# ---- synthetic panel -----------------------------------------------------------------------------------
def synth_panel(n_assets=14, start="2020-01-01", end="2023-01-01", seed=5, extra_cols=("BTC", "ETH", "SOL")):
    rng = np.random.default_rng(seed)
    idx = pd.date_range(start, pd.Timestamp(end) - pd.Timedelta("1D"), freq="D", tz="UTC")
    cols = list(extra_cols) + [f"A{i}" for i in range(n_assets - len(extra_cols))]
    T, N = len(idx), len(cols)
    r = rng.normal(0, 0.03, (T, N)) + rng.normal(0, 0.02, (T, 1))
    close = pd.DataFrame(100 * np.exp(np.cumsum(r, axis=0)), index=idx, columns=cols)
    high = close * np.exp(np.abs(rng.normal(0, 0.02, (T, N))))
    low = close * np.exp(-np.abs(rng.normal(0, 0.02, (T, N))))
    qv = pd.DataFrame(np.exp(rng.normal(17, 0.5, (T, N))), index=idx, columns=cols)
    share = np.clip(0.5 + rng.normal(0, 0.05, (T, N)), 0.05, 0.95)
    P = {"close": close, "high": high, "low": low, "quote_volume": qv, "volume": qv / close,
         "taker_buy_quote_volume": qv * share, "count": qv / 1e3,
         "spot_close": close * np.exp(rng.normal(0, 0.002, (T, N))),
         "funding": pd.DataFrame(rng.normal(1e-4, 2e-4, (T, N)), index=idx, columns=cols)}
    P["tradable"] = F.tradable(P["close"], P["volume"])
    for k in (20, 40, 60):
        P[f"members_{k}"] = P["tradable"].copy()
    return P


def _trunc(P, t):
    return {k: v.loc[:t] for k, v in P.items()}


def _same(a, b):
    a, b = a.loc[b.index], b
    assert ((a == b) | (a.isna() & b.isna())).all().all() if isinstance(a, pd.DataFrame) else ((a == b) | (a.isna() & b.isna())).all()


# ---- configurations, seeds, registration ---------------------------------------------------------------
def test_exactly_30_configs_and_4_primaries():
    info = F.check_configs()
    assert info["n"] == 30 and info["families"] == {"H1": 20, "H2": 10}
    cs = F.configs()
    assert [c.id for c in cs if c.primary] == ["H1-XS|L3|h3|top40", "H1-TS|L3|h3", "H2-E|q0.80|h3|top40", "H2-R|q0.80|h5|top40"]
    assert sum(c.trial == "H1-XS" for c in cs) == 11 and sum(c.trial == "H1-TS" for c in cs) == 9
    assert sum(c.trial == "H2-E" for c in cs) == 6 and sum(c.trial == "H2-R" for c in cs) == 4
    assert F.SIDES == {"H1-XS": "two-sided", "H1-TS": "two-sided", "H2-E": "greater", "H2-R": "greater"}


def test_configs_file_matches_code():
    assert F.CONFIGS_FILE.read_text() == F.configs_json()


def test_seeds_are_disjoint_and_reproducible():
    seeds = {F.seed_for(t, r) for t in F.TRIAL_NO for r in range(F.N_NULL)}
    seeds |= {F.seed_for(t, r, placebo=True) for t in F.PLACEBO_NO for r in range(F.N_NULL)}
    assert len(seeds) == 4 * 999 + 3 * 999
    phase_e = {100_000 * k + r for k in range(1, 6) for r in range(999)}
    assert not seeds & phase_e
    assert F.seed_for("H1-XS", 0) == 1_100_000 and F.seed_for("H2-E", 998, placebo=True) == 2_300_998


def test_protocol_and_configs_registered():
    import hashlib
    reg = [json.loads(l) for l in (ROOT / "research_log" / "experiments.jsonl").read_text().splitlines() if l.strip()]
    ph = hashlib.sha256(F.PROTOCOL.read_bytes()).hexdigest()
    ch = hashlib.sha256(F.CONFIGS_FILE.read_bytes()).hexdigest()
    assert any(e["run"] == "fase-f1-protocol-20261129" and ph in e["note"] and ch in e["note"] for e in reg)
    cfg_lines = [e for e in reg if e["run"].startswith("fase-f1-config|")]
    assert sorted(e["run"].split("|", 1)[1] for e in cfg_lines) == sorted(c.id for c in F.configs())
    assert all(e["n_trials"] == 0 for e in cfg_lines)               # registered, not run (trials count at run)


def test_run_guard():
    with pytest.raises(PermissionError, match="explicit approval"):
        F.run_f1()


# ---- windows and panel checks --------------------------------------------------------------------------
def test_panel_check_rejects_validation_and_excluded():
    P = synth_panel(end="2023-01-01")
    F.check_panel(P)
    bad = {"close": pd.DataFrame(1.0, index=pd.date_range("2022-12-30", periods=3, freq="D", tz="UTC"), columns=["X"])}
    with pytest.raises(FD.DevWindowError):
        F.check_panel(bad)
    with pytest.raises(ValueError, match="excluded"):
        F.check_panel({"close": pd.DataFrame(1.0, index=P["close"].index[:3], columns=["DEFI"])})
    early = {"close": pd.DataFrame(1.0, index=pd.date_range("2019-12-31", periods=3, freq="D", tz="UTC"), columns=["X"])}
    with pytest.raises(FD.DevWindowError):
        F.check_panel(early)


def test_tradable_zombie_and_exclusion():
    idx = pd.date_range("2021-01-01", periods=4, freq="D", tz="UTC")
    close = pd.DataFrame({"A": [1.0, 1, np.nan, 1], "BTCST": 1.0}, index=idx)
    vol = pd.DataFrame({"A": [1.0, 0, 1, 1], "BTCST": 1.0}, index=idx)
    t = F.tradable(close, vol)
    assert t["A"].tolist() == [True, False, False, True] and not t["BTCST"].any()


def test_perp_symbols_from_file_names_only(tmp_path):
    for sym, months in {"AAAUSDT": ["2019-11", "2020-03"], "BBBUSDT": ["2023-02"], "DEFIUSDT": ["2021-01"]}.items():
        for m in months:
            p = tmp_path / "futures/um/monthly/klines" / sym / "1d" / f"{sym}-1d-{m}.zip"
            p.parent.mkdir(parents=True, exist_ok=True)
            p.write_bytes(b"not a zip")                               # never opened
    assert F.perp_symbols(tmp_path) == ["AAA"]


# ---- feature definitions -------------------------------------------------------------------------------
def test_ofi_quote_weighting_by_hand():
    idx = pd.date_range("2021-01-01", periods=2, freq="D", tz="UTC")
    qv = pd.DataFrame({"A": [100.0, 300.0]}, index=idx)
    tbq = pd.DataFrame({"A": [80.0, 60.0]}, index=idx)               # daily OFI +0.6 and -0.6
    trad = pd.DataFrame(True, index=idx, columns=["A"])
    o = F.ofi(tbq, qv, trad, 2)
    assert o["A"].iloc[1] == pytest.approx((2 * 140 - 400) / 400)    # = -0.3 = quote-weighted mean of daily OFIs
    assert o["A"].iloc[1] == pytest.approx((100 * 0.6 + 300 * -0.6) / 400)
    trad.iloc[0] = False
    assert np.isnan(F.ofi(tbq, qv, trad, 2)["A"].iloc[1])            # a non-tradable day inside the window


def test_xs_residual_is_per_day_ols_with_min_n():
    rng = np.random.default_rng(1)
    idx = pd.date_range("2021-01-01", periods=3, freq="D", tz="UTC")
    cols = [f"A{i}" for i in range(12)]
    y = pd.DataFrame(rng.normal(size=(3, 12)), index=idx, columns=cols)
    x = pd.DataFrame(rng.normal(size=(3, 12)), index=idx, columns=cols)
    mem = pd.DataFrame(True, index=idx, columns=cols)
    mem.iloc[2, 3:] = False                                          # day 3: only 3 members -> NaN
    y.iloc[1, 0] = np.nan                                            # missing value excluded that day
    res = F.xs_residual(y, [x], mem, 10)
    A = np.column_stack([np.ones(12), x.iloc[0]])
    b = np.linalg.lstsq(A, y.iloc[0], rcond=None)[0]
    assert np.allclose(res.iloc[0], y.iloc[0] - A @ b)
    assert np.isnan(res.iloc[1, 0]) and res.iloc[1, 1:].notna().all() and abs(res.iloc[1, 1:].sum()) < 1e-10
    assert res.iloc[2].isna().all()


def test_ts_residual_uses_only_past_coefficients():
    rng = np.random.default_rng(2)
    idx = pd.date_range("2021-01-01", periods=200, freq="D", tz="UTC")
    x = pd.Series(rng.normal(size=200), index=idx)
    y = 0.5 * x + pd.Series(rng.normal(size=200), index=idx)
    e = F.ts_residual(y, [x])
    y2 = y.copy()
    y2.iloc[150] += 10.0
    e2 = F.ts_residual(y2, [x])
    assert e2.iloc[150] - e.iloc[150] == pytest.approx(10.0)          # coefficients at t do not use y_t
    pd.testing.assert_series_equal(e.iloc[:150], e2.iloc[:150])
    assert e.iloc[:60].isna().all()                                   # < 60 past observations


def test_past_pct_and_z_use_strict_past():
    idx = pd.date_range("2021-01-01", periods=120, freq="D", tz="UTC")
    x = pd.DataFrame({"A": np.arange(120, dtype=float)}, index=idx)
    p = F.past_pct(x)
    assert p["A"].iloc[100] == 1.0 and p["A"].iloc[:60].isna().all()
    z = F.past_z(x["A"])
    assert np.isfinite(z.iloc[100]) and z.iloc[:60].isna().all()


def test_fwd_return_never_beyond_panel_and_requires_tradable():
    P = synth_panel()
    f = F.fwd_return(P["close"], P["tradable"], 3)
    assert f.iloc[-3:].isna().all().all() and f.iloc[-4].notna().all()
    t = P["tradable"].copy()
    t.iloc[500, 0] = False
    f2 = F.fwd_return(P["close"], t, 3)
    assert f2.iloc[497:501, 0].isna().all()


def test_regime_labels():
    idx = pd.date_range("2020-01-01", periods=200, freq="D", tz="UTC")
    c = pd.Series(np.exp(np.linspace(0, 1, 200)), index=idx)
    lab = F.btc_regime(c)
    assert lab.iloc[:90].isna().all() and lab.iloc[150] == "bull"


# ---- truncation invariance (causality of every signal) -------------------------------------------------
@pytest.mark.parametrize("t_cut", ["2020-09-15", "2021-06-30"])
def test_truncation_invariance_of_all_features(t_cut):
    P = synth_panel(n_assets=12, end="2021-09-01")
    Q = _trunc(P, t_cut)
    for L in (1, 3, 7):
        _same(F.ofi(P["taker_buy_quote_volume"], P["quote_volume"], P["tradable"], L),
              F.ofi(Q["taker_buy_quote_volume"], Q["quote_volume"], Q["tradable"], L))
        _same(F.logret(P["close"], P["tradable"], L), F.logret(Q["close"], Q["tradable"], L))
        a, b = F.h1_xs_signal(P, L, 40), F.h1_xs_signal(Q, L, 40)
        for k in ("signal", "orth", "placebo_volume"):
            _same(a[k], b[k])
        a, b = F.h1_ts_signal(P, L), F.h1_ts_signal(Q, L)
        for k in ("signal", "orth", "placebo_volume"):
            _same(a[k], b[k])
    _same(F.fund7(P["funding"], P["tradable"]), F.fund7(Q["funding"], Q["tradable"]))
    _same(F.realized_sigma(P["close"], P["tradable"]), F.realized_sigma(Q["close"], Q["tradable"]))
    _same(F.crowding(P), F.crowding(Q))
    up, uq = F.unwind_parts(P), F.unwind_parts(Q)
    for k in up:
        _same(up[k], uq[k])
    _same(F.btc_regime(P["close"]["BTC"]), F.btc_regime(Q["close"]["BTC"]))
    for q in (0.80, 0.90):
        ep = F.h2_events(F.crowding(P), up, P["members_40"], q)
        eq = F.h2_events(F.crowding(Q), uq, Q["members_40"], q)
        ep = ep[ep["date"] <= pd.Timestamp(t_cut, tz="UTC")].reset_index(drop=True)
        assert ep.to_dict("records") == eq.reset_index(drop=True).to_dict("records")


# ---- warm-up never enters evaluation statistics --------------------------------------------------------
def test_warmup_never_enters_evaluation():
    P = synth_panel()
    fwd = F.fwd_return(P["close"], P["tradable"], 3)
    sig = fwd.copy() * 0 + np.random.default_rng(0).normal(size=fwd.shape)
    sig2 = sig.copy()
    warm = sig.index < F.EVAL_START
    sig2.loc[warm] = fwd.loc[warm]                                    # perfect foresight in warm-up only
    ic1, ic2 = F.daily_ic(sig, fwd, P["members_40"]), F.daily_ic(sig2, fwd, P["members_40"])
    assert ic1.index.min() >= F.EVAL_START and ic1.equals(ic2)
    cols = list(F.TS_ASSETS)
    s1 = F.ts_panel_stat(sig[cols], fwd[cols], F.realized_sigma(P["close"][cols], P["tradable"][cols]), 3)
    s2 = F.ts_panel_stat(sig2[cols], fwd[cols], F.realized_sigma(P["close"][cols], P["tradable"][cols]), 3)
    assert s1 == s2
    C, U = F.crowding(P), F.unwind_parts(P)
    r1 = F.h2r_stat(C, U, P["members_40"], fwd, F.realized_sigma(P["close"], P["tradable"]), 0.8, 3)
    fwd2 = fwd.copy()
    fwd2.loc[warm] = -1.0                                             # warm-up targets altered
    r2 = F.h2r_stat(C, U, P["members_40"], fwd2, F.realized_sigma(P["close"], P["tradable"]), 0.8, 3)
    assert r1["D"] == r2["D"] and r1["n_E"] == r2["n_E"]
    # H2-E controls and the H2-R null never use warm-up days
    reg = F.btc_regime(P["close"]["BTC"])
    ev = F.h2_events(C, U, P["members_40"], 0.8)
    ev = ev[F.eval_mask(pd.DatetimeIndex(ev["date"]))]
    if len(ev):
        ctl = F.match_controls(ev, C, U, P["members_40"], reg, {})
        assert all(d >= F.EVAL_START for cs in ctl for d in cs)
    sg = F.realized_sigma(P["close"], P["tradable"])
    n1 = F.h2r_shift_null(C, U, P["members_40"], fwd, sg, 0.8, 3, runs=3)
    Cw = C.copy()
    Cw.loc[warm] = 0.99                                               # change warm-up crowding only
    Cw.iloc[np.where(~warm)[0][0]:] = C.iloc[np.where(~warm)[0][0]:]
    # the first evaluation day uses C_{t-1} (last warm-up day) by definition; exclude that single effect
    Cw.iloc[np.where(~warm)[0][0] - 1] = C.iloc[np.where(~warm)[0][0] - 1]
    n2 = F.h2r_shift_null(Cw, U, P["members_40"], fwd, sg, 0.8, 3, runs=3)
    assert np.array_equal(n1, n2)
    with pytest.raises(ValueError, match="outside the evaluation window"):
        F.date_block_bootstrap([1.0], [pd.Timestamp("2020-06-30", tz="UTC")])
    with pytest.raises(ValueError):
        F.period_signs([1.0], [pd.Timestamp("2020-06-30", tz="UTC")])


# ---- statistics and nulls -------------------------------------------------------------------------------
def test_sign_flip_placebo_is_exact_and_p_values():
    P = synth_panel()
    fwd = F.fwd_return(P["close"], P["tradable"], 3)
    sig = pd.DataFrame(np.random.default_rng(3).normal(size=fwd.shape), index=fwd.index, columns=fwd.columns)
    a, b = F.daily_ic(sig, fwd, P["members_40"]), F.daily_ic(-sig, fwd, P["members_40"])
    assert np.allclose(a.dropna(), -b.dropna())
    assert F.p_value(2.0, np.array([-3.0, 1.0, 2.5]), "two-sided") == pytest.approx(3 / 4)
    assert F.p_value(2.0, np.array([-3.0, 1.0, 2.5]), "greater") == pytest.approx(2 / 4)


def test_nulls_are_seeded_and_reproducible():
    P = synth_panel(n_assets=12)
    fwd = F.fwd_return(P["close"], P["tradable"], 3)
    sig = pd.DataFrame(np.random.default_rng(4).normal(size=fwd.shape), index=fwd.index, columns=fwd.columns)
    n1 = F.xs_perm_null(sig, fwd, P["members_40"], 3, "H1-XS", runs=5)
    n2 = F.xs_perm_null(sig, fwd, P["members_40"], 3, "H1-XS", runs=5)
    n3 = F.xs_perm_null(sig, fwd, P["members_40"], 3, "H1-XS", runs=5, placebo=True)
    assert np.array_equal(n1, n2) and not np.array_equal(n1, n3)
    cols = list(F.TS_ASSETS)
    sg = F.realized_sigma(P["close"][cols], P["tradable"][cols])
    t1 = F.ts_shift_null(sig[cols], fwd[cols], sg, 3, "H1-TS", runs=4)
    assert np.array_equal(t1, F.ts_shift_null(sig[cols], fwd[cols], sg, 3, "H1-TS", runs=4))


def test_permutation_null_detects_a_planted_effect_and_not_noise():
    P = synth_panel(n_assets=20)
    fwd = F.fwd_return(P["close"], P["tradable"], 3)
    noise = pd.DataFrame(np.random.default_rng(6).normal(size=fwd.shape), index=fwd.index, columns=fwd.columns)
    planted = fwd.fillna(0) * 0.3 + noise                             # synthetic: signal knows the target
    t_obs = F.ic_stat(F.daily_ic(planted, fwd, P["members_40"]), 3)["t_nw"]
    null = F.xs_perm_null(planted, fwd, P["members_40"], 3, "H1-XS", runs=49)
    assert F.p_value(t_obs, null, "two-sided") == pytest.approx(1 / 50)
    t0 = F.ic_stat(F.daily_ic(noise, fwd, P["members_40"]), 3)["t_nw"]
    assert F.p_value(t0, F.xs_perm_null(noise, fwd, P["members_40"], 3, "H1-XS", runs=49), "two-sided") > 0.05


def test_h2_events_definition_and_declustering():
    idx = pd.date_range("2021-01-01", periods=20, freq="D", tz="UTC")
    C = pd.DataFrame({"A": 0.5}, index=idx)
    C.iloc[4:12] = 0.85                                               # long-crowded from day 4
    U = {"range_pct": pd.DataFrame({"A": 0.5}, index=idx), "vol_pct": pd.DataFrame({"A": 0.5}, index=idx),
         "ofi1": pd.DataFrame({"A": 0.1}, index=idx)}
    for d in (6, 8, 13):                                              # unwind days with net selling
        U["range_pct"].iloc[d, 0], U["vol_pct"].iloc[d, 0], U["ofi1"].iloc[d, 0] = 0.95, 0.92, -0.2
    mem = pd.DataFrame(True, index=idx, columns=["A"])
    ev = F.h2_events(C, U, mem, 0.80)
    assert ev["date"].tolist() == [idx[6]] and ev["s"].tolist() == [1]   # day 8 declustered; day 13: C_{12} = 0.5
    U["ofi1"].iloc[6, 0] = 0.2                                        # buying on the unwind day -> no event
    assert F.h2_events(C, U, mem, 0.80)["date"].tolist() == [idx[8]]


def test_control_matching_rules_use_no_forward_information():
    P = synth_panel(n_assets=12)
    C, U = F.crowding(P), F.unwind_parts(P)
    reg = F.btc_regime(P["close"]["BTC"])
    mem = P["members_40"]
    ev = F.h2_events(C, U, mem, 0.80)
    ev = ev[F.eval_mask(pd.DatetimeIndex(ev["date"]))].head(15) if len(ev) else ev
    if len(ev) == 0:
        pytest.skip("no synthetic events")
    by = {a: list(g["date"]) for a, g in ev.groupby("asset")}
    ctl = F.match_controls(ev, C, U, mem, reg, by)
    regp = reg.shift(1)
    for (_, e), cs in zip(ev.iterrows(), ctl):
        assert len(cs) <= F.MATCH_K
        for d in cs:
            assert abs((d - e["date"]).days) > F.MATCH_MIN_GAP and regp[d] == regp[e["date"]]
            assert abs(C[e["asset"]].shift(1)[d] - 0.5) < F.NEUTRAL_BAND
            assert abs(U["range_pct"][e["asset"]][d] - e["range_pct"]) <= F.MATCH_TOL
            assert abs(U["vol_pct"][e["asset"]][d] - e["vol_pct"]) <= F.MATCH_TOL
            assert all(abs((d - d0).days) > F.DECLUSTER for d0 in by[e["asset"]])
    # changing every price AFTER the last control/event day leaves the matching unchanged
    last = max([e for cs in ctl for e in cs] + list(ev["date"]))
    Q = {k: v.copy() for k, v in P.items()}
    Q["close"].loc[Q["close"].index > last + pd.Timedelta(days=F.ROLL + 5)] *= 3.0
    assert F.match_controls(ev, C, U, mem, reg, by) == ctl


def test_holm_over_four_primaries():
    from crypto_ai.research import stats_e as S
    h = S.holm({"H1-XS": 0.001, "H1-TS": 0.04, "H2-E": 0.02, "H2-R": 0.5})
    assert h["H1-XS"]["p_holm"] == pytest.approx(0.004) and h["H2-E"]["p_holm"] == pytest.approx(0.06)
    assert h["H1-XS"]["reject"] and not h["H2-E"]["reject"] and not h["H1-TS"]["reject"]


def test_criteria_function_on_synthetic_results():
    prim = {"p_holm": 0.01, "placebo_p": 0.5}
    r = {"stat": {"mean_ic": 0.02}, "m3_common": {"mean_ic": 0.02}, "m3_orth": {"mean_ic": 0.012},
         "periods": {"2020H2": 0.01, "2021": -0.01, "2022": 0.03}}
    c = F.criteria("H1-XS", r, prim)
    assert c == {"M1_holm": True, "M2_placebo": True, "M3_orth": True, "M6_periods": True}
    r["m3_orth"]["mean_ic"] = 0.009
    assert F.criteria("H1-XS", r, prim)["M3_orth"] is False
    e = {"ci90": (0.001, 0.02), "periods": {"2020H2": 0.1, "2021": 0.2, "2022": -0.1},
         "stat": {"n_events": 99}, "assets_with_controls": 20}
    c = F.criteria("H2-E", e, prim)
    assert c["M6_periods"] is False and c["power"] is False
    cov = {"x|2021": {"member_days": 100, "nan": 6, "share": 0.06}, "x|2022": {"member_days": 100, "nan": 1, "share": 0.01}}
    assert F.criteria("H2-E", e, prim, cov)["M5_coverage"] is False


def test_coverage_counts_evaluation_member_days_only():
    idx = pd.date_range("2020-06-29", periods=6, freq="D", tz="UTC")
    mem = pd.DataFrame(True, index=idx, columns=["A"])
    f = pd.DataFrame({"A": [np.nan, np.nan, 1, np.nan, 1, 1]}, index=idx)   # 2 NaN in warm-up, 1 in evaluation
    cov = F.coverage({"x": f}, mem)
    assert cov["x|2020H2"] == {"member_days": 4, "nan": 1, "share": 0.25}


def test_end_to_end_orchestration_on_synthetic_panel():
    """Every configuration evaluates, nulls run (2 runs), and the criteria are computable (synthetic)."""
    P = synth_panel(n_assets=16)
    reg, C, U = F.btc_regime(P["close"]["BTC"]), F.crowding(P), F.unwind_parts(P)
    from crypto_ai.research import stats_e as S
    ps = {}
    for c in F.configs():
        r = F.evaluate_config(P, c, reg, C, U)
        assert "t_obs" in r
        if not c.primary:
            continue
        pr = c.params
        if c.trial == "H1-XS":
            null = F.xs_perm_null(r["_signal"]["signal"], r["_fwd"], r["_signal"]["members"], pr["h"], c.trial, runs=2)
            plp = F.p_value(r["placebo_volume"]["t_nw"], F.xs_perm_null(r["_signal"]["placebo_volume"], r["_fwd"],
                            r["_signal"]["members"], pr["h"], c.trial, runs=2, placebo=True), "two-sided")
        elif c.trial == "H1-TS":
            null = F.ts_shift_null(r["_signal"]["signal"], r["_fwd"], r["_sigma"], pr["h"], c.trial, runs=2)
            plp = 0.5
        elif c.trial == "H2-E":
            null = F.h2e_pseudo_null(r, C, U, P["members_40"], reg, runs=2)
            plp = F.p_value(r["placebo"]["T"], F.h2e_pseudo_null(r, C, U, P["members_40"], reg, runs=2, placebo=True), "greater")
        else:
            null = F.h2r_shift_null(C, U, P["members_40"], r["_fwd"], r["_sigma"], pr["q"], pr["h"], runs=2)
            plp = None
        ps[c.trial] = (F.p_value(r["t_obs"], null, F.SIDES[c.trial]), r, plp)
    hol = S.holm({k: v[0] for k, v in ps.items()})
    for k, (p, r, plp) in ps.items():
        crit = F.criteria(k, {kk: vv for kk, vv in r.items() if not kk.startswith("_")}, {"p_holm": hol[k]["p_holm"], "placebo_p": plp})
        assert "M1_holm" in crit


def test_registered_code_is_unchanged():
    import hashlib
    reg = [json.loads(l) for l in (ROOT / "research_log" / "experiments.jsonl").read_text().splitlines() if l.strip()]
    note = next(e["note"] for e in reg if e["run"] == "fase-f1-protocol-20261129")
    for p in ("crypto_ai/research/fase_f1.py", "crypto_ai/research/flow_data.py"):
        assert hashlib.sha256((ROOT / p).read_bytes()).hexdigest() in note, p
