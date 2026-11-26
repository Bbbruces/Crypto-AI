import json

from crypto_ai.backtest import max_drawdown, run_backtest


def test_backtest_runs_end_to_end(df, cfg, tmp_path):
    journal = tmp_path / "journal.jsonl"
    result = run_backtest(df, cfg, journal_path=journal)
    curve = result.curve
    assert len(curve) > 100
    assert (curve["equity"] > 0).all()
    assert curve["exposure"].between(-1e-9, cfg.risk.max_leverage + 0.05).all()
    assert 0 <= result.stats["max_drawdown"] < 1
    topics = {json.loads(line)["topic"] for line in journal.read_text().splitlines()}
    assert {"signal", "regime", "allocation", "target", "fill"} <= topics


def test_backtest_is_deterministic(df, cfg):
    a = run_backtest(df, cfg).curve["equity"]
    b = run_backtest(df, cfg).curve["equity"]
    assert a.equals(b)


def test_max_drawdown():
    import pandas as pd
    assert abs(max_drawdown(pd.Series([100, 120, 60, 130])) - 0.5) < 1e-12
