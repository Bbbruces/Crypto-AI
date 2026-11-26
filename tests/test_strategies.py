import numpy as np
import pytest

from crypto_ai.strategies import REGISTRY


@pytest.mark.parametrize("name", sorted(REGISTRY))
def test_signals_are_bounded(df, name):
    sig = REGISTRY[name]().signals(df).dropna()
    assert len(sig) > 0
    assert sig.between(-1, 1).all()


@pytest.mark.parametrize("name", sorted(REGISTRY))
def test_no_lookahead(df, name):
    """The signal at bar t must not change when future bars are appended."""
    strat = REGISTRY[name]()
    cut = 800
    partial = strat.signals(df.iloc[:cut])
    full = strat.signals(df).iloc[:cut]
    np.testing.assert_allclose(partial.fillna(0).to_numpy(), full.fillna(0).to_numpy(), atol=1e-9)


def test_latest_returns_zero_during_warmup(df):
    strat = REGISTRY["momentum"]()
    assert strat.latest(df.iloc[:10]) == 0.0
