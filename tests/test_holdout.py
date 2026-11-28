import shutil
from pathlib import Path

import pandas as pd
import pytest

from crypto_ai.data import synthetic_ohlcv
from crypto_ai.research import holdout as H

DATASETS = Path(__file__).resolve().parents[1] / "config" / "datasets.toml"


def _spec():
    return {"strategies": ["momentum", "breakout"], "symbols": ["AUSDT", "BUSDT"], "initial_cash": 10_000.0,
            "config": {"portfolio": {"weighting": "equal"}},
            "criteria": {"min_return": 0.0, "min_sharpe": 0.5, "max_drawdown": 0.25}}


def _hist():
    idx = pd.date_range("2022-01-01", "2025-11-27 20:00", freq="4h", tz="UTC")
    out = {}
    for i, s in enumerate(("A", "B")):
        d = synthetic_ohlcv(len(idx), "4h", seed=60 + i)
        d.index = idx
        out[s] = d
    return out


def test_pre_registration_single_evaluation_and_burn(tmp_path):
    reg, ds = tmp_path / "reg.json", tmp_path / "datasets.toml"
    shutil.copy(DATASETS, ds)
    with pytest.raises(PermissionError):
        H.evaluate("x", path=reg, datasets_path=ds, histories=_hist())        # not registered
    row = H.register("x", _spec(), path=reg)
    assert len(row["spec_sha256"]) == 64
    H.register("y", _spec(), path=reg)
    res = H.evaluate("x", path=reg, datasets_path=ds, histories=_hist())
    assert set(res["checks"]) == {"net_return_positive", "sharpe_above_threshold", "max_drawdown_below_limit",
                                  "calmar_at_least_buy_and_hold"}
    assert pd.Timestamp(res["period"][0]) < pd.Timestamp("2024-07-01", tz="UTC") <= pd.Timestamp(res["period"][1])
    with pytest.raises(PermissionError):
        H.evaluate("x", path=reg, datasets_path=ds, histories=_hist())        # once only
    with pytest.raises(PermissionError):
        H.register("z", _spec(), path=reg)                                    # too late
    assert "Final holdout geëvalueerd (x)" in ds.read_text()
    H.evaluate("y", path=reg, datasets_path=ds, histories=_hist())           # registered before: allowed once


def test_tampered_spec_is_refused(tmp_path):
    import json
    reg, ds = tmp_path / "reg.json", tmp_path / "datasets.toml"
    shutil.copy(DATASETS, ds)
    H.register("x", _spec(), path=reg)
    rows = json.loads(reg.read_text())
    rows[0]["spec"]["strategies"].append("macd")
    reg.write_text(json.dumps(rows))
    with pytest.raises(PermissionError):
        H.evaluate("x", path=reg, datasets_path=ds, histories=_hist())
