import json

from crypto_ai.research import registry


def test_registry_is_append_only_and_cumulative(tmp_path, monkeypatch):
    monkeypatch.setattr(registry, "LOG_DIR", tmp_path)
    monkeypatch.setattr(registry, "REGISTRY", tmp_path / "experiments.jsonl")
    registry.record("a", "timeseries", 100, False)
    registry.record("b", "timeseries", 50, True)
    registry.record("c", "cross_sectional", 25, False)
    assert registry.cumulative_trials() == 125
    assert registry.cumulative_trials(include_null=True) == 175
    lines = (tmp_path / "experiments.jsonl").read_text().splitlines()
    assert [json.loads(x)["run"] for x in lines] == ["a", "b", "c"]


def test_backfilled_history_is_present():
    assert registry.cumulative_trials() >= 3132  # real-data trials of 2026-11-26


def test_more_trials_lower_the_deflated_sharpe():
    import numpy as np
    from crypto_ai.research.stats import deflated_sharpe
    r = np.random.default_rng(1).normal(0.0008, 0.01, 1500)
    assert deflated_sharpe(r, 3000, 0.0004) < deflated_sharpe(r, 300, 0.0004)
