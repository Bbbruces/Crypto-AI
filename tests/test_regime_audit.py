"""Phase A: causality and robustness helpers of the regime-specific ensemble."""

import numpy as np
import pandas as pd
import pytest

from crypto_ai.data import synthetic_ohlcv
from crypto_ai.research.ensembles import EnsembleSignal, regime_schedule
from crypto_ai.research.regime_audit import (delayed, duration_stats, mislabeled, regime_labels, regime_masks,
                                             rotated, segments, select_per_regime)
from crypto_ai.strategies import build_strategy


def _close(n=4000, seed=0):
    return synthetic_ohlcv(n, seed=seed)["close"]


def test_label_at_t_uses_only_closes_up_to_t():
    c = _close()
    base = regime_labels(c)
    for cut in (1500, 2500, 3500):
        c2 = c.copy()
        c2.iloc[cut + 1:] *= np.linspace(0.3, 3.0, len(c2) - cut - 1)      # rewrite the future
        lab2 = regime_labels(c2)
        pd.testing.assert_series_equal(base.iloc[:cut + 1], lab2.iloc[:cut + 1])
        assert regime_labels(c.iloc[:cut + 1]).equals(base.iloc[:cut + 1])  # truncated history: same labels


def test_ensemble_signal_at_t_ignores_labels_after_t():
    df = synthetic_ohlcv(1500, seed=2)
    names = ["momentum", "breakout", "rsi_reversion", "obv"]
    reg = pd.Series(np.where(np.arange(1500) % 400 < 200, "bull", "bear"), index=df.index, dtype=object)
    sets = {"bull": ["momentum", "breakout"], "bear": ["rsi_reversion", "obv"]}
    sig = lambda r: EnsembleSignal([build_strategy(n) for n in names], "mean",
                                   weights=regime_schedule(sets, r, names, names)).compute(df)
    a = sig(reg)
    reg2 = reg.copy()
    reg2.iloc[1001:] = "bear"
    b = sig(reg2)
    np.testing.assert_allclose(a[:1001], b[:1001])
    assert not np.allclose(a[1001:], b[1001:])


def test_selection_uses_the_regime_known_before_the_bar():
    idx = pd.date_range("2020-01-01", periods=2000, freq="4h", tz="UTC")
    lab = pd.Series(np.where(np.arange(2000) < 1000, "bull", "bear"), index=idx, dtype=object)
    m = regime_masks(idx, lab)
    # the return of bar 1000 (first 'bear' label) was earned while 'bull' was the known regime
    assert m["bull"][1000] and not m["bear"][1000]
    assert m["bear"][1001] and not m["bull"][0]          # bar 0: nothing known yet
    rng = np.random.default_rng(0)
    s = pd.DataFrame({f"a{i}": rng.normal(0, 0.01, 2000) for i in range(30)}, index=idx)
    sel = select_per_regime(s, lab, {c: i for i, c in enumerate(s.columns)}, n=5, pool=30)
    assert set(sel) == {"bull", "bear"} and all(len(v) == 5 for v in sel.values())


def test_perturbations():
    c = _close(6000, seed=3)
    lab = regime_labels(c, threshold=0.10)
    d = delayed(lab, 3)
    pd.testing.assert_series_equal(d.iloc[18:], lab.iloc[:-18].set_axis(lab.index[18:]), check_names=False)
    m = mislabeled(lab, 0.2, 0)
    seg = segments(lab)
    changed = sum(m.loc[r.start] != r.regime for r in seg.itertuples())
    assert changed == max(1, round(0.2 * len(seg)))
    rot = rotated(lab, 1)
    assert set(rot.dropna().unique()) <= {"bull", "bear", "sideways"}
    assert (rot[lab == "bull"] == "bear").all()


def test_hysteresis_reduces_switches_and_stats():
    c = _close(8000, seed=4)
    a = duration_stats(regime_labels(c, threshold=0.05))
    b = duration_stats(regime_labels(c, threshold=0.05, hysteresis=0.03))
    assert b["switches_per_year"] <= a["switches_per_year"]
    assert a["mean_days"] > 0 and a["median_days"] > 0 and sum(a["share_time"].values()) == pytest.approx(1.0)
