import shutil
from pathlib import Path

import numpy as np
import pandas as pd
import pytest

from crypto_ai.config import load_config
from crypto_ai.data import synthetic_ohlcv
from crypto_ai.research.benchmarks import ConstantSignal, benchmark_suite, buy_and_hold, run_period
from crypto_ai.research.report_metrics import performance_table_row


def _hist():
    return {s: synthetic_ohlcv(2500, "4h", seed=70 + i) for i, s in enumerate(("A", "B", "C"))}


def test_metrics_on_known_series():
    idx = pd.date_range("2024-01-01", periods=2191, freq="4h", tz="UTC")
    eq = pd.Series(np.linspace(100, 121, 2191), index=idx)
    m = performance_table_row(eq, pd.Series(0.5, index=idx), traded_notional=220.0, costs=1.5)
    assert m["total_return"] == pytest.approx(0.21) and m["max_drawdown"] == 0
    assert m["avg_exposure"] == 0.5 and m["total_costs"] == 1.5
    assert m["turnover_per_year"] == pytest.approx(220 / eq.mean() / m["years"])


def test_cash_and_exposure_matched_benchmarks_behave():
    h = _hist()
    cfg = load_config()
    start, end = h["A"].index[1500], h["A"].index[-1]
    cash = run_period(cfg, h, start, end, [ConstantSignal(level=0.0)])
    assert cash["equity"].nunique() == 1 and cash["venue"].trades == 0
    cfg.risk.target_annual_vol, cfg.risk.max_leverage = 100.0, 0.3
    cfg.risk.max_drawdown = cfg.risk.halt_drawdown = cfg.risk.high_vol_haircut = 1.0
    cfg.risk.rebalance_threshold = 0.02
    em = run_period(cfg, h, start, end, [ConstantSignal()])
    assert em["exposure"].iloc[5:].mean() == pytest.approx(0.3, abs=0.06)   # drifts inside the band
    assert em["venue"].traded_notional > 0 and em["venue"].slippage_paid > 0


def test_buy_and_hold_tracks_prices_and_pays_one_entry():
    h = _hist()
    s, e = h["A"].index[100], h["A"].index[-1]
    bh = buy_and_hold(h, s, e, 10_000, 10, 5)
    close = pd.DataFrame({k: d["close"] for k, d in h.items()})
    close = close[(close.index >= s) & (close.index < e)]
    expect = 10_000 * (1 - 0.0015) * (close / close.iloc[0]).mean(axis=1)
    assert bh["equity"].iloc[-1] == pytest.approx(expect.iloc[-1])
    assert bh["costs"] == pytest.approx(15.0)


def test_suite_reports_all_benchmarks():
    h = _hist()
    rows = benchmark_suite(load_config(), h, h["A"].index[1500], h["A"].index[-1], ["momentum", "breakout"])
    assert {"systeem", "buy & hold", "vol-targeted buy & hold", "cash", "trend long-only (TSMOM)"} <= set(rows)
    assert any(k.startswith("buy & hold op") for k in rows)
    for r in rows.values():
        for k in ("cagr", "sharpe", "sortino", "calmar", "max_drawdown", "avg_exposure", "turnover_per_year", "total_costs"):
            assert k in r


def test_burned_holdout_loader_refuses_while_sealed(tmp_path):
    from crypto_ai.research.holdout import load_burned_holdout
    src = Path(__file__).resolve().parents[1] / "config" / "datasets.toml"
    sealed = tmp_path / "datasets.toml"
    text = src.read_text()
    sealed.write_text(text[: text.index("\n[[burned]]\nstart = \"2024-07-01\"")] if "start = \"2024-07-01\"" in text else text)
    with pytest.raises(PermissionError):
        load_burned_holdout(["BTCUSDT"], datasets_path=sealed)


def test_absolute_per_asset_band_can_block_small_targets():
    """Documents a finding: with 3 assets, a 0.3 gross target is 0.1 per asset, below a 0.25 band."""
    h = _hist()
    cfg = load_config()
    cfg.risk.target_annual_vol, cfg.risk.max_leverage = 100.0, 0.3
    cfg.risk.max_drawdown = cfg.risk.halt_drawdown = cfg.risk.high_vol_haircut = 1.0
    cfg.risk.rebalance_threshold = 0.25
    blocked = run_period(cfg, h, h["A"].index[1500], h["A"].index[-1], [ConstantSignal()])
    assert blocked["venue"].trades == 0
